# Proof of Neural Work

Mainnet and Aden use the PoNW v2 matrix puzzle from block 1. The shipped worker runs the search on Apple’s Neural Engine. Each full node independently recomputes the winning matrix product using signed integer arithmetic on its CPU. Anyone can submit a valid block. [Mining setup](../README.md#mine-with-apple-neural-engine)

## Computing the work

1. Serialize the usual 80-byte header with its actual compact target and nonce. Its double SHA-256 digest is the block ID. Use the raw digest bytes throughout the puzzle. RPC displays block hashes with the bytes reversed.
2. Compute the seed with the tagged hash `Qbitcoin/PoNW/v2/seed` of the network genesis hash followed by the block ID. Tagged hashing uses SHA-256 of the UTF-8 tag, repeated twice as a prefix to the input.
3. Expand two 64 × 64 matrices. For side 0 (left) and side 1 (right), concatenate SHA-256 of `seed || side:u8 || counter:u32le` for counters 0 through 127. Read each byte as a signed two’s-complement 8-bit value and fill the matrices in row-major order.
4. Multiply the matrices. Serialize the 4,096 signed results as 32-bit little-endian integers in row-major order and hash them once with SHA-256. The resulting 32 bytes are the product commitment.
5. Compute the tagged hash `Qbitcoin/PoNW/v2/score` of `seed || commitment`. Its unsigned little-endian value must be at most the target. A node can check the score first, then recompute the commitment and compare all 32 bytes.

Genesis uses its pinned 80-byte header. For each later block the wire header and disk index encode the usual first 72 bytes, the four marker bytes `50 4e 32 ff`, the actual four-byte target, four-byte nonce and 32-byte commitment. The header is exactly 116 bytes. The target and nonce are little-endian. The public template rule is `!ponw-v2`. [Network identities and difficulty](qbitcoin-networks.md)

## Checking an implementation

For a seed consisting of the bytes 0 through 31 in order, the expected product commitment in wire order is `4697f3605b1e409f902a23ed4bdb9d7658886a6c61230436ede572f2cdb1c34c`. For 32 zero bytes it is `183637523575a0aec5be9bc41babcca5d18f12f1100a27b4a39763cfb9669c40`.

On a supported Mac, install the mining dependencies from the README. Build a test-enabled node and run the two-node demo. It exercises mining, CPU verification, header relay, the transaction index and restart.

```sh
cmake -S . -B build -DBUILD_TESTS=ON
cmake --build build --target qbitd qbit-cli qbit-util
python contrib/ponw/test_regtest.py --bin-dir build/bin --directory /tmp/qbit-matrix-demo
python contrib/ponw/benchmark.py --attempts 128
```

A CPU-only node can replay the demo with `--replay /path/to/retained-demo` in place of `--directory`. Core's unit tests also check the matrix vectors on a CPU. Hardware placement is a property of the supplied worker. Consensus validates the mathematical result, and other hardware can implement the same arithmetic. The worker checks Core ML placement of the multiply and sum operations. Its balanced base-eight decomposition keeps partial dot products exactly representable in FP16.
