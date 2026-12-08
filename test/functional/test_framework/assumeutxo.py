# Copyright (c) 2026 The Qbitcoin developers
# Distributed under the MIT software license, see the accompanying file COPYING.
"""The native regtest chain shared by the kernel and snapshot tests."""

import hmac

from functools import cache
from pathlib import Path

from .messages import MAGIC_BYTES
from .util import assert_equal

# Start three days after genesis so an empty node is in initial block download.
FIXTURE_MOCKTIME = 1796428800 + 3 * 24 * 60 * 60
FIXTURE_PATH = Path(__file__).resolve().parents[3] / "src/test/util/data/regtest_blocks.raw"
SNAPSHOT_HEIGHT = 299
SNAPSHOT_BLOCK = "76585552c162b6f51c37c4f119bd13dcc9e73ddb1d5a309bc804de5935b1871e"
SNAPSHOT_HASH = "a7514aaf3472e53a5ff4e5ac4f32c4b035c9e40364bbb5908eb05b8d83c527c6"
# First child of the all-zero descriptor root, only for the local test chain.
PAYOUT_ADDRESS = "qbcrt1zjca38t2nl77dcnehm3wphvtt78fm89xq6vfyejxjk6zzygjfpkxqs803mx"
_SIGNING_KEY = "mldsa87:" + hmac.digest(bytes(32), b"Qbitcoin/ML-DSA-87/child" + bytes(4), "sha256").hex()


@cache
def fixture_blocks():
    blocks = []
    with FIXTURE_PATH.open("rb") as stream:
        while magic := stream.read(4):
            assert_equal(magic, MAGIC_BYTES["regtest"])
            size = int.from_bytes(stream.read(4), "little")
            block = stream.read(size)
            assert size and len(block) == size
            blocks.append(block.hex())
    assert_equal(len(blocks), SNAPSHOT_HEIGHT)
    return tuple(blocks)


def load_fixture(node, height):
    """Submit the missing fixture blocks from the current tip through height."""
    assert 0 <= node.getblockcount() <= height <= SNAPSHOT_HEIGHT
    for block in fixture_blocks()[node.getblockcount():height]:
        assert_equal(node.submitblock(block), None)
    assert_equal(node.getblockcount(), height)


def sign_fixture_spend(node, prev_tx, outputs):
    coin = prev_tx["vout"][0]
    prevout = {"txid": prev_tx["txid"], "vout": 0}
    raw = node.createrawtransaction([prevout], outputs)
    signed = node.signrawtransactionwithkey(raw, [_SIGNING_KEY], [{
        **prevout, "scriptPubKey": coin["scriptPubKey"]["hex"], "amount": coin["value"],
    }])
    assert signed["complete"]
    return signed["hex"]
