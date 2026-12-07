#!/usr/bin/env python3
"""Exercise signed genesis, P2P, reserve, registry and restart with temporary regtest nodes."""
import argparse
import json
from pathlib import Path
import runpy
import socket
import struct
import subprocess
import tempfile
import time
from types import SimpleNamespace

import genesis
import producer
import seal


def keypair(directory, name):
    private, public = (directory / f"{name}.{kind}.pem" for kind in ("private","public"))
    subprocess.run(["openssl","genpkey","-algorithm","ML-DSA-87","-out",private,"-outpubkey",public],check=True)
    return producer.LocalSigner(private), public


def freeport():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


class Node:
    def __init__(self, bins, path, archive):
        self.bins, self.path, self.archive = bins, path, archive
        self.path.mkdir()
        self.port, self.rpcport = freeport(), freeport()
        self.process = None

    def start(self, *extra):
        self.process = subprocess.Popen([self.bins/"qbitd","-regtest",f"-datadir={self.path}",
            f"-regtestlaunch={self.archive}",f"-port={self.port}",f"-rpcport={self.rpcport}",
            "-bind=127.0.0.1","-discover=0","-dnsseed=0","-fixedseeds=0","-bootstrapmining=1",
            "-printtoconsole=0",*extra], stdout=subprocess.DEVNULL)
        for _ in range(150):
            if self.process.poll() is not None:
                raise RuntimeError("Regtest node exited during startup")
            try:
                self.rpc("getblockcount")
                return
            except subprocess.CalledProcessError:
                time.sleep(.1)
        raise RuntimeError("Regtest RPC did not start")

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=30)

    def rpc(self, method, *params):
        return subprocess.run([self.bins/"qbit-cli","-regtest",f"-datadir={self.path}",f"-rpcport={self.rpcport}",
            "-rpcclienttimeout=10","-stdin",method], input="".join(str(x)+"\n" for x in params),
            capture_output=True, text=True, check=True).stdout.strip()

    def template(self):
        return json.loads(self.rpc("getblocktemplate",producer.GBT))

    def candidate(self, signer, payout, update=None):
        template = self.template()
        template["producer_public_key"] = signer.public.hex()
        if update:
            template["registry_update"] = update.hex()
        template.pop("reserve_script",None)  # Exercise submission independently of worker payout checks.
        raw = subprocess.check_output([self.bins/"qbit-util","grindblock",payout],
                                      input=json.dumps(template),text=True).strip()
        signed = producer.block_signature(signer,self.bins/"qbit-util",raw,self.rpc("getblockhash",0),template["height"])
        return raw,signed


def wait_tip(node, expected):
    for _ in range(120):
        if node.rpc("getbestblockhash") == expected:
            return
        time.sleep(.1)
    raise RuntimeError("Peer did not accept authorized block")


def check_reserve_spend(node, miner, reserve, address, payout):
    first = json.loads(node.rpc("getblock", node.rpc("getblockhash", 1), 2))["tx"][0]
    output, = [out for out in first["vout"] if out["value"] == 1_050_000]
    assert output["scriptPubKey"]["hex"] == "5220" + genesis.sha(reserve.public).hex()
    coin = [{"txid": first["txid"], "vout": output["n"]}]
    raw = node.rpc("createrawtransaction", json.dumps(coin), json.dumps({address: 1_049_999.9999}))
    # Use the disposable reserve PEM to sign through the same RPC supported by production Core.
    envelope = subprocess.check_output(["openssl", "pkey", "-in", reserve.private, "-outform", "DER",
                                        "-provparam", "ml-dsa.output_formats=seed-only"])
    assert len(envelope) == 54 and envelope[:-32] == bytes.fromhex("3034020100300b060960864801650304031304228020")
    signed = json.loads(node.rpc("signrawtransactionwithkey", raw, json.dumps(["mldsa87:" + envelope[-32:].hex()])))
    assert signed["complete"]
    txs = json.dumps([signed["hex"]])
    for height in range(int(node.rpc("getblockcount")) + 1, 101):
        if height == 100:
            early, = json.loads(node.rpc("testmempoolaccept", txs))
            assert not early["allowed"] and "premature-spend-of-coinbase" in early["reject-reason"], early
        assert node.rpc("submitblock", node.candidate(miner, payout)[1]) == ""
    assert json.loads(node.rpc("testmempoolaccept", txs))[0]["allowed"]
    txid = node.rpc("sendrawtransaction", signed["hex"])
    assert node.rpc("submitblock", node.candidate(miner, payout)[1]) == ""
    block = json.loads(node.rpc("getblock", node.rpc("getbestblockhash")))
    assert block["height"] == 101 and txid in block["tx"]


def check_mining_policy(node, admins, registered, unlisted, payout, chain):
    def request(operation):
        template = node.template()
        body = (producer.UPDATE + struct.pack("<Q", template["registry_sequence"] + 1)
                + bytes.fromhex(template["registry_revision"]) + bytes([operation]))
        digest = producer.tagged("Qbitcoin/MinerRegistry/v1", bytes.fromhex(chain)[::-1] + body)
        return body + b"".join(bytes([i]) + admins[i][0].sign(digest) for i in (0, 1))

    def submit(signer, update=None):
        return node.rpc("submitblock", node.candidate(signer, payout, update)[1])

    assert node.template()["mining_approval_required"] and "!permissionedpow" in node.template()["rules"]
    opening = request(2)
    assert submit(unlisted, opening) == "bad-miner-unauthorized"
    assert submit(registered, opening[:-1]) == "bad-miner-update"
    assert submit(registered, opening) == ""
    assert not node.template()["mining_approval_required"] and "!signedpow" in node.template()["rules"]
    assert submit(unlisted) == ""
    assert submit(unlisted, opening) == "bad-miner-update"
    node.stop()
    node.start()
    assert not node.template()["mining_approval_required"]
    assert submit(unlisted, request(3)) == ""
    closing = node.rpc("getbestblockhash")
    assert node.template()["mining_approval_required"]
    assert submit(unlisted) == "bad-miner-unauthorized"
    node.rpc("invalidateblock", closing)
    assert not node.template()["mining_approval_required"]
    node.rpc("reconsiderblock", closing)
    assert node.template()["mining_approval_required"]
    node.stop()
    node.start("-reindex-chainstate")
    wait_tip(node, closing)
    assert node.template()["mining_approval_required"] and submit(registered) == ""


def check(net, directory, bins):
    directory.mkdir()
    keys = [keypair(directory, n) for n in ("a","b","c","miner","new-miner","reserve")]
    admins, miner, new_miner, reserve = keys[:3],keys[3],keys[4],keys[5]
    record_file = directory/"genesis.manifest"
    genesis.prepare(SimpleNamespace(network=net,time=int(time.time()),bits="207fffff",admins=[p for _,p in admins],
        miner=miner[1],reserve=reserve[1],out=record_file,regtest=True))
    record = record_file.read_bytes()
    signatures = [admin.sign(genesis.sha(record)) for admin,_ in admins[:2]]
    try:
        seal.solve(record,[signatures[0]]*2,bins/"qbit-util",True)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate genesis approval accepted")
    data = seal.solve(record,signatures,bins/"qbit-util",True)
    archive = directory/"launch.json"
    archive.write_text(json.dumps(data))
    node, peer = (Node(bins,directory/part,archive) for part in ("node","peer"))
    payout = "5220" + genesis.sha(reserve[0].public).hex()
    other = "5220" + genesis.sha(new_miner[0].public).hex()
    try:
        node.start()
        peer.start()
        node.rpc("addnode",f"127.0.0.1:{peer.port}","onetry")
        assert node.rpc("getblockhash",0) == data["hash"]
        template = node.template()
        assert template["coinbasevalue"] == 1_050_000 * genesis.COIN
        assert template["reserve_script"] == payout
        wrong = node.candidate(miner[0], other)[1]
        assert node.rpc("submitblock",wrong) == "bad-reserve-allocation"
        wrong = node.candidate(new_miner[0],payout)[1]
        assert node.rpc("submitblock",wrong) == "bad-miner-unauthorized"
        unsigned, valid = node.candidate(miner[0],payout)
        assert node.rpc("submitblock",unsigned) == "bad-miner-signature"
        assert node.rpc("submitblock",valid) == ""
        wait_tip(peer,node.rpc("getbestblockhash"))
        assert node.template()["coinbasevalue"] == 50*genesis.COIN
        body = producer.UPDATE + struct.pack("<Q",1) + bytes.fromhex(template["registry_revision"]) + b"\1" + new_miner[0].public
        message = producer.tagged("Qbitcoin/MinerRegistry/v1",bytes.fromhex(data["hash"])[::-1]+body)
        proof = b"".join(bytes([i])+admins[i][0].sign(message) for i in (0,1))
        assert node.rpc("submitblock",node.candidate(miner[0],other,body+proof)[1]) == ""
        change = node.rpc("getbestblockhash")
        assert node.rpc("submitblock",node.candidate(new_miner[0],other)[1]) == ""
        node.rpc("invalidateblock",change)
        assert node.template()["authorized_miners"] == [genesis.sha(miner[0].public).hex()]
        node.rpc("reconsiderblock",change)
        assert node.template()["registry_sequence"] == 1
        before = node.rpc("getbestblockhash")
        peer.stop()
        node.stop()
        node.start()
        assert node.rpc("getbestblockhash") == before and node.template()["registry_sequence"] == 1
        node.stop()
        node.start("-reindex-chainstate")
        wait_tip(node,before)
        assert node.template()["registry_sequence"] == 1
        # Exercise the operator commands, from offline approval to inclusion in a locally mined block.
        launcher = runpy.run_path(str(Path(__file__).resolve().parents[2]/"qbit"))
        network = launcher["Network"](data["hash"],"qbcrt",node.rpcport,"regtest")
        request = directory/"revoke.qbit"
        producer.authority(SimpleNamespace(action="prepare",operation="revoke",public_key=new_miner[1],out=request),
                           network,node.rpc)
        approval_files = []
        for signer,_ in admins[1:]:
            out = directory/(signer.private.stem+".sig")
            producer.authority(SimpleNamespace(action="sign",request=request,key=signer.private,pass_fd=None,out=out),
                               network,node.rpc)
            approval_files.append(out)
        producer.authority(SimpleNamespace(action="submit",request=request,signature=approval_files,datadir=node.path),
                           network,node.rpc)
        descriptor = json.loads(node.rpc("getdescriptorinfo", f"mldsa87({other[4:]})"))["descriptor"]
        address = json.loads(node.rpc("deriveaddresses",descriptor))[0]
        args = SimpleNamespace(network=net,address=address,datadir=node.path,blocks=1,rpc_command=None,
                               miner_key=miner[0].private,miner_pass_fd=None)
        launcher["mine"](args,network,bins,["-regtest",f"-datadir={node.path}",f"-rpcport={node.rpcport}"])
        assert node.template()["registry_sequence"] == 2
        assert node.rpc("submitblock",node.candidate(new_miner[0],other)[1]) == "bad-miner-unauthorized"
        check_reserve_spend(node, miner[0], reserve[0], address, other)
        check_mining_policy(node, admins, miner[0], new_miner[0], other, data["hash"])
        print(f"{net}: mining policy opened, closed, reorganized and reindexed", flush=True)
        print(f"{net}: reserve spend confirmed at height 101", flush=True)
        print(f"{net}: signed genesis, allocations, producer proof, P2P, grant, revoke, reorg and restart passed",flush=True)
    finally:
        peer.stop()
        node.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin_dir",type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for network in ("main","aden"):
            check(network,Path(tmp)/network,args.bin_dir.resolve())
