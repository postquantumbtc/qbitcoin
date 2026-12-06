# Qbitcoin

Anyone can run Qbitcoin Core, verify the blockchain, create a wallet, and send or receive QBIT. Producing a block requires SHA-256d proof of work and a signature from an authorized miner. Mainnet is the live network. Aden is the test network.

## Connect a node and mine

### 1. Open the Core folder

Download the Core archive for your operating system and extract it. On a Mac with Apple Silicon, choose the archive ending in `macos-arm64.tar.gz`. [Download Qbitcoin Core](https://github.com/postquantumbtc/qbitcoin/releases/latest)

Open **two terminals in the extracted folder**. You should see `qpeer`, `qbit`, `qcli`, and `bin` there. On macOS, you can type `cd` followed by a space, drag the extracted folder from Finder into Terminal, and press Return. Do this in both terminals.

### 2. Start the peer bridge in Terminal 1

On macOS or Linux, check `python3 --version`. Use Python 3.10 or newer. If your newer Python is installed as `python3.14`, use that name on the first line.

```bash
python3 -m venv .venv-peer
source .venv-peer/bin/activate
python -m pip install -r contrib/peer/requirements.txt
./qpeer
```

Wait for `Local peer for main: 127.0.0.1:19338` and **leave Terminal 1 open**. This address belongs to the bridge running on your computer. On later starts, you only need `source .venv-peer/bin/activate` and `./qpeer`.

### 3. Start Core in Terminal 2, then add the peer

```bash
source .venv-peer/bin/activate
./qbit start
```

Wait for **`Qbitcoin main ready (127.0.0.1:9332).`** On a fresh Mac, this command creates `~/Library/Application Support/Qbitcoin/` and starts the node. A fresh installation works with the default settings, without creating `qbitcoin.conf` yourself.

Now add the bridge to the running node and check the connection.

```bash
./qcli addnode 127.0.0.1:19338 add
./qcli getpeerinfo
./qcli getblockchaininfo
```

- The peer is **connected** when `getpeerinfo` shows `127.0.0.1:19338` in `addr` and a `version` greater than zero. If it shows `[]`, check that Terminal 1 is still running, wait a few seconds, and run `getpeerinfo` again.
- The node is **synchronized** when `bestblockhash` in `getblockchaininfo` matches `data.node_hash` in the public network status. [Mainnet status](https://explorer.postquantumbtc.org/api/v1/network)

**Your node is now verifying Mainnet.** To stop it, run `./qcli stop`. The next time you start Core, run `addnode` once again, or use the optional setting below.

### Reconnect automatically after a restart

After the first start, create or edit `qbitcoin.conf` in the Core data folder. Add the `addnode` line to the existing `[main]` section, or create that section if it is missing.

```ini
[main]
addnode=127.0.0.1:19338
```

| Operating system | Core data folder |
| --- | --- |
| macOS | `~/Library/Application Support/Qbitcoin/` |
| Linux | `~/.qbitcoin/` |
| Windows | `%LOCALAPPDATA%\Qbitcoin\` or `%APPDATA%\Qbitcoin\` for an existing installation there |

Restart Core to apply the setting. Keep `qpeer` running whenever you want to use the bridge. `addnode=` allows Core to connect to other peers too. If you previously used `connect=` to restrict outgoing connections to this bridge, replace that line with `addnode=` to allow other peers. If you previously set `networkactive=0`, change it to `1`.

### Connect to Aden testnet

Use the same Core folder and Python environment. Activate the environment in both terminals as above.

**Terminal 1**

```bash
./qpeer --network aden
```

**Terminal 2**

```bash
./qbit --network aden start
./qcli --network aden addnode 127.0.0.1:49338 add
./qcli --network aden getpeerinfo
./qcli --network aden getblockchaininfo
```

For automatic reconnection on Aden, put `addnode=127.0.0.1:49338` under `[aden]` in `qbitcoin.conf`. [Aden status](https://explorer.postquantumbtc.org/aden/api/v1/network)

### Windows PowerShell

Open both PowerShell windows in the extracted Core folder. In the first window, check that `py -3 --version` reports Python 3.10 or newer, then run the one-time setup.

```powershell
py -3 -m venv .venv-peer
.\.venv-peer\Scripts\python.exe -m pip install -r contrib/peer/requirements.txt
```

Start the bridge in the first window.

```powershell
.\.venv-peer\Scripts\python.exe qpeer
```

Start Core and add the peer in the second window.

```powershell
.\.venv-peer\Scripts\python.exe qbit start
.\.venv-peer\Scripts\python.exe qcli addnode 127.0.0.1:19338 add
.\.venv-peer\Scripts\python.exe qcli getpeerinfo
```

These commands use the environment directly. For Aden, use the same `--network aden` arguments and port `49338` shown above.

## Mainnet and Aden

| Network | Address prefix | Local bridge used by `addnode` | Native P2P | Local RPC |
| --- | --- | ---: | ---: | ---: |
| Mainnet | `qbc1z…` | 19338 | 9333 | 9332 |
| Aden testnet | `aden1z…` | 49338 | 49333 | 49332 |

Each network has its own signed genesis block. You can check your local genesis with `./qcli getblockhash 0` on Mainnet or `./qcli --network aden getblockhash 0` on Aden. [Expected genesis hashes](https://github.com/postquantumbtc/qbitcoin/blob/main/doc/qbitcoin-networks.md)

## Mining with a registered key

Once your node is connected and synchronized, an authorized miner can produce a block with its registered private key and a receiving address for the selected network. Use OpenSSL with ML-DSA-87 support.

```bash
./qbit mine YOUR_MAINNET_ADDRESS --miner-key miner.private.pem
```

For Aden, use `./qbit --network aden mine YOUR_ADEN_ADDRESS --miner-key miner.private.pem`. The command prints the accepted block hash and exits. Use `--blocks N` to mine more.

`bootstrapmining=1` is a launch setting for the initial authorized miner producing a new chain’s first block. A node joining an existing network uses the normal connection steps above, even when its local height starts at zero.

## Project reserve and miner registration

Mainnet and Aden each pay **1,050,000 QBIT** in block 1 to the project reserve, within the **21,000,000 QBIT** supply cap. The reserve can first be spent in block 101. Ordinary mining rewards start at 50 QBIT in block 2. Aden uses its own reserve address and the same coinbase maturity. [Issuance and maturity](https://github.com/postquantumbtc/qbitcoin/blob/main/doc/qbitcoin-networks.md#starting-from-genesis)

To register a miner, generate its key pair on the miner’s own device. Keep `miner.private.pem` there and share `miner.public.pem` with the administrators.

```bash
openssl genpkey -algorithm ML-DSA-87 -aes-256-cbc -out miner.private.pem
openssl pkey -in miner.private.pem -pubout -out miner.public.pem
```

Prepare the registration request using a synchronized node.

```bash
./qbit authority prepare grant miner.public.pem --out grant.qbit
```

Two of the three administrators sign the **same `grant.qbit` file**, each on their own device.

```bash
# Administrator A
./qbit authority sign grant.qbit --key admin-a.private.pem --out a.sig
```

```bash
# Administrator B
./qbit authority sign grant.qbit --key admin-b.private.pem --out b.sig
```

Give the request and both `.sig` files to an already-authorized miner. On that miner’s machine, queue the registration for inclusion in a block.

```bash
./qbit authority submit grant.qbit --signature a.sig --signature b.sig
```

The new miner can produce blocks starting with the block **after** the registration is confirmed. To withdraw authorization, prepare a `revoke` request. For Aden, use `--network aden` before `authority` on every command.

## Wallets and developer reference

- **Wallets and payments.** Create a wallet, generate a receiving address, send QBIT, and check confirmations. `backupwallet` backs up the wallet’s receiving and change keys. [Wallet and API guide](https://github.com/postquantumbtc/qbitcoin/blob/main/doc/qbitcoin-integration.md)
- **Third-party wallet compatibility.** A Qbitcoin address encodes the SHA-256 hash of a 2,592-byte raw ML-DSA-87 public key as a Bech32m witness v2 program. The integration guide includes Mainnet and Aden test vectors. [Address derivation and test vectors](https://github.com/postquantumbtc/qbitcoin/blob/main/doc/qbitcoin-integration.md#generate-and-check-a-receiving-address)
- **Deployment.** The operator guide covers the public P2P gateway, network-specific storage, and CapRover deployment. [CapRover guide](https://github.com/postquantumbtc/qbitcoin/blob/main/doc/caprover.md)

<details>
<summary>Transaction signing details</summary>

### Spending rules

- A native witness v2 output uses the script `OP_2 PUSH32 SHA256(public_key)`. Spendable outputs commit to one key. `OP_RETURN` can carry data or a witness commitment. Consensus rejects legacy P2PKH, P2SH, SegWit v0, Taproot and multisignature outputs.
- A spend has an empty `scriptSig`. Its witness contains the signature followed by the 2,592-byte public key. The signature is 4,627 bytes. An explicit sighash type appends one byte.
- The signed message is the 32-byte BIP341 key-path signature hash without an annex, rehashed with the tag `Qbitcoin/ML-DSA-87/SigHash`. Pure ML-DSA signs these bytes with an empty context as specified in FIPS 204. The default sighash commits to all inputs, the amounts and scripts of the spent outputs, and all new outputs. [BIP341 signature hash](https://github.com/bitcoin/bips/blob/master/bip-0341.mediawiki#common-signature-message)

</details>

### Build and verify from source

From the source checkout, use CMake 3.22 or newer, a C compiler, a C++20 compiler, and Python 3.10 or newer.

```bash
cmake -S . -B build -DENABLE_IPC=OFF -DBUILD_TESTS=ON -DBUILD_UTIL=ON
cmake --build build --parallel --target qbitd qbit-cli qbit-util test_qbit
build/bin/test_qbit --run_test=argsman_tests,mldsa87_tests
python3 test/functional/feature_qbitcoin_mldsa87.py --configfile=build/test/config.ini
```

Qbitcoin and Bitcoin Core use the MIT license. The ML-DSA implementation carries its own license. [Core license](https://github.com/postquantumbtc/qbitcoin/blob/main/COPYING) · [ML-DSA license](https://github.com/postquantumbtc/qbitcoin/blob/main/src/crypto/mldsa-native/LICENSE)
