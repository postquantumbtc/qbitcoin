#!/usr/bin/env python3
"""Install verified public genesis archives in a Qbitcoin release checkout."""
import argparse
import json
import re
from pathlib import Path
import struct
import tempfile

from genesis import SIG_SIZE, inspect, sha, verified_signer
from seal import header


RECORD_DIGESTS = {
    "main": "0c0ff820e9b80423b4f233a50f3973b8db1337b0efeaaeb502de2b158c5acf1d",
    "aden": "675bc66f254de0cb546209af6917f7ba490a3b295ebb5515d304d9fc23428ee6",
}
ORIGINAL_ADEN_HASH = "00000000ce19ddec44138d2b45c79c4c31a803ebda67dcc15cfaab1691ad0c68"


def validate(archive, name):
    record = bytes.fromhex(archive["record"])
    approvals = bytes.fromhex(archive["approvals"])
    info, _ = inspect(record)
    if info["network"] != name or info["record_sha256"] != RECORD_DIGESTS[name]:
        raise ValueError(f"Unexpected signed {name} manifest")
    stride = SIG_SIZE + 1
    if len(approvals) != 2*stride or approvals[0] >= approvals[stride]:
        raise ValueError("Expected two distinct ordered genesis approvals")
    with tempfile.TemporaryDirectory() as directory:
        for off in (0,stride):
            if verified_signer(record,approvals[off+1:off+stride],Path(directory)) != approvals[off]:
                raise ValueError("Incorrect genesis signer index")
    bits = int(info["bits"],16)
    raw = header(record,approvals,info["genesis_time"],bits,archive["extra_nonce"])[:76]
    digest = sha(sha(raw + struct.pack("<I",archive["nonce"])))
    target = (bits & 0x7fffff) << (8*((bits>>24)-3))
    if digest[::-1].hex() != archive["hash"] or int.from_bytes(digest,"little") > target:
        raise ValueError("Incorrect genesis proof of work")


def literal(data):
    return "\n".join('    "' + data[i:i+96] + '"' for i in range(0,len(data),96))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    for net in RECORD_DIGESTS:
        parser.add_argument("--"+net,type=Path,required=True)
    args = parser.parse_args()
    root = args.workspace.resolve()
    pin_files = ["qbitcoin/qbit","qbitcoin/contrib/caprover/node.sh","qbitcoin/contrib/release/test_miner.py",
                 "qbitcoin/doc/qbitcoin-networks.md","wallet/server.py","explorer/chain.py","swap/qbitswap/catalog.py"]
    support = root/".qbit-team/tools"
    if support.is_dir():
        pin_files += [str(p.relative_to(root)) for p in support.glob("*.py")
                      if any(("@QBIT_"+n.upper()+"_GENESIS@") in p.read_text() for n in RECORD_DIGESTS)]
    compiled = root/"qbitcoin/src/kernel/permissioned_genesis.h"
    original_header = compiled.read_text()
    changes = {root/f: (root/f).read_text() for f in pin_files}
    changes[compiled] = original_header
    for name in RECORD_DIGESTS:
        archive = json.loads(getattr(args,name).read_text())
        validate(archive,name)
        prefix = name.upper()
        initial = f'inline constexpr SealedGenesis {prefix}_GENESIS{{"", "", "", 0, 0}};'
        installed = (f'inline constexpr SealedGenesis {prefix}_GENESIS{{\n'
                     + literal(archive["record"])+',\n'+literal(archive["approvals"])
                     + f',\n    "{archive["hash"]}", {archive["extra_nonce"]}U, {archive["nonce"]}U}};')
        if name == "aden":
            old = re.search(r"inline constexpr SealedGenesis ADEN_GENESIS\{[^}]*\};", changes[compiled])
            if old and ORIGINAL_ADEN_HASH in old.group():
                changes[compiled] = changes[compiled].replace(old.group(), installed)
            magic = bytes.fromhex(inspect(bytes.fromhex(archive["record"]))[0]["p2p_magic"])
            new_magic = "ADEN_MAGIC{" + ", ".join(f"0x{b:02x}" for b in magic) + "}"
            changes[compiled] = changes[compiled].replace("ADEN_MAGIC{0xe0, 0x1b, 0xe1, 0xa2}", new_magic)
            if new_magic not in changes[compiled]:
                raise ValueError("Unexpected Aden P2P identifier")
            for f in pin_files:
                changes[root/f] = changes[root/f].replace(ORIGINAL_ADEN_HASH, archive["hash"])
        if initial not in changes[compiled] and installed not in changes[compiled]:
            raise ValueError(f"Unexpected {name} release source")
        changes[compiled] = changes[compiled].replace(initial,installed)
        marker = f"@QBIT_{prefix}_GENESIS@"
        for f in pin_files:
            path = root/f
            if f in pin_files[:6] and (name=="main" or not f.endswith("test_miner.py")):
                if marker not in changes[path] and archive["hash"] not in changes[path]:
                    raise ValueError(f"Missing {name} genesis pin in {path}")
            changes[path] = changes[path].replace(marker,archive["hash"])
    # Validate every archive and destination before writing. Re-running completes interrupted installs.
    for path, contents in changes.items():
        if contents != path.read_text():
            path.write_text(contents)


if __name__ == "__main__":
    main()
