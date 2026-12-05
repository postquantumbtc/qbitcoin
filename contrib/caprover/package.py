#!/usr/bin/env python3
"""Archive the build inputs from a single Core commit for CapRover."""

import argparse
import os
import subprocess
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default="HEAD", help="Git revision to deploy (default: HEAD)")
    parser.add_argument("--output", type=Path, help="Output tar path")
    args = parser.parse_args()
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", args.commit + "^{commit}"],
        cwd=ROOT, text=True,
    ).strip()
    target = args.output or ROOT / "build" / f"qbitcoin-{commit}.tar"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        temporary = Path(work) / "source.tar"
        subprocess.run(
            ["git", "archive", "--format=tar", "--output", str(temporary.resolve()), commit, "--", *SOURCES, *DEPLOY],
            cwd=ROOT, check=True,
        )
        os.replace(temporary, target)
    print(target)


if __name__ == "__main__":
    main()
