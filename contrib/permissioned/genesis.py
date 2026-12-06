#!/usr/bin/env python3
"""Prepare, inspect and sign Qbitcoin genesis records. Requires OpenSSL with ML-DSA-87."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


DOMAIN = b"Qbitcoin/Genesis/v1\x00"
SPKI = bytes.fromhex("30820a32300b060960864801650304031303820a2100")
KEY_SIZE = 2592
SIG_SIZE = 4627
COIN = 100_000_000
NETWORK_IDS = {"main": 0, "aden": 2}
NETWORK_NAMES = {value: key for key, value in NETWORK_IDS.items()}
FIELDS = struct.Struct("<BII4sQQQIIIIBB")


def sha(data):
    return hashlib.sha256(data).digest()


def public_key(path):
    data = subprocess.check_output(["openssl", "pkey", "-pubin", "-in", path,
                                    "-pubout", "-outform", "DER"])
    if len(data) != len(SPKI) + KEY_SIZE or not data.startswith(SPKI):
        raise ValueError(f"Expected an ML-DSA-87 public key in {path}")
    return data[len(SPKI):]


def write_new(path, data):
    with path.open("xb") as dest:
        dest.write(data)


def prepare(args):
    net = NETWORK_IDS[args.network]
    admins = [public_key(p) for p in args.admins]
    miner = public_key(args.miner)
    if (net == 0) != bool(args.reserve):
        raise ValueError("Mainnet requires a reserve key and Aden has no reserve allocation")
    reserve = public_key(args.reserve) if args.reserve else None
    all_keys = [*admins, miner] + ([reserve] if reserve else [])
    if len(set(all_keys)) != len(all_keys):
        raise ValueError("Every role requires a distinct public key")
    allocation = (1_050_000 if net == 0 else 0) * COIN
    magic = sha(b"Qbitcoin/P2P/v1\x00" + bytes([net]) + b"".join(admins) + miner)[:4]
    fields = FIELDS.pack(net, args.time, int(args.bits, 16), magic, allocation,
                         21_000_000 * COIN - allocation, 50 * COIN, 210000,
                         600, 14 * 86400, 100, 2, 3)
    record = DOMAIN + fields + b"".join(admins) + b"\x01" + miner + (sha(reserve) if reserve else bytes(32))
    inspect(record, args.regtest)
    write_new(args.out, record)


def inspect(record, regtest=False):
    if len(record) != len(DOMAIN) + FIELDS.size + 4 * KEY_SIZE + 33 or not record.startswith(DOMAIN):
        raise ValueError("Invalid genesis record length or domain")
    net, timestamp, bits, magic, allocation, budget, reward, halving, spacing, timespan, maturity, threshold, count = FIELDS.unpack_from(record, len(DOMAIN))
    if net not in NETWORK_NAMES:
        raise ValueError("Unknown genesis network")
    expected_allocation = (1_050_000 if net == 0 else 0) * COIN
    if (allocation, budget, reward, halving, spacing, timespan, maturity, threshold, count) != (
            expected_allocation, 21_000_000 * COIN - expected_allocation, 50 * COIN,
            210000, 600, 14 * 86400, 100, 2, 3):
        raise ValueError("Unexpected genesis monetary or authorization parameters")
    offset = len(DOMAIN) + FIELDS.size
    admins = [record[offset+i*KEY_SIZE:offset+(i+1)*KEY_SIZE] for i in range(count)]
    offset += count * KEY_SIZE
    if record[offset] != 1:
        raise ValueError("Expected one initial miner")
    miner = record[offset+1:offset+1+KEY_SIZE]
    reserve = record[-32:]
    if (net == 0) != (reserve != bytes(32)) or len(set([*admins, miner])) != 4:
        raise ValueError("Invalid genesis key roles")
    if magic != sha(b"Qbitcoin/P2P/v1\x00" + bytes([net]) + b"".join(admins) + miner)[:4]:
        raise ValueError("Invalid P2P network identifier")
    if bits != (0x207fffff if regtest else 0x1c1fffe0 if net == 0 else 0x1d00ffff):
        raise ValueError("Invalid genesis difficulty")
    summary = dict(network=NETWORK_NAMES[net], record_sha256=sha(record).hex(), genesis_time=timestamp,
                   bits=f"{bits:08x}", p2p_magic=magic.hex(), genesis_subsidy_sat=0,
                   first_block_reserve_sat=allocation, subsequent_mining_budget_sat=budget,
                   initial_mining_subsidy_sat=reward, halving_interval=halving, target_spacing=spacing,
                   retarget_timespan=timespan, coinbase_maturity=maturity, approval_threshold=threshold,
                   admin_key_ids=[sha(k).hex() for k in admins], initial_miner_key_id=sha(miner).hex(),
                   reserve_script=("5220" + reserve.hex()) if allocation else None)
    return summary, admins


def verified_signer(record, signature, tmp, regtest=False):
    _, admins = inspect(record, regtest)
    if len(signature) != SIG_SIZE:
        raise ValueError("Invalid ML-DSA-87 signature length")
    digest, sig_file, pub = (tmp / name for name in ("digest", "signature", "public.der"))
    digest.write_bytes(sha(record))
    sig_file.write_bytes(signature)
    for index, key in enumerate(admins):
        pub.write_bytes(SPKI + key)
        verify = ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                  "-inkey", pub, "-in", digest, "-sigfile", sig_file]
        if subprocess.run(verify, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return index
    raise ValueError("Signature does not match any administrator for this record")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    make = cmds.add_parser("prepare")
    make.add_argument("--network", choices=NETWORK_IDS, required=True)
    make.add_argument("--time", type=int, required=True)
    make.add_argument("--bits", required=True)
    make.add_argument("--admins", nargs=3, type=Path, required=True)
    make.add_argument("--miner", type=Path, required=True)
    make.add_argument("--reserve", type=Path)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--regtest", action="store_true", help="Use the regression-test difficulty")
    for name in ("inspect", "sign", "verify"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("record", type=Path)
        cmd.add_argument("--regtest", action="store_true", help="Use the regression-test difficulty")
        if name == "sign":
            cmd.add_argument("--key", type=Path, required=True)
            cmd.add_argument("--out", type=Path, required=True)
        if name == "verify":
            cmd.add_argument("signatures", type=Path, nargs="+")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args)
        return
    record = args.record.read_bytes()
    summary, _ = inspect(record, args.regtest)
    print(json.dumps(summary, indent=2), flush=True)
    if args.command == "inspect":
        return
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        if args.command == "sign":
            if args.out.exists():
                raise ValueError(f"Signature file already exists: {args.out}")
            digest = tmp / "digest"
            digest.write_bytes(sha(record))
            signed = tmp / "signed"
            subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", args.key,
                            "-in", digest, "-out", signed], check=True)
            signature = signed.read_bytes()
            index = verified_signer(record, signature, tmp, args.regtest)
            write_new(args.out, signature)
            print(f"Signature from administrator {'ABC'[index]} saved to {args.out}")
        else:
            indices = {verified_signer(record, p.read_bytes(), tmp, args.regtest) for p in args.signatures}
            if len(indices) != len(args.signatures):
                raise ValueError("Duplicate administrator signature")
            print("Verified administrators: " + ", ".join("ABC"[i] for i in sorted(indices)))
            if len(indices) < 2:
                raise ValueError("Two distinct administrator signatures are required")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
