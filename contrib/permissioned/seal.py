#!/usr/bin/env python3
"""Verify two detached approvals and solve the signed genesis before embedding it in Core."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from genesis import NETWORK_IDS, inspect, sha, verified_signer, write_new


def compact(n):
    if n < 253:
        return bytes([n])
    return b"\xfd" + struct.pack("<H", n)


def script_number(value):
    if value <= 16:
        return bytes([0 if value == 0 else 0x50 + value])
    raw = value.to_bytes((value.bit_length() + 7) // 8, "little")
    if raw[-1] & 0x80:
        raw += b"\0"
    return bytes([len(raw)]) + raw


def header(record, approvals, timestamp, bits, extra):
    script = b"\x04QBG\x01" + script_number(extra)
    tx = b"\x01\0\0\0\x01" + bytes(32) + b"\xff"*4 + compact(len(script)) + script + b"\xff"*4 + b"\x02"
    for payload in (record, approvals):
        output = b"\x6a\x4d" + struct.pack("<H", len(payload)) + payload
        tx += bytes(8) + compact(len(output)) + output
    tx += bytes(4)
    return struct.pack("<I", 1) + bytes(32) + sha(sha(tx)) + struct.pack("<III", timestamp, bits, 0)


def solve(record, signatures, worker, regtest=False):
    info, _ = inspect(record, regtest)
    with tempfile.TemporaryDirectory() as directory:
        proofs = sorted((verified_signer(record, sig, Path(directory), regtest), sig) for sig in signatures)
    if len(proofs) != 2 or proofs[0][0] == proofs[1][0]:
        raise ValueError("Two distinct administrator signatures are required")
    approvals = b"".join(bytes([index]) + sig for index, sig in proofs)
    bits = int(info["bits"], 16)
    target = (bits & 0x7fffff) << (8 * ((bits >> 24)-3))
    for extra in range(2**32):
        candidate = header(record, approvals, info["genesis_time"], bits, extra)
        run = subprocess.run([worker, "grind", candidate.hex()], capture_output=True, text=True)
        if run.returncode and "Could not satisfy difficulty target" in (run.stdout + run.stderr):
            continue
        run.check_returncode()
        solved = bytes.fromhex(run.stdout.strip())
        digest = sha(sha(solved))
        if len(solved) != 80 or candidate[:76] != solved[:76] or int.from_bytes(digest,"little") > target:
            raise ValueError("Worker returned an invalid genesis")
        return dict(network_id=NETWORK_IDS[info["network"]], record=record.hex(), approvals=approvals.hex(),
                    hash=digest[::-1].hex(), extra_nonce=extra, nonce=int.from_bytes(solved[-4:],"little"))
    raise RuntimeError("Genesis nonce space exhausted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("signatures", type=Path, nargs=2)
    parser.add_argument("--worker", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--regtest", action="store_true")
    args = parser.parse_args()
    archive = solve(args.record.read_bytes(), [p.read_bytes() for p in args.signatures], args.worker, args.regtest)
    write_new(args.out, (json.dumps(archive, indent=2) + "\n").encode())
    print(archive["hash"])


if __name__ == "__main__":
    main()
