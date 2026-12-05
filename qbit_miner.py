"""Solo mining with a local qbit-util worker and an authenticated Qbitcoin Core RPC."""

import json
import secrets
import shlex
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path


def candidate(template, payout_script):
    # Use the same block and transaction serialization as the repository's signet miner.
    from test_framework.blocktools import add_witness_commitment, create_block, create_coinbase
    from test_framework.script import CScript

    for rule in template["rules"]:
        if rule.startswith("!") and rule != "!segwit":
            raise RuntimeError(f"Unsupported mandatory template rule: {rule}")
    coinbase = create_coinbase(template["height"], script_pubkey=payout_script)
    coinbase.vout[0].nValue = template["coinbasevalue"]
    aux = b"".join(bytes.fromhex(data) for data in template["coinbaseaux"].values())
    coinbase.vin[0].scriptSig = bytes(coinbase.vin[0].scriptSig) + aux + bytes(CScript([secrets.token_bytes(16)]))
    if len(coinbase.vin[0].scriptSig) > 100:
        raise RuntimeError("The template's coinbase script exceeds the consensus limit.")
    block = create_block(tmpl=template, coinbase=coinbase, txlist=[tx["data"] for tx in template["transactions"]])
    if "default_witness_commitment" in template:
        add_witness_commitment(block)
        if block.vtx[0].vout[-1].scriptPubKey.hex() != template["default_witness_commitment"]:
            raise RuntimeError("The transactions do not match the template's witness commitment.")
    return block


def grind(executable, header, template, rpc):
    with subprocess.Popen([executable, "grind", header.hex()], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as worker:
        started = time.monotonic()
        try:
            while True:
                try:
                    output, error = worker.communicate(timeout=15)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() - started >= 120 or rpc("getbestblockhash") != template["previousblockhash"]:
                        return None
        finally:
            if worker.poll() is None:
                worker.kill()
                worker.communicate()
    if worker.returncode:
        if "Could not satisfy difficulty target" in (error + output):
            return None
        raise RuntimeError(error.strip() or output.strip() or "Local proof-of-work process failed.")
    solved = bytes.fromhex(output.strip())
    digest = sha256(sha256(solved).digest()).digest()
    if len(solved) != 80 or solved[:76] != header[:76] or int.from_bytes(digest, "little") > int(template["target"], 16):
        raise RuntimeError("The local worker returned an invalid header.")
    return solved


def mine(args, network, bin_dir, common):
    if sys.version_info < (3, 10):
        raise RuntimeError("Run qbit mine with Python 3.10 or newer.")
    sys.path.insert(0, str(Path(__file__).resolve().parent / "test" / "functional"))
    from test_framework.messages import CBlockHeader

    command = shlex.split(args.rpc_command) if args.rpc_command else [bin_dir / "qbit-cli", *common, "-rpcconnect=127.0.0.1"]
    if not command:
        raise RuntimeError("The RPC command is empty.")
    executable = bin_dir / ("qbit-util.exe" if sys.platform == "win32" else "qbit-util")
    if not executable.is_file():
        raise RuntimeError("Build the local worker with cmake --build build --target qbit-util (BUILD_UTIL=ON).")

    def rpc(method, *params):
        # Send payloads on stdin to avoid the OS command-line size limit on a full block.
        try:
            result = subprocess.run([*command, "-stdin", method], input="".join(p + "\n" for p in params),
                                    capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"RPC timed out during {method}.") from error
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"RPC failed during {method}.")
        return result.stdout.strip()

    if rpc("getblockhash", "0") != network.genesis:
        raise RuntimeError(f"The mining node is on a different chain from {args.network}.")
    address = json.loads(rpc("validateaddress", args.address))
    if (not address["isvalid"] or not args.address.lower().startswith(network.hrp + "1z")
            or address.get("witness_version") != 2 or len(address.get("witness_program", "")) != 64):
        raise RuntimeError(f"Supply a {network.hrp}1z… ML-DSA-87 reward address for {args.network}.")
    payout_script = bytes.fromhex("5220" + address["witness_program"])
    accepted = 0
    while accepted < args.blocks:
        template = json.loads(rpc("getblocktemplate", '{"rules":["segwit"]}'))
        block = candidate(template, payout_script)
        print(f"Mining {args.network} height {template['height']} on this computer", file=sys.stderr, flush=True)
        header = grind(executable, CBlockHeader.serialize(block), template, rpc)
        if header is None:
            continue
        block.nNonce = int.from_bytes(header[-4:], "little")
        outcome = rpc("submitblock", block.serialize().hex())
        if outcome in ("inconclusive-not-best-prevblk", "stale-prevblk", "duplicate"):
            continue
        if outcome:
            raise RuntimeError(f"Core rejected the block: {outcome}")
        # submitblock can accept a valid side-chain block after another miner wins the race.
        status = json.loads(rpc("getblockheader", block.hash_hex))
        if status["confirmations"] > 0:
            print(block.hash_hex, flush=True)
            accepted += 1
