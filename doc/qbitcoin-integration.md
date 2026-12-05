# Integrating a wallet or application with QBIT

Use Chernobyl for integration and mainnet for live QBIT. Configure the chain, its expected genesis hash and its endpoint together. At startup compare `getblockhash 0` from Core, or `data.hash` from the Explorer’s `/api/v1/blocks/0`, with the configured hash. Use the pair (chain, transaction ID) when storing a payment. [Network settings and genesis hashes](qbitcoin-networks.md)

## Generate and check a receiving address

In Wallet Generator, select **Qbitcoin**, then **Mainnet** or **Chernobyl**. The Qbitcoin view opens on mainnet. It can generate a new ML-DSA-87 key or use an existing raw public key. The QR code represents the address for the selected network.

1. Generate an ML-DSA-87 key pair with a cryptographically random 32-byte seed.
2. Hash the **2,592 raw public-key bytes** once with SHA-256. Preserve the byte order of the 32-byte digest.
3. Encode witness version 2 and the digest with Bech32m. Use HRP `qbc` for mainnet and `chernobyl` for Chernobyl. The output script is `52 20` followed by the digest.

The following public fixture uses the consecutive seed bytes `00` through `1f`. Use it only for interoperability tests. [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [BIP 350](https://bips.dev/350/) · [Core signature and key tests](../src/test/mldsa87_tests.cpp)

| Public fixture | Expected value |
| --- | --- |
| SHA-256 of raw public key | `91dc389cfaa01470b7f66eee45a4ae9026d154817c754dfe22298b3fa241ffcd` |
| Mainnet | `qbc1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxsf76jqg` |
| Chernobyl | `chernobyl1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxslgcgka` |

For your own public key file, run `./qbit --network chernobyl derive-address recipient.pub` from Core. Add `--hex` for a single line of 5,184 hex characters. To check your implementation against the fixture using Core alone, run the following public query.

```sh
./qcli --network chernobyl validateaddress chernobyl1zj8wr38865q28pdlkdmhytf9wjqndz4yp0365ml3z9x9nlgjpllxslgcgka
```

Expect `isvalid: true`, `witness_version: 2` and the 64-character digest in `witness_program`. The same address returns `isvalid: false` when validated on mainnet. An external signer needs the corresponding secret key and the Qbitcoin transaction signature hash. [Signing rules](../README.md#spending-rules)

## Receive and send on Chernobyl

For an optional wallet on a fresh Chernobyl node, create it once. On a CapRover container use `qbitcoin-node cli` for Core RPC. On later runs check `./qcli --network chernobyl listwallets` for the loaded wallet. The example creates an unencrypted Chernobyl wallet.

```sh
./qcli --network chernobyl -named createwallet wallet_name=dev-chernobyl load_on_startup=true
./qbit --network chernobyl address --wallet dev-chernobyl
./qbit --network chernobyl status --wallet dev-chernobyl
```

Fund the receiving address on Chernobyl. Once the wallet has a spendable balance, set `QBIT_TESTNET_RECIPIENT` to the recipient’s Chernobyl address. A successful send prints one transaction ID. The first lookup may show zero confirmations while the transaction is in the mempool.

```sh
txid=$(./qbit --network chernobyl send "${QBIT_TESTNET_RECIPIENT:?set a Chernobyl address}" 1 --wallet dev-chernobyl) &&
  ./qbit --network chernobyl transaction "$txid" --wallet dev-chernobyl
```

If the node has too little block history to estimate a fee, the wallet can return a fee estimation error. To supply an explicit **sat/vB** rate for that payment, use `./qcli --network chernobyl -rpcwallet=dev-chernobyl -named sendtoaddress address="$QBIT_TESTNET_RECIPIENT" amount=1 fee_rate=1`. Select a rate that satisfies the node’s relay policy. A confirmed transaction can also be looked up with `./qbit --network chernobyl transaction "$txid" --block "$block_hash"`. A block hash lets Core locate historical transfers when `txindex` is disabled.

For mainnet use a separately backed-up wallet, `--network main`, and the recipient’s `qbc1z…` address. The node can serve chain RPC and the Explorer without a wallet. Wallet RPC covers key generation, signing and broadcast. The CLI exposes the installed version’s parameters through `./qcli help createwallet`, `./qcli help backupwallet` and `./qcli help sendtoaddress`.

## Core JSON-RPC and the Explorer API

Core accepts authenticated JSON-RPC over HTTP POST on loopback. For example, send `{"jsonrpc":"2.0","id":1,"method":"getblockhash","params":[0]}` to `http://127.0.0.1:49332/` using HTTP Basic authentication from the Chernobyl node’s `testnet4/.cookie`. Wallet-specific calls use `/wallet/<URL-encoded-wallet-name>`. The cookie rotates when Core restarts. Keep it on the backend. Core reports payments in decimal QBIT. Use exact decimal or integer arithmetic.

The Explorer serves read-only JSON through HTTP GET. A Chernobyl client can use these requests without a Core cookie.

```sh
curl -fsS http://127.0.0.1:8789/api/v1/network
curl -fsS http://127.0.0.1:8789/api/v1/blocks/0
curl -fsS 'http://127.0.0.1:8789/api/v1/transactions?kind=transfer&limit=5'
```

Mainnet uses port `8788`. Inspect `meta.network`, `meta.indexed_height` and `meta.tip_hash` alongside `data`. Amounts ending in `_sat` are integer satoshis, with 100,000,000 satoshis per QBIT. The API exposes blocks, transactions, addresses, UTXOs, outpoints and the mempool. A transfer can lose confirmations during a reorganization. Recheck its inclusion against the current tip before crediting a deposit. [Mainnet API reference](http://127.0.0.1:8788/api) · [Chernobyl OpenAPI contract](http://127.0.0.1:8789/api/v1/openapi.json)
