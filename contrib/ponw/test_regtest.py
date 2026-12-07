"""Exercise the shipped PoNW miner, CPU-only peer, header relay, disk index and restart."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "contrib" / "permissioned"))
import genesis
import producer
import seal
from test_launch import Node, keypair, wait_tip


def expect_rpc_error(node, text, method, *args):
    try:
        node.rpc(method, *args)
    except subprocess.CalledProcessError as error:
        assert text in error.stderr, error.stderr
        return
    raise AssertionError(f"{method} accepted invalid input")


def make_launch(directory, bins):
    keys = [keypair(directory, n) for n in ("a", "b", "c", "miner", "reserve")]
    admins, miner, reserve = keys[:3], keys[3], keys[4]
    manifest = directory / "genesis.manifest"
    genesis.prepare(SimpleNamespace(network="main", time=int(time.time()), bits="207fffff",
                                    admins=[p for _, p in admins], miner=miner[1], reserve=reserve[1],
                                    out=manifest, regtest=True))
    record = manifest.read_bytes()
    launch = seal.solve(record, [s.sign(genesis.sha(record)) for s, _ in admins[:2]],
                        bins / "qbit-util", True)
    return launch, miner, reserve


def check(directory, bins, replay):
    fixture = directory / "launch.json"
    if replay:
        launch = json.loads((replay / "launch.json").read_text())
    else:
        launch, _, reserve = make_launch(directory, bins)
    fixture.write_text(json.dumps(launch))
    node, peer = (Node(bins, directory / name, fixture) for name in ("miner-node", "cpu-node"))
    try:
        node.start("-regtestponw", "-txindex=1")
        peer.start("-regtestponw", "-txindex=1")
        expect_rpc_error(node, "ponw-v1", "getblocktemplate", '{"rules":["segwit","permissionedpow"]}')
        mine_seconds = None
        if replay:
            block = (replay / "block.hex").read_text().strip()
            tip = producer.block_id_bytes(block)[::-1].hex()
            assert node.rpc("submitblock", block) == ""
        else:
            desc = json.loads(node.rpc("getdescriptorinfo", f"mldsa87({genesis.sha(reserve[0].public).hex()})"))
            address, = json.loads(node.rpc("deriveaddresses", desc["descriptor"]))
            cmd = [sys.executable, ROOT / "qbit", "--network", "regtest", "--regtestlaunch", fixture,
                   "--datadir", node.path, "--rpcport", str(node.rpcport), "mine", address]
            started = time.monotonic()
            tip = subprocess.check_output(cmd, env=dict(os.environ, QBIT_BIN_DIR=str(bins)), text=True).strip()
            mine_seconds = round(time.monotonic() - started, 3)
        block = node.rpc("getblock", tip, 0)
        header = node.rpc("getblockheader", tip, "false")
        assert block.startswith(header) and producer.block_id_bytes(block)[::-1].hex() == tip
        assert len(header) > 168 and peer.rpc("getblockcount") == "0"
        (directory / "header.hex").write_text(header)
        (directory / "block.hex").write_text(block)

        corrupt = header[:-2] + f"{int(header[-2:], 16) ^ 1:02x}"
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", corrupt)
        assert peer.rpc("submitblock", corrupt + block[len(header):]) == "bad-ponw-proof"
        legacy = header[:144] + header[152:168]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", legacy)
        # Replay the receipt with another nonce while keeping the known parent.
        wrong_nonce = header[:160] + f"{int(header[160:162], 16) ^ 1:02x}" + header[162:]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", wrong_nonce)
        bad_target = header[:152] + "00" * 4 + header[160:]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", bad_target)
        assert peer.rpc("getblockcount") == "0"

        # A correct proof still requires its producer signature in open mode.
        witness = json.loads(node.rpc("getblock", tip, 2))["tx"][0]["vin"][0]["txinwitness"]
        assert len(witness[2]) == 2 * genesis.SIG_SIZE
        sig_offset = block.index(witness[2], len(header))
        unsigned = block[:sig_offset] + "00" * genesis.SIG_SIZE + block[sig_offset + len(witness[2]):]
        assert peer.rpc("submitblock", unsigned) == "bad-miner-signature"
        assert peer.rpc("submitblock", block) == ""
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", corrupt)
        peer.stop()

        # Connect an empty peer so both the header and the block arrive over P2P.
        peer = Node(bins, directory / "sync-node", fixture)
        peer.start("-regtestponw", "-txindex=1")
        started = time.monotonic()
        node.rpc("addnode", f"127.0.0.1:{peer.port}", "onetry")
        wait_tip(peer, tip)
        sync_seconds = time.monotonic() - started
        assert peer.rpc("getblockheader", tip, "false") == header
        coinbase = json.loads(peer.rpc("getblock", tip, 1))["tx"][0]
        for _ in range(100):
            if json.loads(peer.rpc("getindexinfo", "txindex"))["txindex"]["synced"]:
                break
            time.sleep(0.1)
        assert json.loads(peer.rpc("getrawtransaction", coinbase, 1))["txid"] == coinbase
        peer.rpc("invalidateblock", tip)
        assert peer.rpc("getbestblockhash") == launch["hash"]
        peer.rpc("reconsiderblock", tip)
        wait_tip(peer, tip)
        peer.stop()
        peer.start("-regtestponw", "-txindex=1", "-reindex")
        wait_tip(peer, tip)
        assert peer.rpc("getblockheader", tip, "false") == header
        print(json.dumps(dict(block=tip, height=1, header_bytes=len(header) // 2,
                              mine_seconds=mine_seconds, sync_seconds=round(sync_seconds, 3))), flush=True)
    finally:
        peer.stop()
        node.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin-dir", required=True, type=Path)
    parser.add_argument("--directory", type=Path, help="New directory for retaining the disposable regtest")
    parser.add_argument("--replay", type=Path, help="Verify a previous run's launch.json and block.hex using CPU only")
    args = parser.parse_args()
    if args.directory:
        args.directory.mkdir(mode=0o700)
        check(args.directory, args.bin_dir.resolve(), args.replay)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), args.bin_dir.resolve(), args.replay)
