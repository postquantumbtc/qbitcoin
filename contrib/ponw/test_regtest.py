"""Exercise the shipped PoNW miner, CPU-only peer, header relay, disk index and restart."""
import argparse
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
GBT_RULES = '{"rules":["segwit","ponw-v2"]}'


def freeport():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Node:
    def __init__(self, bins, path):
        self.bins = bins
        self.path = path
        self.path.mkdir()
        self.port = freeport()
        self.rpcport = freeport()
        self.process = None
        self.args = ["-regtest", "-regtestponw", f"-datadir={path}", f"-rpcport={self.rpcport}"]

    def start(self, *extra):
        self.process = subprocess.Popen([
            self.bins / "qbitd", *self.args, f"-port={self.port}", "-bind=127.0.0.1",
            "-discover=0", "-dnsseed=0", "-fixedseeds=0", "-bootstrapmining=1",
            "-txindex=1", "-printtoconsole=0", *extra,
        ])
        for _ in range(150):
            if self.process.poll() is not None:
                raise RuntimeError("Regtest node exited during startup")
            try:
                self.rpc("getblockcount")
                return
            except subprocess.CalledProcessError:
                time.sleep(0.1)
        raise RuntimeError("Regtest RPC did not start")

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=30)

    def rpc(self, method, *params):
        return subprocess.run(
            [self.bins / "qbit-cli", *self.args, "-rpcclienttimeout=10", "-stdin", method],
            input="".join(f"{arg}\n" for arg in params), capture_output=True, text=True, check=True,
        ).stdout.strip()


def wait_tip(node, expected):
    for _ in range(120):
        if node.rpc("getbestblockhash") == expected:
            return
        time.sleep(0.1)
    raise RuntimeError("The peer did not reach the expected block")


def block_id(block):
    wire = bytes.fromhex(block[:168])
    canonical = wire[:72] + wire[76:84]
    return sha256(sha256(canonical).digest()).digest()[::-1].hex()


def expect_rpc_error(node, text, method, *args):
    try:
        node.rpc(method, *args)
    except subprocess.CalledProcessError as error:
        assert text in error.stderr, error.stderr
        return
    raise AssertionError(f"{method} accepted invalid input")


def check(directory, bins, replay):
    node, peer = (Node(bins, directory / name) for name in ("miner-node", "cpu-node"))
    try:
        node.start()
        peer.start()
        expect_rpc_error(node, "ponw-v2", "getblocktemplate", '{"rules":["segwit"]}')
        genesis = node.rpc("getblockhash", 0)
        template = json.loads(node.rpc("getblocktemplate", GBT_RULES))
        assert template["reserve_script"] == "5220" + "11" * 32
        assert template["coinbasevalue"] == 1_050_000 * 100_000_000
        assert template["transactions"] == []
        assert {r for r in template["rules"] if r.startswith("!")} == {"!segwit", "!ponw-v2"}
        wrong = dict(template)
        del wrong["reserve_script"]
        candidate = subprocess.check_output(
            [bins / "qbit-util", "prepareponwblock", "5220" + "22" * 32],
            input=json.dumps(wrong), text=True,
        ).strip()
        assert node.rpc("getblocktemplate", json.dumps({"mode": "proposal", "data": candidate})) == "bad-reserve-allocation"
        mine_seconds = None
        if replay:
            block = (replay / "block.hex").read_text().strip()
            tip = block_id(block)
            assert node.rpc("submitblock", block) == ""
        else:
            desc = json.loads(node.rpc("getdescriptorinfo", "mldsa87(" + "22" * 32 + ")"))
            address, = json.loads(node.rpc("deriveaddresses", desc["descriptor"]))
            cmd = [sys.executable, ROOT / "qbit", "--network", "regtest",
                   "--datadir", node.path, "--rpcport", str(node.rpcport), "mine", address]
            started = time.monotonic()
            tip = subprocess.check_output(cmd, env=dict(os.environ, QBIT_BIN_DIR=str(bins)), text=True).strip()
            mine_seconds = round(time.monotonic() - started, 3)
        block = node.rpc("getblock", tip, 0)
        header = node.rpc("getblockheader", tip, "false")
        assert block.startswith(header) and block_id(block) == tip
        assert len(header) == 116 * 2 and peer.rpc("getblockcount") == "0"
        (directory / "header.hex").write_text(header)
        (directory / "block.hex").write_text(block)

        corrupt = header[:-2] + f"{int(header[-2:], 16) ^ 1:02x}"
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", corrupt)
        assert peer.rpc("submitblock", corrupt + block[len(header):]) == "bad-ponw-proof"
        legacy = header[:144] + header[152:168]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", legacy)
        # Replay the matrix commitment with another nonce while keeping the known parent.
        wrong_nonce = header[:160] + f"{int(header[160:162], 16) ^ 1:02x}" + header[162:]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", wrong_nonce)
        bad_target = header[:152] + "00" * 4 + header[160:]
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", bad_target)
        assert peer.rpc("getblockcount") == "0"

        tx, = json.loads(node.rpc("getblock", tip, 2))["tx"]
        assert tx["vin"][0]["txinwitness"] == ["00" * 32]
        assert [(v["value"], v["scriptPubKey"]["hex"]) for v in tx["vout"] if v["value"]] == [
            (1_050_000, template["reserve_script"])]
        next_template = json.loads(node.rpc("getblocktemplate", GBT_RULES))
        assert "reserve_script" not in next_template and next_template["coinbasevalue"] == 50 * 100_000_000
        for program in ("22", "33"):
            candidate = subprocess.check_output(
                [bins / "qbit-util", "prepareponwblock", "5220" + program * 32],
                input=json.dumps(next_template), text=True,
            ).strip()
            assert node.rpc("getblocktemplate", json.dumps({"mode": "proposal", "data": candidate})) == ""
        assert peer.rpc("submitblock", block) == ""
        expect_rpc_error(peer, "bad-ponw-proof", "submitheader", corrupt)
        peer.stop()

        # Connect an empty peer so both the header and the block arrive over P2P.
        peer = Node(bins, directory / "sync-node")
        peer.start()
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
        assert peer.rpc("getbestblockhash") == genesis
        peer.rpc("reconsiderblock", tip)
        wait_tip(peer, tip)
        peer.stop()
        peer.start("-reindex")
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
    parser.add_argument("--replay", type=Path, help="Verify a previous run's block.hex using CPU only")
    args = parser.parse_args()
    if args.directory:
        args.directory.mkdir(mode=0o700)
        check(args.directory, args.bin_dir.resolve(), args.replay)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            check(Path(tmp), args.bin_dir.resolve(), args.replay)
