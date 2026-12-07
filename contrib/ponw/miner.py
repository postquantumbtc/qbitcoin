"""Mine a PoNW v1 candidate on Apple's Neural Engine, then prove the winning product."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

import coremltools as ct
from coremltools.converters.mil import Builder as mb
from coremltools.converters.mil.mil import types
from coremltools.models.compute_device import MLNeuralEngineComputeDevice
from coremltools.models.compute_plan import MLComputePlan
import numpy as np


SIDE = 64
WIRE_MARKER = 0xff504e57
MAX_PROOF = 384 * 1024


def sha(data):
    return hashlib.sha256(data).digest()


def tagged(tag, data):
    prefix = sha(("Qbitcoin/PoNW/v1/" + tag).encode("ascii"))
    return sha(prefix + prefix + data)


def operands(seed):
    def expand(side):
        raw = b"".join(sha(seed + struct.pack("<BI", side, i)) for i in range(SIDE * SIDE // 32))
        return np.frombuffer(raw, dtype=np.int8).reshape((SIDE, SIDE))
    return expand(0), expand(1)


def digits(matrix):
    # Balanced base-eight digits. Every partial dot product stays within
    # [-1024, 1024], so FP16 represents every multiply and partial sum exactly.
    value = matrix.astype(np.int16)
    low = (value + 4) % 8 - 4
    value = (value - low) // 8
    middle = (value + 4) % 8 - 4
    return low, middle, (value - middle) // 8


class NeuralEngine:
    def __init__(self):
        shape = (1, SIDE, 3 * SIDE, 3 * SIDE)
        specs = [mb.TensorSpec(shape=shape, dtype=types.fp16) for _ in range(2)]

        @mb.program(input_specs=specs, opset_version=ct.target.macOS15)
        def multiply(left, right):
            products = mb.mul(x=left, y=right, name="digit_products")
            return mb.conv(x=products, weight=np.ones((1, SIDE, 1, 1), dtype=np.float16),
                           name="dot_products")

        units = ct.ComputeUnit.CPU_AND_NE
        self.model = ct.convert(multiply, convert_to="mlprogram",
                                minimum_deployment_target=ct.target.macOS15, compute_units=units)
        plan = MLComputePlan.load_from_path(self.model.get_compiled_model_path(), compute_units=units)
        assigned = set()
        for op in plan.model_structure.program.functions["main"].block.operations:
            usage = plan.get_compute_device_usage_for_mlprogram_operation(op)
            if usage and isinstance(usage.preferred_compute_device, MLNeuralEngineComputeDevice):
                assigned.add(op.operator_name.split(".")[-1])
        if not {"mul", "conv"}.issubset(assigned):
            raise RuntimeError("Core ML did not assign both matrix operations to the Neural Engine")
        self.shape = shape

    def product(self, a, b):
        # Explicitly pack both operands. A broadcast inside Core ML can move
        # either the elementwise multiplication or the channel sum to the CPU.
        a = np.concatenate(digits(a), axis=0).T[None, :, :, None]
        b = np.concatenate(digits(b), axis=1)[None, :, None, :]
        inputs = {name: np.ascontiguousarray(np.broadcast_to(value, self.shape), dtype=np.float16)
                  for name, value in (("left", a), ("right", b))}
        partials = self.model.predict(inputs)["dot_products"].reshape(3, SIDE, 3, SIDE).astype(np.int32)
        result = np.zeros((SIDE, SIDE), dtype=np.int32)
        for i in range(3):
            for j in range(3):
                result += partials[i, :, j, :] * (8 ** (i + j))
        return result


def compact_size(n):
    if n < 253:
        return bytes([n])
    return b"\xfd" + struct.pack("<H", n) if n <= 65535 else b"\xfe" + struct.pack("<I", n)


def mine(worker, payout, template):
    prover = worker.with_name("qbit-ponw-prove")
    if not prover.is_file():
        raise RuntimeError("Build the qbit-ponw-prover target to mine a PoNW block")
    raw = subprocess.check_output([worker, "prepareponwblock", payout], input=json.dumps(template), text=True)
    block = bytes.fromhex(raw)
    genesis = bytes.fromhex(template["ponw_genesis"])[::-1]
    target = int(template["target"], 16)
    engine = NeuralEngine()
    started = time.monotonic()
    for nonce in range(1 << 32):
        header = block[:76] + struct.pack("<I", nonce)
        seed = tagged("seed", genesis + sha(sha(header)))
        product = engine.product(*operands(seed))
        digest = sha(product.astype("<i4", copy=False).tobytes())
        if int.from_bytes(tagged("score", seed + digest), "little") > target:
            continue
        found = time.monotonic()
        proof = subprocess.check_output([prover, seed.hex(), digest.hex()])
        if not 0 < len(proof) <= MAX_PROOF:
            raise ValueError("PoNW proof exceeds the protocol size limit")
        unit = "attempt" if nonce == 0 else "attempts"
        print(f"PoNW completed {nonce + 1} {unit} in {found - started:.3f} s, "
              f"proved in {time.monotonic() - found:.3f} s, proof {len(proof)} bytes",
              file=sys.stderr)
        return (header[:72] + struct.pack("<I", WIRE_MARKER) + header[72:] + digest +
                compact_size(len(proof)) + proof + block[80:]).hex()
    return None


if __name__ == "__main__":
    result = mine(Path(sys.argv[1]), sys.argv[2], json.load(sys.stdin))
    if result is None:
        sys.exit(os.EX_TEMPFAIL)  # Request a fresh coinbase and nonce range.
    print(result)
