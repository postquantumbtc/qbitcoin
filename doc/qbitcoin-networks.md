# Qbitcoin network identities

The public networks are mainnet and Aden. A machine selects the same slug and observes the same consensus rules wherever it runs. Configure reachability, storage and credentials for each deployment. [CapRover deployment and mining from a PC](caprover.md)

| Network | Core slug | Receiving address | P2P TCP | RPC | Explorer default |
| --- | --- | --- | ---: | ---: | ---: |
| Mainnet | `main` | `qbc1z…` | 9333 | 9332 | 8788 |
| Aden | `aden` | `aden1z…` | 49333 | 49332 | 8789 |

| Network | Expected block 0 hash |
| --- | --- |
| `main` | `000169bc2b6d32eb55db89c448eca396fa8627e225c129345210d9339b3287cf` |
| `aden` | `00016e5b9de133f5124d599d9e394cdd2999858249219d88664481649f459870` |

Core accepts `-chain=main` or `-chain=aden`. The CLI accepts `--network main` or `--network aden`. The Explorer publishes the same slug in `meta.network` and `data.chain` on its network endpoint. Compare `getblockhash 0` with the configured hash before accepting deposits. [Chain parameters](../src/kernel/chainparams.cpp) · [RPC ports and disk paths](../src/chainparamsbase.cpp)

## Starting from genesis

Mainnet and Aden each start from a new genesis bound to their signed launch certificate. The certificate supplies the three administrator keys, their two original approvals and the reserve commitment. The network-specific genesis and P2P identifier isolate the new history. From height 1, a block carries a deterministic matrix product commitment, a RISC Zero STARK and an ML-DSA-87 producer signature. Mining starts open to any producer key. Nodes verify blocks on a CPU.

Core stores the new chain and wallets in `main-ponw/` or `aden-ponw/` under the base data directory. The configuration sections are `[main]` and `[aden]`. The hosted wallet and Explorer select the network independently. [Wallet integration](qbitcoin-integration.md)

On both mainnet and Aden, block 1 pays exactly 1,050,000 QBIT to the project reserve. The first possible spend is in block 101. From height 2 the subsidy starts at 50 QBIT. It halves at multiples of 210,000 blocks subject to a 19,950,000 QBIT mining budget. At height 924,032 the subsidy becomes zero. Miners can still claim transaction fees. Aden uses its own project reserve address. Genesis creates no spendable output on either network.

## Peering and mining

The public gateway accepts P2P over port 443. The local bridge listens on port 19338 for Mainnet or 49338 for Aden. The public networks target 600 seconds per block and retarget every 2,016 blocks with the Bitcoin factor-of-four bounds. The launch compact target is `1f01df65`. The mining key signs a solved header independently of the receiving address. [Peer setup](caprover.md#connect-a-peer-through-cloudflare) · [Mining and registry commands](../README.md)
