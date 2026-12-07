"""Check deterministic ANE results and measure complete nonce attempts on this device."""
import argparse
import json
import math
import struct
import time

import numpy as np

from miner import NeuralEngine, operands, sha, tagged


def initial_bits(rate, proof_seconds):
    """Calibrate one serial miner to a 600-second interval, including proof latency."""
    if proof_seconds >= 600:
        return None
    attempts = max(1.0, rate * (600 - proof_seconds))
    numerator, denominator = attempts.as_integer_ratio()
    target = min(((1 << 256) * denominator) // numerator - 1, 0x7fffff << 232)
    size = (target.bit_length() + 7) // 8
    mantissa = target >> (8 * (size - 3)) if size > 3 else target << (8 * (3 - size))
    if mantissa & 0x800000:
        mantissa >>= 8
        size += 1
    return f"{size << 24 | mantissa:08x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempts", type=int, default=128)
    parser.add_argument("--proof-seconds", type=float, help="Measured time to prove a winning product")
    args = parser.parse_args()
    if args.attempts < 1:
        parser.error("--attempts must be positive")
    if args.proof_seconds is not None and (not math.isfinite(args.proof_seconds) or args.proof_seconds < 0):
        parser.error("--proof-seconds must be a finite, nonnegative number")
    engine = NeuralEngine()
    for seed, digest in [
        (bytes(range(32)), "4697f3605b1e409f902a23ed4bdb9d7658886a6c61230436ede572f2cdb1c34c"),
        (bytes(32), "183637523575a0aec5be9bc41babcca5d18f12f1100a27b4a39763cfb9669c40"),
    ]:
        result = engine.product(*operands(seed))
        assert sha(result.astype("<i4").tobytes()).hex() == digest
    for a, b in [(-128, -128), (127, -128), (127, 127)]:
        inputs = [np.full((64, 64), v, np.int8) for v in (a, b)]
        assert np.all(engine.product(*inputs) == a * b * 64)

    mining, replay = [], []
    for nonce in range(args.attempts):
        start = time.perf_counter_ns()
        header = bytes(76) + struct.pack("<I", nonce)
        seed = tagged("seed", bytes(32) + sha(sha(header)))
        a, b = operands(seed)
        result = engine.product(a, b)
        tagged("score", seed + sha(result.astype("<i4", copy=False).tobytes()))
        mining.append(time.perf_counter_ns() - start)
        start = time.perf_counter_ns()
        left, right = operands(seed)
        reference = left.astype(np.int32) @ right.astype(np.int32)
        tagged("score", seed + sha(reference.astype("<i4", copy=False).tobytes()))
        replay.append(time.perf_counter_ns() - start)
        np.testing.assert_array_equal(result, reference)
    rate = args.attempts * 1e9 / sum(mining)
    result = dict(attempts=args.attempts, attempts_per_second=rate,
                  ane_p95_ms=float(np.percentile(mining, 95)) / 1e6,
                  cpu_replay_p95_ms=float(np.percentile(replay, 95)) / 1e6)
    if args.proof_seconds is not None:
        result.update(proof_seconds=args.proof_seconds, initial_bits=initial_bits(rate, args.proof_seconds))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
