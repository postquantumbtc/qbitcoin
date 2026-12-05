#!/usr/bin/env python3
# Copyright (c) 2026 The Qbitcoin developers
# Distributed under the MIT software license, see the accompanying file COPYING.
"""Exercise Qbitcoin consensus and wallet signing across two independent regtest nodes."""
import hmac
import runpy
import shlex

from contextlib import redirect_stdout
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from test_framework.blocktools import add_witness_commitment, create_block, create_coinbase
from test_framework.messages import tx_from_hex
from test_framework.script import CScript, OP_1
from test_framework.segwit_addr import Encoding, bech32_encode, convertbits, encode_segwit_address
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises, assert_raises_message, assert_raises_rpc_error, rpc_port


class QbitcoinTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.wallet_names = []
        self.extra_args = [["-conf=bitcoin.conf", "-keypool=8", "-fallbackfee=0.0001"] for _ in range(self.num_nodes)]
        self.extra_args[0].append("-txindex=1")

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        node, peer = self.nodes
        assert_equal(node.getblockhash(0), "4a727c5d8126acad7cb4ac4dc93ca477aa6801f3bdc65feb9c4e0fd76a0eb1e7")
        if self.is_cli_compiled():
            self.check_cli_network_guard(node)
        node.createwallet("sender", passphrase="test passphrase", load_on_startup=True)
        peer.createwallet("receiver")
        sender = node.get_wallet_rpc("sender")
        receiver = peer.get_wallet_rpc("receiver")
        sender.walletpassphrase("test passphrase", 60)
        mining_address = sender.getnewaddress()
        receiver_address = receiver.getnewaddress()
        assert mining_address.startswith("qbcrt1z")
        script = bytes.fromhex(sender.getaddressinfo(mining_address)["scriptPubKey"])
        assert_equal(script[:2], b"\x52\x20")
        assert_equal(len(script), 34)
        assert_raises_rpc_error(-12, "mldsa87", sender.getnewaddress, "", "legacy")

        # A classical or anyone-can-spend block reward must fail at height one.
        tmpl = node.getblocktemplate({"rules": ["segwit"]})
        bad = create_block(tmpl=tmpl, coinbase=create_coinbase(1, script_pubkey=CScript([OP_1])))
        add_witness_commitment(bad)
        bad.solve()
        assert_equal(peer.submitblock(bad.serialize().hex()), "bad-txns-non-mldsa87-output")

        self.generatetoaddress(node, 103, mining_address)
        sender.walletlock()
        locked_address = sender.getnewaddress()
        assert locked_address.startswith("qbcrt1z")
        self.restart_node(0)
        self.connect_nodes(0, 1)
        sender = node.get_wallet_rpc("sender")
        assert_equal(sender.getwalletinfo()["unlocked_until"], 0)
        sender.walletpassphrase("test passphrase", 120)

        external = next(d for d in sender.listdescriptors(True)["descriptors"] if not d["internal"])
        private_desc = external["desc"]
        public_desc = sender.getdescriptorinfo(private_desc)
        assert public_desc["hasprivatekeys"]
        assert "priv:" not in public_desc["descriptor"]
        assert_equal(node.deriveaddresses(private_desc, [0, 0]), [mining_address])
        node.createwallet("restored", blank=True)
        restored = node.get_wallet_rpc("restored")
        result = restored.importdescriptors([{"desc": private_desc, "timestamp": "now", "active": True, "range": [0, 7]}])
        assert result[0]["success"], result
        assert restored.getaddressinfo(mining_address)["ismine"]

        # Recover the first signing seed independently of the C++ key derivation.
        root = bytes.fromhex(private_desc.split("priv:")[1].split("/")[0])
        child = hmac.digest(root, b"Qbitcoin/ML-DSA-87/child" + bytes(4), "sha256")
        coin = sender.listunspent()[0]
        inputs = [{"txid": coin["txid"], "vout": coin["vout"]}]
        outputs = {receiver_address: coin["amount"] - Decimal("0.0001")}
        raw = node.createrawtransaction(inputs, outputs)
        assert restored.signrawtransactionwithwallet(raw)["complete"]
        external_sig = node.signrawtransactionwithkey(raw, ["mldsa87:" + child.hex()])
        assert external_sig["complete"]
        assert peer.testmempoolaccept([external_sig["hex"]])[0]["allowed"]
        good = sender.signrawtransactionwithwallet(raw)
        assert good["complete"]
        tx = tx_from_hex(good["hex"])
        sig, pk = tx.wit.vtxinwit[0].scriptWitness.stack
        assert len(sig) in (4627, 4628)
        assert_equal(len(pk), 2592)
        assert_equal(sha256(pk).digest(), script[2:])
        self.check_external_address(node, pk, mining_address)
        assert peer.testmempoolaccept([good["hex"]])[0]["allowed"]

        def rejected(mutator):
            changed = tx_from_hex(good["hex"])
            mutator(changed)
            result = peer.testmempoolaccept([changed.serialize().hex()])[0]
            assert not result["allowed"], result
            return changed

        def damage_signature(changed):
            stack = changed.wit.vtxinwit[0].scriptWitness.stack
            stack[0] = bytes([stack[0][0] ^ 1]) + stack[0][1:]

        bad_tx = rejected(damage_signature)
        rejected(lambda t: t.wit.vtxinwit[0].scriptWitness.stack.clear())
        rejected(lambda t: t.wit.vtxinwit[0].scriptWitness.stack.append(b"extra"))
        rejected(lambda t: t.wit.vtxinwit[0].scriptWitness.stack.__setitem__(1, bytes(2592)))
        rejected(lambda t: setattr(t.vout[0], "nValue", t.vout[0].nValue - 1))
        rejected(lambda t: t.wit.vtxinwit[0].scriptWitness.stack.__setitem__(0, sig[:4627] + b"\x00"))
        for classic_script in (b"\x76\xa9\x14" + bytes(20) + b"\x88\xac", b"\x51\x20" + bytes(32)):
            classic = tx_from_hex(good["hex"])
            classic.vout[0].scriptPubKey = classic_script
            result = peer.testmempoolaccept([classic.serialize().hex()])[0]
            assert_equal(result["reject-reason"], "bad-txns-non-mldsa87-output")
        tmpl = node.getblocktemplate({"rules": ["segwit"]})
        bad = create_block(tmpl=tmpl, coinbase=create_coinbase(tmpl["height"], script_pubkey=CScript(script)), txlist=[bad_tx])
        add_witness_commitment(bad)
        bad.solve()
        reason = peer.submitblock(bad.serialize().hex())
        assert reason and "script" in reason, reason

        pending = sender.walletprocesspsbt(node.createpsbt(inputs, outputs), finalize=False)["psbt"]
        finalized = node.finalizepsbt(pending)
        assert finalized["complete"]
        txid = node.sendrawtransaction(finalized["hex"])
        self.sync_mempools()
        self.generatetoaddress(node, 1, mining_address)
        assert_equal(receiver.gettransaction(txid)["confirmations"], 1)

        txid = sender.sendtoaddress(receiver_address, 1)
        self.sync_mempools()
        if self.is_cli_compiled():
            node.createwallet("observer", blank=True)
            assert "Pending" in self.lookup_from_external_wallet(node, txid)
        if self.is_cli_compiled() and self.is_bitcoin_util_compiled():
            self.mine_with_local_worker(node, mining_address)
            self.sync_blocks()
        else:
            self.generatetoaddress(node, 1, mining_address)
        assert_equal(receiver.gettransaction(txid)["amount"], Decimal(1))
        assert all(v["scriptPubKey"]["type"] == "witness_v2_mldsa87" for v in node.getrawtransaction(txid, True, node.getbestblockhash())["vout"])
        if self.is_cli_compiled():
            blockhash = node.getbestblockhash()
            self.generatetoaddress(node, 1, mining_address)
            output = self.lookup_from_external_wallet(node, txid)
            assert "no record in the observer wallet" in output and "Received" not in output
            assert f"1.00000000 QBIT  {receiver_address}" in output and "Confirmations  2" in output
            assert blockhash in self.lookup_from_external_wallet(node, txid, blockhash)
            assert_raises(RuntimeError, self.lookup_from_external_wallet, node, txid, node.getbestblockhash())

    def check_cli_network_guard(self, node):
        # Authenticate successfully to the wrong chain to exercise the genesis check.
        cli = runpy.run_path(str(Path(__file__).resolve().parents[2] / "qbit"))
        datadir = node.datadir_path / "network-guard"
        datadir.mkdir()
        (datadir / "qbitcoin.conf").write_text(f"rpccookiefile={node.chain_path / '.cookie'}\n", encoding="utf8")
        for network in ("main", "chernobyl"):
            args = SimpleNamespace(network=network, command="status", datadir=datadir, rpcport=rpc_port(node.index))
            assert_raises_message(RuntimeError, f"genesis block does not match Qbitcoin {network}",
                                  cli["run"], args, Path(self.config["environment"]["BUILDDIR"]) / "bin")

    def lookup_from_external_wallet(self, node, txid, blockhash=None):
        cli = runpy.run_path(str(Path(__file__).resolve().parents[2] / "qbit"))
        cli["NETWORKS"]["regtest"] = cli["Network"](node.getblockhash(0), "qbcrt", rpc_port(node.index), "regtest")
        args = SimpleNamespace(network="regtest", command="transaction", txid=txid, wallet="observer", block=blockhash,
                               datadir=node.datadir_path, rpcport=rpc_port(node.index))
        output = StringIO()
        with redirect_stdout(output):
            cli["run"](args, Path(self.config["environment"]["BUILDDIR"]) / "bin")
        return output.getvalue()

    def mine_with_local_worker(self, node, address):
        root = Path(__file__).resolve().parents[2]
        binaries = Path(self.config["environment"]["BUILDDIR"]) / "bin"
        transport = shlex.join([str(binaries / "qbit-cli"), "-regtest", f"-datadir={node.datadir_path}", f"-rpcport={rpc_port(node.index)}"])
        args = SimpleNamespace(network="integration", address=address, blocks=1, rpc_command=transport)
        output = StringIO()
        with redirect_stdout(output):
            runpy.run_path(str(root / "qbit_miner.py"))["mine"](
                args, SimpleNamespace(genesis=node.getblockhash(0), hrp="qbcrt"), binaries, [],
            )
        assert_equal(output.getvalue().strip(), node.getbestblockhash())
        coinbase = node.getblock(node.getbestblockhash(), 2)["tx"][0]
        assert_equal(coinbase["vout"][0]["scriptPubKey"]["address"], address)

    def check_external_address(self, node, public_key, expected_address):
        cli = runpy.run_path(str(Path(__file__).resolve().parents[2] / "qbit"))
        key_file = node.datadir_path / "external-public-key"
        digest = sha256(public_key).digest()
        assert_equal(encode_segwit_address("qbcrt", 2, digest), expected_address)
        for hex_input, contents in [(False, public_key), (True, public_key.hex().encode() + b"\r\n")]:
            key_file.write_bytes(contents)
            desc = cli["public_key_descriptor"](key_file, hex_input)
            assert_equal(desc, f"mldsa87({digest.hex()})")
            assert_equal(node.deriveaddresses(node.getdescriptorinfo(desc)["descriptor"]), [expected_address])

        # Isolate the network mismatch and the oversized program independently.
        assert not node.validateaddress(encode_segwit_address("bc", 2, digest))["isvalid"]
        extended = bech32_encode(Encoding.BECH32M, "qbcrt", [2] + convertbits(bytes(64), 8, 5))
        assert not node.validateaddress(extended)["isvalid"]
        key_file.write_bytes(bytes(64))
        assert_raises(RuntimeError, cli["public_key_descriptor"], key_file, False)


if __name__ == "__main__":
    QbitcoinTest(__file__).main()
