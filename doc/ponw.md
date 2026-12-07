# Proof of Neural Work

Mainnet and Aden activate Proof of Neural Work at height 1. The miner searches for a 64 × 64 integer matrix product whose score meets the block target. It proves the winning product with a RISC Zero succinct STARK and signs the block ID with its own ML-DSA-87 key. A peer checks the score, receipt and signature using its CPU. Both public networks start with open mining. A two-of-three on-chain policy update can require registered producer keys from the next block. [Public mining and governance](../README.md#mine-with-apple-neural-engine)

## Run the two-node demo

Use the standard Core build prerequisites, Rust with Cargo, Python 3.11, and an `openssl` on `PATH` with ML-DSA-87 support. The miner uses Apple Silicon, Core ML on macOS 15 or later, and a compatible Neural Engine. The measurements below were made on an M5. Install the local `r0vm` prover with the pinned `cargo-risczero` distribution. [Core build instructions](../INSTALL.md) · [RISC Zero installation](https://dev.risczero.com/api/zkvm/install)

```sh
rzup install cargo-risczero 3.1.0
python3.11 -m venv build-ponw/venv
. build-ponw/venv/bin/activate
python -m pip install coremltools==9.0 numpy==2.4.6

cmake -S . -B build-ponw -DBUILD_TESTS=ON -DENABLE_IPC=OFF \
  -DBUILD_PONW_PROVER=ON
cmake --build build-ponw --parallel --target qbitd qbit-cli qbit-util qbit-ponw-prover
python contrib/ponw/test_regtest.py --bin-dir build-ponw/bin
```

The test creates disposable keys and a genesis approved by two administrators. It mines through `qbit mine`, checks rejection of altered work, an invalid target and an invalid producer signature, and connects an empty peer over loopback P2P. It checks the downloaded block, coinbase transaction index, disconnect and reconnect, and recovery from disk with `-reindex`. Two nodes run concurrently. Allow time for a real proof. To retain the data, pass `--directory /path/to/new/private-directory`. This directory includes the disposable private keys.

For a CPU-only peer, build Core with `-DBUILD_TESTS=ON -DBUILD_PONW_PROVER=OFF`. It only needs the Rust verifier at build time. To repeat the network, rejection and disk checks on this build, copy just `launch.json` and `block.hex` from a retained run to a directory and run the command below. The standalone Rust test also verifies a checked-in receipt on a CPU.

```sh
python3 contrib/ponw/test_regtest.py --bin-dir build-peer/bin --replay /path/to/public-fixture
cargo test --release --locked --manifest-path src/ponw/Cargo.toml -p qbit-ponw-verifier
```

For manual mining, start each node with `-regtest -regtestponw -regtestlaunch=/path/to/launch.json`, separate fresh data directories and the same starting target. On the first miner's isolated node, use the existing `-bootstrapmining=1` launch option. Use the genesis reserve payout for height 1 when the manifest specifies an allocation.

```sh
QBIT_BIN_DIR="$PWD/build-ponw/bin" python qbit --network regtest \
  --regtestlaunch /path/to/launch.json --datadir /path/to/miner-data --rpcport 19443 \
  mine YOUR_REGTEST_ADDRESS
```

## Consensus calculation

1. Serialize the six base header fields in their Bitcoin wire order to obtain 80 bytes. The canonical block ID is the double SHA-256 of these bytes. Existing ML-DSA-87 signatures bind this ID, the genesis ID and the block height.
2. Let `tagged(t, m) = SHA256(SHA256(t) || SHA256(t) || m)`, with ASCII tags. Compute `seed = tagged("Qbitcoin/PoNW/v1/seed", genesis_id || block_id)`. Both IDs use the raw 32 digest bytes, in reverse order from their RPC display.
3. Generate each operand by concatenating 128 chunks of `SHA256(seed || side_u8 || counter_le32)` with counters 0 through 127. Use side 0 for A and side 1 for B. Interpret each byte as a signed two’s-complement INT8 in row-major order.
4. Compute `C[i,j] = sum(A[i,k] * B[k,j], k=0..63)` over mathematical integers. Every result fits in INT32. Hash the 4,096 results as consecutive little-endian signed INT32 values, in row-major order, to get `product`.
5. Compute `score = tagged("Qbitcoin/PoNW/v1/score", seed || product)`. Interpret the digest as an unsigned little-endian integer. Require `score <= target`, with the normal compact-target and contextual difficulty checks.
6. Verify a Borsh-encoded RISC Zero 3.1.0 `SuccinctReceipt<Unknown>` against the pinned guest image, successful termination and the exact 64-byte public journal `seed || product`. The verifier pins the Poseidon2 suite and recursion parameters. The image, independent integer guest source, lockfiles and a real verifier test vector are in [src/ponw](../src/ponw). [RISC Zero proof system](https://dev.risczero.com/proof-system/)

For seed `000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f`, the product digest is `4697f3605b1e409f902a23ed4bdb9d7658886a6c61230436ede572f2cdb1c34c`. The pinned guest image ID in digest byte order is `e2f0c07354e2af1115a63a5f8ca8bcd6442bca838fca219a218fe1b1f3dd5602`. To independently rebuild it, install the RISC Zero Rust 1.97.0 and C++ 2024.1.5 components and run the following check.

```sh
RISC0_BUILD_LOCKED=1 cargo build --manifest-path src/ponw/Cargo.toml \
  --locked --release -p qbit-ponw-prove --features rebuild-guest
```

## Wire format and chain selection

| Offset in bytes | Field |
| --- | --- |
| 0–71 | Version, previous ID, Merkle root and timestamp |
| 72–75 | Marker `57 4e 50 ff`, an overflowing compact target in a base header |
| 76–83 | Actual compact target and nonce as little-endian uint32 values |
| 84–115 | Raw SHA-256 product digest |
| 116 onward | Canonical CompactSize length and 1 to 393,216 proof bytes |

Headers, full blocks, compact blocks and the block index carry the proof. The canonical ID excludes it, so equivalent proofs identify the same block. Core checks a new header before crediting chainwork and rejects an altered proof without invalidating a genuine block with the same ID. The block weight charges the maximum extension size for every valid proof. A headers message carries at most eight PoNW headers. Genesis uses an 80-byte SHA-256d header. The P2P magic binds the genesis and the selected starting target.

## Difficulty and measurements

Core retains Bitcoin’s 600-second target spacing, 2,016-block retarget and factor-of-four adjustment bounds. Chain selection uses the accumulated expected number of puzzle attempts implied by each target. A proof is produced only after a winning search attempt. The public chains start at `1f01df65`. On private signed regtest, operators can set the initial target and the easiest permitted target together using `-regtestponwbits=XXXXXXXX`. The default `207fffff` gives approximately two attempts per success for a short demo.

Measure full nonce attempts, CPU replay and standalone CPU proof verification on the target machines. Pass an observed proof duration to estimate a starting compact target for one serial miner. For a search rate of `R` attempts per second and proof time `P` seconds, a 600-second interval leaves room for approximately `R × (600 − P)` attempts. The benchmark returns `null` for the initial target when proving alone takes at least 600 seconds. Independent miners, overlapping work and network delays require a separate network calibration.

```sh
python contrib/ponw/benchmark.py --attempts 256
python contrib/ponw/benchmark.py --attempts 256 --proof-seconds "$MEASURED_PROOF_SECONDS"
cargo test --manifest-path src/ponw/Cargo.toml --locked --release -p qbit-ponw-verifier \
  --test receipt measure_receipt -- --ignored --nocapture
```

The Apple miner splits each input into three balanced base-eight digits. Core ML multiplies the digits and sums each set of 64 terms with a 1 × 1 convolution. The absolute value of each partial sum is at most 1,024, which is exactly representable in FP16. The host reconstructs the INT32 result. The miner requires both operators to be assigned to the Neural Engine. On the M5, all 4,096 entries matched independent CPU arithmetic on each of 256 seeded challenges, in addition to fixed vectors and signed extrema. Instruments recorded 261 neural inference predictions in that benchmark. [Apple Core ML Instruments guide](https://developer.apple.com/videos/play/wwdc2022/10027/)

To reproduce the hardware trace with Xcode Instruments, record the Core ML template and inspect the prediction entries in the Neural Engine hardware intervals.

```sh
xcrun xctrace record --template 'Core ML' --output /tmp/ponw.trace --time-limit 60s \
  --launch -- "$VIRTUAL_ENV/bin/python" "$PWD/contrib/ponw/benchmark.py" --attempts 256
xcrun xctrace export --input /tmp/ponw.trace \
  --xpath '/trace-toc/run[@number="1"]/data/table[@schema="ane-hw-intervals"]' \
  --output /tmp/ponw-intervals.xml
```

| Measured operation | Result |
| --- | --- |
| Complete nonce search on an Apple M5, 16 GB, macOS 27.0.1 | 301.6 attempts/s over 256 attempts, p95 3.50 ms |
| Regenerate the matrices, multiply and score on the same CPU | p95 0.162 ms |
| Verify a STARK on the macOS CPU, 51 samples | p50 8.77 ms, p95 9.24 ms |
| Verify the same STARK on arm64 Linux in a VM on the M5, 51 samples | p50 9.19 ms, p95 16.60 ms |
| Prove the winning product of the first signed demo block | 483.974 seconds, 223,046 proof bytes |
| Deliver that block to a fresh local Core peer | 0.117 seconds including the P2P connection, 223,167 header bytes |

The proof timing included competition from another prover and compilation. The search benchmark ran separately. With those measurements the one-miner calibration gives `1f01df65`. A node configured with this value advertised the corresponding target in its template. The demo used the easy target and completed the search in one attempt. The accepted block ID was `6451bc361f383fa7101c3f55e2b686f643758332d8e7dec5eb6ebdfb9e6c2cf7`.

Two arm64 Linux Core nodes built with the prover disabled replayed that signed block using only the public genesis and block data. The empty peer took 0.109 seconds to connect and synchronize, then recovered the same tip after reindexing. A second Apple mining run produced a sibling block in 364.690 seconds of proving. Two nodes switched between the two equal-work branches four times using `preciousblock`.

For this matrix size, directly replaying the product on the CPU was about 57 times faster than checking its STARK at p95. At one block per ten minutes, headers of this size alone amount to about 32 MB per day. Core also retains the proof in its block index.

The STARK authenticates the winning output and seed. The consensus statement permits any machine and any exact implementation to compute it. Establishing a lower bound on the cost of searching losing nonces remains an open research question. Hardware placement is measured locally. NVIDIA and Qualcomm implementations and cross-device measurements remain open. A post-quantum security claim for the complete construction would also require analysis of the hash functions, proof parameters and quantum search advantage. [Grover’s search algorithm](https://arxiv.org/abs/quant-ph/9605043)
