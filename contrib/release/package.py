#!/usr/bin/env python3
"""Package and smoke-test the production CLI distribution for the current host."""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROGRAMS = ("qbitd", "qbit-cli", "qbit-core", "qbit-tx", "qbit-util", "qbit-wallet")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--platform", required=True, choices=("linux-x86_64", "macos-arm64", "windows-x86_64"))
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", args.tag):
        parser.error("Expected a semantic version tag")
    args.output.mkdir(parents=True, exist_ok=True)
    suffix = ".exe" if os.name == "nt" else ""
    name = f"qbitcoin-{args.tag}-{args.platform}"
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / name
        binaries = package / "bin"
        binaries.mkdir(parents=True)
        programs = PROGRAMS + (("qbit-ponw-prove",) if args.platform == "macos-arm64" else ())
        for program in programs:
            candidates = list((args.build / "bin").rglob(program + suffix))
            if len(candidates) != 1:
                raise RuntimeError(f"Expected one {program} executable, found {len(candidates)}")
            shutil.copy2(candidates[0], binaries / candidates[0].name)
        for program in ("qbitd", "qbit-cli"):
            version = subprocess.check_output([str(binaries / (program + suffix)), "-version"], text=True).splitlines()[0]
            if not version.startswith("Qbitcoin Core ") or not re.search(r"\bversion " + re.escape(args.tag) + r"(?:\s|$)", version):
                raise RuntimeError(f"Unexpected release version: {version}")
        with tempfile.TemporaryDirectory() as data:
            probe = subprocess.run([str(binaries/("qbitd" + suffix)), "-chain=regtest", "-datadir="+data],
                                   capture_output=True, text=True, timeout=12)
            if probe.returncode == 0 or "Aden" not in probe.stderr and "aden" not in probe.stderr:
                raise RuntimeError("Daemon did not reject the regression-test chain")
        for file in ("COPYING", "README.md", "qbit", "qcli", "qpeer"):
            shutil.copy2(ROOT / file, package / file)
        for name_in_doc in ("qbitcoin-networks.md", "qbitcoin-integration.md", "caprover.md", "ponw.md"):
            (package/"doc").mkdir(exist_ok=True)
            shutil.copy2(ROOT / "doc" / name_in_doc, package / "doc" / name_in_doc)
        shutil.copytree(ROOT/"contrib/peer", package/"contrib/peer", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(ROOT/"contrib/permissioned", package/"contrib/permissioned", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if args.platform == "macos-arm64":
            worker = package / "contrib" / "ponw"
            worker.mkdir()
            shutil.copy2(ROOT / "contrib/ponw/miner.py", worker)
        shutil.copy2(ROOT/"src/crypto/mldsa-native/LICENSE", package/"LICENSE-mldsa-native")
        subprocess.run([sys.executable, "-I", str(ROOT / "contrib/release/test_miner.py"), str(package)],
                       cwd=package, check=True, timeout=180)
        if os.name == "nt":
            target = args.output / (name + ".zip")
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(package.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(package.parent))
        else:
            target = args.output / (name + ".tar.gz")
            with tarfile.open(target, "w:gz") as archive:
                archive.add(package, arcname=name)
        print(target)


if __name__ == "__main__":
    main()
