# Qbitcoin network identities

The public networks are mainnet and Aden. A machine selects the same slug and observes the same consensus rules wherever it runs. Configure reachability, storage and credentials for each deployment. [CapRover deployment and mining from a PC](caprover.md)

| Network | Core slug | Receiving address | P2P TCP | RPC | Explorer default |
| --- | --- | --- | ---: | ---: | ---: |
| Mainnet | `main` | `qbc1z…` | 9333 | 9332 | 8788 |
| Aden | `aden` | `aden1z…` | 49333 | 49332 | 8789 |

| Network | Expected block 0 hash |
| --- | --- |
| `main` | `00004ab8e6840c366d7133e7ae63108fdc0e4509bb291567c6a660d8597e987b` |
| `aden` | `0000f5cc13cce0e1e4151a3b6b3d147d82719c0ddce6b8eed45fa375726e70dd` |

Core accepts `-chain=main` or `-chain=aden`. The CLI accepts `--network main` or `--network aden`. The Explorer publishes the same slug in `meta.network` and `data.chain` on its network endpoint. Compare `getblockhash 0` with the configured hash before accepting deposits. [Chain parameters](../src/kernel/chainparams.cpp) · [RPC ports and disk paths](../src/chainparamsbase.cpp)

## Starting from genesis

Mainnet and Aden each have a fixed genesis that commits to the network name and its project reserve. The genesis hash and P2P message identifier distinguish the networks. Starting at height 1, every block must carry the deterministic matrix product commitment and its RISC Zero STARK. Anyone can submit work. A full node verifies it on a CPU.

Core stores the new chain and wallets in `main-ponw-v1/` or `aden-ponw-v1/` under the base data directory. The configuration sections are `[main]` and `[aden]`. The hosted wallet and Explorer select the network independently. [Wallet integration](qbitcoin-integration.md)

On both mainnet and Aden, block 1 pays exactly 1,050,000 QBIT to the project reserve. The first possible spend is in block 101. From height 2 the subsidy starts at 50 QBIT. It halves at multiples of 210,000 blocks subject to a 19,950,000 QBIT mining budget. At height 924,032 the subsidy becomes zero. Miners can still claim transaction fees. Aden uses its own project reserve address. Genesis creates no spendable output on either network.

## Peering and mining

The public gateway accepts P2P over port 443. The local bridge listens on port 19338 for Mainnet or 49338 for Aden. The public networks target 600 seconds per block and retarget every 2,016 blocks with the Bitcoin factor-of-four bounds. The launch compact target is `1f01df65`. [Peer setup](caprover.md#connect-a-peer-through-cloudflare) · [Mining commands](../README.md)
