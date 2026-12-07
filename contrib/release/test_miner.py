"""Exercise the packaged miner with deterministic RPC results and real native proof of work."""

import json
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import Mock, call


GENESIS = "000169bc2b6d32eb55db89c448eca396fa8627e225c129345210d9339b3287cf"
PROGRAM = "91dc389cfaa01470b7f66eee45a4ae9026d154817c754dfe22298b3fa241ffcd"
ADDRESS = "qbc1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxsf76jqg"
TARGET = "7fffff" + "00" * 29


def hash256(data):
    return sha256(sha256(data).digest()).digest()


def check_node(package):
    rpc = Mock(side_effect=[RuntimeError("Authentication cookie is not ready"), GENESIS])
    process = Mock()
    process.poll.return_value = None
    wait = runpy.run_path(str(package / "qbit"))["wait_for_started_node"]
    assert wait(process, rpc) == GENESIS
    assert rpc.call_args_list == [call("-rpcclienttimeout=2", "getblockhash", "0")] * 2

    networks = runpy.run_path(str(package / "qbit"))["NETWORKS"]
    reserves = {"main": "2d59339586cb4fb8b9dda08a6da66d718d0d8ca86a5f1708c9f0b37bba301bff",
                "aden": "1f097b15d6af4a23284e60493ece10402d0c17b5dc14a2753b20994ba1bc26c2"}
    for net, reserve in reserves.items():
        check_public_genesis(package, net, networks[net], reserve)


def check_public_genesis(package, net, identity, reserve):
    with tempfile.TemporaryDirectory() as data:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = str(listener.getsockname()[1])
        (Path(data) / "qbitcoin.conf").write_text(f"[{net}]\nlisten=0\nconnect=0\ndnsseed=0\nfixedseeds=0\nbootstrapmining=1\n")
        node = [sys.executable, "-I", str(package / "qbit"), "--network", net, "--datadir", data, "--rpcport", port]
        cli = [sys.executable, "-I", str(package / "qcli"), "--network", net, "-datadir=" + data, "-rpcport=" + port]
        try:
            subprocess.run([*node, "start"], cwd=data, check=True, timeout=70)
            assert subprocess.check_output([*cli, "getblockhash", "0"], cwd=data, text=True).strip() == identity.genesis
            rules = json.dumps({"rules": ["segwit", "signedpow", "ponw-v1"]})
            template = json.loads(subprocess.check_output([*cli, "getblocktemplate", rules], cwd=data, text=True))
            assert not template["mining_approval_required"] and {"!signedpow", "!ponw-v1"} <= set(template["rules"])
            assert template["ponw_genesis"] == identity.genesis and template["bits"] == "1f01df65"
            assert template["height"] == 1 and template["coinbasevalue"] == 1050000 * 100000000
            assert template["reserve_script"] == "5220" + reserve
        finally:
            if (Path(data) / identity.subdir / ".cookie").exists():
                subprocess.run([*node, "stop"], cwd=data, check=True, timeout=35)


def check_package(package):
    outcomes = [("inconclusive", -1), ("inconclusive", 2), ("inconclusive", None),
                ("duplicate", 1), (None, 1), ("bad-cb-amount", None)]
    submitted = []
    checked = []

    def rpc(method, params):
        if method == "getblockhash":
            assert params == [0]
            return GENESIS
        if method == "validateaddress":
            assert params == [ADDRESS]
            return {"isvalid": True, "witness_version": 2, "witness_program": PROGRAM}
        if method == "getblocktemplate":
            height = len(submitted) + 1
            return {"height": height, "previousblockhash": f"{height:064x}", "version": 4,
                    "curtime": 1700000000, "bits": "207fffff", "target": TARGET, "rules": ["!segwit"],
                    "transactions": [], "coinbasevalue": 5_000_000_000, "coinbaseaux": {},
                    "default_witness_commitment": "6a24aa21a9ed" + hash256(bytes(64)).hex()}
        if method == "submitblock":
            block = bytes.fromhex(params[0])
            header = block[:80]
            block_hash = hash256(header)[::-1].hex()
            assert int(block_hash, 16) <= int(TARGET, 16)
            assert int.from_bytes(header[4:36], "little") == len(submitted) + 1
            assert bytes.fromhex("5220" + PROGRAM) in block[80:]
            submitted.append(block_hash)
            return outcomes[len(submitted) - 1][0]
        if method == "getblockheader":
            assert params == [submitted[-1]]
            first_lookup = not checked or checked[-1] != params[0]
            checked.append(params[0])
            confirmations = outcomes[len(submitted) - 1][1]
            if confirmations is None or (len(submitted) == 2 and first_lookup):
                raise KeyError("Block not found")
            return {"confirmations": confirmations}
        raise AssertionError(method)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = {"jsonrpc": "2.0", "id": request["id"]}
            try:
                reply["result"] = rpc(request["method"], request["params"])
            except KeyError:
                reply["error"] = {"code": -5, "message": "Block not found"}
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as data:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            (Path(data) / "main-ponw").mkdir()
            (Path(data) / "main-ponw" / ".cookie").write_text("operator:test")
            command = [sys.executable, "-I", str(package / "qbit"), "--datadir", data,
                       "--rpcport", str(server.server_port), "mine", ADDRESS]
            result = subprocess.run([*command, "--blocks", "3"], cwd=data, capture_output=True, text=True, timeout=40)
            assert result.returncode == 0, result.stderr
            first, second, third, fourth, fifth = submitted
            assert checked == [first, second, second, third, third, third, fourth, fifth]
            assert result.stdout.splitlines() == [submitted[1], submitted[3], submitted[4]]
            rejected = subprocess.run(command, cwd=data, capture_output=True, text=True, timeout=15)
            assert rejected.returncode != 0 and "bad-cb-amount" in rejected.stderr and not rejected.stdout
            assert len(submitted) == 6 and checked[-1] == fifth
        finally:
            server.shutdown()


if __name__ == "__main__":
    package = Path(sys.argv[1]).resolve()
    check_node(package)
    check_package(package)
