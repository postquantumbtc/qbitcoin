# Qbitcoin network identities

The public networks are mainnet and Aden. A machine selects the same slug and observes the same consensus rules wherever it runs. Configure reachability, storage and credentials for each deployment. [CapRover deployment and mining from a PC](caprover.md)

| Network | Core slug | Receiving address | P2P TCP | RPC | Explorer default |
| --- | --- | --- | ---: | ---: | ---: |
| Mainnet | `main` | `qbc1z…` | 9333 | 9332 | 8788 |
| Aden | `aden` | `aden1z…` | 49333 | 49332 | 8789 |

| Network | Expected block 0 hash |
| --- | --- |
| `main` | `000000001ef6dd17b33c25c1cf163313ecdce3cc82e9ec2f6df9f6505eebf5cd` |
| `aden` | `00000000eb71122364b7759ee99ee4063852d4fcbaf2227f4f13616a835bcb89` |

Core accepts `-chain=main` or `-chain=aden`. The CLI accepts `--network main` or `--network aden`. The Explorer publishes the same slug in `meta.network` and `data.chain` on its network endpoint. Compare `getblockhash 0` with the configured hash before accepting deposits. [Chain parameters](../src/kernel/chainparams.cpp) · [RPC ports and disk paths](../src/chainparamsbase.cpp)

## Starting from genesis

Each public chain has its own signed genesis, P2P identifier and initial miner. The genesis contains the three administrator public keys, two approvals and the initial miner public key. Every full node validates independently. Any peer can forward transactions and valid blocks. Starting at height 1 every block requires SHA-256d work and an ML-DSA-87 signature from a miner authorized at its parent.

Aden uses the `aden-v2/` data directory and the `[aden]` configuration section. Its address prefix is `aden1z`. The hosted wallet and Explorer use independent per-network data. [Wallet integration](qbitcoin-integration.md)

On both mainnet and Aden, block 1 pays exactly 1,050,000 QBIT to the project reserve. The first possible spend is in block 101. From height 2 the subsidy starts at 50 QBIT. It halves at multiples of 210,000 blocks subject to a 19,950,000 QBIT mining budget. At height 924,032 the subsidy becomes zero. Miners can still claim transaction fees. Aden uses its own project reserve address. The replacement chain retains the original administrators and miner. Nodes store the previous Aden history in `aden/`. Genesis creates no spendable output on either network.

## Peering and mining

The public gateway accepts P2P over port 443. The local bridge listens on port 19338 for Mainnet or 49338 for Aden. The mining key signs a solved header and is independent of the receiving address. [Peer setup](caprover.md#connect-a-peer-through-cloudflare) · [Mining and registry commands](../README.md)
