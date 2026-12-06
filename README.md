# Qbitcoin

Qbitcoin is a Bitcoin Core fork with its own genesis block. Each spendable output, including a block reward, commits to an ML-DSA-87 public key. Nodes verify the signature on every spend. Mining uses SHA-256d. Mainnet targets a 10-minute block interval and halves the subsidy every 210,000 blocks. The signature implementation is pinned in this repository. [Bitcoin Core source revision](https://github.com/bitcoin/bitcoin/commit/9846bf760be0104ff1f40f790737ab7d522b3941) · [NIST FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [mldsa-native source revision](src/crypto/mldsa-native/UPSTREAM.md)

## Mainnet and Chernobyl

| Network | Slug | Address prefix | P2P | Local RPC |
| --- | --- | --- | ---: | ---: |
| Mainnet | `main` | `qbc1z…` | 9333 | 9332 |
| Chernobyl testnet | `chernobyl` | `chernobyl1z…` | 49333 | 49332 |

CapRover runs one Core node for the selected chain. The same source image serves either network with a dedicated volume. Operator PCs can mine using their own CPU and submit blocks over SSH. [CapRover deployment and remote mining](doc/caprover.md) · [Network operator guide](doc/qbitcoin-networks.md) · [Wallet and API integration](doc/qbitcoin-integration.md)

## Connect a node and mine

Download and extract the latest Core archive for your OS. Open both terminals in the extracted folder containing `qpeer`, `qcli` and `qbit`. Install Python 3.10 or newer. The release includes the native mining worker. [Core downloads](https://github.com/postquantumbtc/qbitcoin/releases/latest)

**1. Start the peer bridge in the first terminal and leave it open.** Check `python3 --version`. If it reports an older Python, use your installed version for the first command, for example `python3.14 -m venv .venv-peer`. Create the environment and install the dependency once. On later starts, activate it and run `./qpeer`.

```bash
python3 -m venv .venv-peer
source .venv-peer/bin/activate
python -m pip install -r contrib/peer/requirements.txt
./qpeer
```

**2. Connect your node in the second terminal.**

```bash
source .venv-peer/bin/activate
./qbit start
./qcli addnode 127.0.0.1:19338 add
./qcli getconnectioncount
./qcli getblockchaininfo
```

Run `addnode` once per node session. Wait for at least one connection and for `initialblockdownload` to read `false`.

**3. Mine to your own receiving address.** Replace `YOUR_MAINNET_ADDRESS` with your `qbc1z…` address. The command prints the hash of an active-chain block and then exits. Use `--blocks N` to mine more.

```bash
./qbit mine YOUR_MAINNET_ADDRESS
```

For Chernobyl, add `--network chernobyl` immediately after each launcher, use loopback port `49338` and supply your `chernobyl1z…` address.

In Windows PowerShell, create the environment with `py -3 -m venv .venv-peer` and activate it in each terminal with `.\.venv-peer\Scripts\Activate.ps1`. Use `python qpeer`, `python qcli` and `python qbit` with the same arguments.

## Build the CLI

With CMake 3.22 or later, a C compiler and a C++20 compiler, build the client and the CPU worker on each mining PC. Python 3.10 or later runs the mining command. [Build dependencies](doc)

```sh
cmake -S . -B build -DENABLE_IPC=OFF -DBUILD_TESTS=OFF -DBUILD_UTIL=ON
cmake --build build --parallel --target qbit-cli qbit-util
./qbit --help
./qbit --network chernobyl mine --help
```

To run an independent peer, also build the `qbitd` target. For querying a local node, `./qcli --network chernobyl getblockchaininfo` returns its chain and tip. Use `./qcli --network chernobyl watch 0 --mempool` to follow blocks and pending transactions.

## Spending rules

- A native witness v2 output uses the script `OP_2 PUSH32 SHA256(public_key)`. Spendable outputs commit to one key. `OP_RETURN` can carry data or a witness commitment. Consensus rejects legacy P2PKH, P2SH, SegWit v0, Taproot and multisignature outputs.
- A spend has an empty `scriptSig`. Its witness contains the signature followed by the 2,592-byte public key. The signature is 4,627 bytes. An explicit sighash type appends one byte.
- The signed message is the 32-byte BIP341 key-path signature hash without an annex, rehashed with the tag `Qbitcoin/ML-DSA-87/SigHash`. Pure ML-DSA signs these bytes with an empty context as specified in FIPS 204. The default sighash commits to all inputs, the amounts and scripts of the spent outputs, and all new outputs. [BIP341 signature hash](https://github.com/bitcoin/bips/blob/master/bip-0341.mediawiki#common-signature-message)

## Third-party wallet compatibility

Export the **2,592-byte raw FIPS 204 ML-DSA-87 public key** from the recipient's tool. OpenSSL provides it through `EVP_PKEY_get_raw_public_key`. Use the exported key to derive the Chernobyl receiving address. The spending key stays in the recipient's wallet. [OpenSSL ML-DSA key format](https://docs.openssl.org/3.6/man7/EVP_PKEY-ML-DSA/)

```sh
./qbit --network chernobyl derive-address receiver.pub
# For a public key encoded as one line of 5,184 hexadecimal characters
./qbit --network chernobyl derive-address --hex receiver.pub.hex
```

To implement an address generator, hash the raw public key once with SHA-256. Encode the resulting 32 bytes, in the same order, as a Bech32m witness v2 program. The human-readable prefix is `chernobyl` on Chernobyl and `qbc` on mainnet. The output script in hex is `5220` followed by the 64 hexadecimal characters of the digest. Compare receiving addresses and verify spending against the rules above.

A third-party `bc1z…` address carrying a 64-byte program exceeds the 40-byte Bitcoin SegWit program limit even if its checksum verifies. Its 113 characters also exceed the 90-character Bech32m limit. The tool's format specification defines what its 64 bytes represent. [BIP 173](https://bips.dev/173/) · [BIP 350](https://bips.dev/350/)

**Interoperability test vector.** The public test seed consists of the consecutive bytes `00` through `1f`. Use this key only for testing. [Key and signature test](src/test/mldsa87_tests.cpp)

| Field | Expected value |
| --- | --- |
| SHA-256 of the raw public key | `91dc389cfaa01470b7f66eee45a4ae9026d154817c754dfe22298b3fa241ffcd` |
| Mainnet address | `qbc1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxsf76jqg` |
| Chernobyl address | `chernobyl1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxslgcgka` |

## Wallets and backups

The wallet generates two independent random 32-byte roots, one for receiving and one for change. It derives each child seed as `HMAC-SHA256(root, "Qbitcoin/ML-DSA-87/child" || LE32(index))`. The public ranged descriptor contains the SHA-256 digest of the root. A locked wallet can use precomputed addresses. Deriving new addresses and signing spends require access to the root.

A `backupwallet` backup contains both roots and the address pool. Private descriptors exported with `listdescriptors true` can regenerate addresses and authorize spending. An external signer can pass the 32-byte **child** seed in hex with the prefix `mldsa87:` to `signrawtransactionwithkey`. In an incomplete PSBT, the BIP174 proprietary input field `qbitcoin` (subtype 1) stores the signature and public key.

## Verification

Use Python 3.10 or newer for the functional test. If the system `python3` is older, run the script with the interpreter used to configure CMake.

```sh
cmake -S . -B build-tests -DENABLE_IPC=OFF -DBUILD_TESTS=ON
cmake --build build-tests --parallel --target qbitd qbit-cli qbit-util test_qbit
build-tests/bin/test_qbit --run_test=argsman_tests,mldsa87_tests
python3 test/functional/feature_qbitcoin_mldsa87.py --configfile=build-tests/test/config.ini
```

The unit test checks independently generated OpenSSL key and signature vectors. The functional test covers wallets, payments, PSBTs, block acceptance and invalid signatures with two nodes. Some inherited Bitcoin Core tests assume Bitcoin's genesis block and classical spending scripts.

Qbitcoin and Bitcoin Core use the [MIT license](COPYING). The ML-DSA implementation has its own [license](src/crypto/mldsa-native/LICENSE).
