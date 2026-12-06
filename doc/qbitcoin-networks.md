# Qbitcoin network identities

The public networks are mainnet and Chernobyl. A machine selects the same slug and observes the same consensus rules wherever it runs. Configure reachability, storage and credentials for each deployment. [CapRover deployment and mining from a PC](caprover.md)

| Network | Core slug | Receiving address | P2P TCP | RPC | Explorer default |
| --- | --- | --- | ---: | ---: | ---: |
| Mainnet | `main` | `qbc1z…` | 9333 | 9332 | 8788 |
| Chernobyl | `chernobyl` | `chernobyl1z…` | 49333 | 49332 | 8789 |

| Network | Expected block 0 hash |
| --- | --- |
| `main` | `00000000640d0c82c305402d11e5018add66a264e038d72f295e08e4049a2f7d` |
| `chernobyl` | `000000003df68208bf350ff2c6ac634afc908138b28a1b730f8193a2e4f5bc50` |

Core accepts `-chain=main` or `-chain=chernobyl`. The CLI accepts `--network main` or `--network chernobyl`. The Explorer publishes the same slug in `meta.network` and `data.chain` on its network endpoint. Compare `getblockhash 0` with the configured hash before accepting deposits. [Chain parameters](../src/kernel/chainparams.cpp) · [RPC ports and disk paths](../src/chainparamsbase.cpp)

## Existing testnet data

Chernobyl uses the existing Qbitcoin testnet genesis, P2P magic and chainstate. Core continues to store its blocks, wallets and RPC cookie below `testnet4/` in its base directory. Core reads existing `[testnet4]` configuration as an alias for `[chernobyl]`. Use `chernobyl` for new configurations. On CapRover the base is `/var/lib/qbitcoin`. The native macOS base is `~/Library/Application Support/Qbitcoin` and the Linux base is `~/.qbitcoin`.

The former `tqbc41z…` receiving format is retired. To receive a new payment, request a `chernobyl1z…` address from the recipient or derive it from their original ML-DSA-87 public key. Bech32m includes the prefix in its checksum. A simple text replacement produces an invalid address. The underlying witness program is still `OP_2 PUSH32 SHA256(public_key)`. Coins already locked to that program can be spent by the same key. [Address derivation and public test vector](qbitcoin-integration.md)

Start the upgraded Explorer with `--network chernobyl` against upgraded Core. It builds `chernobyl.sqlite3` from the node so historical outputs are displayed with the current address encoding. This needs a node with the full block history. The previous `testnet4.sqlite3` can be retained as an archive. The release image accepts only the two public chains. The automated consensus tests use a separate test build and temporary data.

## Peers and funding

The organization node accepts peers over WebSocket through Cloudflare on port 443. Run the peer bridge on the local node's machine and add its loopback address to Core. A Chernobyl peer uses port 49338 on loopback, and a mainnet peer uses 19338. Verify the handshake in `getpeerinfo`. Explorer reports index synchronization separately on each chain. [Peer setup and transport](caprover.md#connect-a-peer-through-cloudflare)

Both networks use SHA-256d, start at difficulty 1 and initially award 50 QBIT per block. A coinbase at height H can first be spent in a block at H+100. Genesis provides no spendable coins. The networks have independent balances. [Mining RPC](../src/rpc/mining.cpp) · [Coinbase maturity](../src/consensus/consensus.h)

## Joining the reset Mainnet

The reset kept the original genesis. The organization node rejects the retired branch starting at block 1, hash `00000000004a2220ec5cca695a73d43ecf2e7dc07d87d63fb5c47c7baaadb288`. A fresh node can follow the [public mining instructions](../README.md#connect-a-node-and-mine).

On an existing Mainnet node, check `./qcli getblockhash 1`. If it returns the retired hash and you want to join the reset chain, run the following commands on that node. Invalidation removes the retired branch and its balances from the active chain and keeps the wallet files.

```sh
./qcli setnetworkactive false
./qcli invalidateblock 00000000004a2220ec5cca695a73d43ecf2e7dc07d87d63fb5c47c7baaadb288
```

Configure the Mainnet bridge as described in the public mining instructions. If you previously set `networkactive=0` under `[main]`, remove that line. Restart the node to apply the configuration and compare its tip with the explorer.
