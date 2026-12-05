#!/usr/bin/env python3
"""Package the current Core sources for CapRover without including local node data."""

import os
import subprocess
import tarfile
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCES = (
    "CMakeLists.txt", "libbitcoinkernel.pc.in", "COPYING", "cmake", "src", "share",
    "contrib/filter-lcov.py", "contrib/devtools/split-debug.sh.in",
    "doc/CMakeLists.txt", "doc/Doxyfile.in", "test/CMakeLists.txt",
    "test/config.ini.in", "test/with_sanitizer_env.py.in", "test/fuzz/test_runner.py",
)
DEPLOY = ("captain-definition", "Dockerfile", ".dockerignore", "contrib/caprover/node.sh")


def main():
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", *SOURCES], cwd=ROOT)
    names = set(os.fsdecode(tracked).rstrip("\0").split("\0")) | set(DEPLOY)
    target = ROOT / "build" / "qbitcoin-caprover.tar"
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        temp = Path(work) / target.name
        with tarfile.open(temp, "w") as archive:
            for name in sorted(names):
                archive.add(ROOT / name, arcname=name, recursive=False)
        os.replace(temp, target)
    print(target)


if __name__ == "__main__":
    main()
