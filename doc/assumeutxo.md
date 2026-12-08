# AssumeUTXO in Qbitcoin Core

Mainnet and Aden nodes synchronize by validating blocks from their respective genesis blocks. Qbitcoin Core includes AssumeUTXO checkpoints only for the default regtest consensus rules.

An AssumeUTXO checkpoint pairs a particular base block with the hash of its unspent transaction output set and the cumulative transaction count. A node can activate a matching snapshot after it has validated the base header on the most-work headers chain. It can then process later blocks while independently replaying the earlier blocks from genesis. [Chainstate design](design/assumeutxo.md)

## Regtest checkpoints

These checkpoints belong to the same 299-block Qbitcoin regtest fixture. Its final two blocks include signed ML-DSA-87 spends. [Regtest block file](../src/test/util/data/regtest_blocks.raw)

| Height | Base block hash | Cumulative transactions |
| ---: | --- | ---: |
| 110 | `54d68a51f40630d741f3773467fbe56b0875ac150c245968f6c78402f8732439` | 111 |
| 200 | `62cf01e4f474ff93edddf47e6c6f4caefe1d6a5aa27111525c092c251e5ba464` | 201 |
| 299 | `76585552c162b6f51c37c4f119bd13dcc9e73ddb1d5a309bc804de5935b1871e` | 302 |

## Generating and loading a snapshot

From the source checkout, start a fresh regtest node with the block fixture. Create the source data directory first.

```sh
mkdir -p /tmp/qbitcoin-snapshot-source
qbitd -regtest -datadir=/tmp/qbitcoin-snapshot-source -loadblock="$PWD/src/test/util/data/regtest_blocks.raw" -daemonwait
qbit-cli -regtest -datadir=/tmp/qbitcoin-snapshot-source getblockcount
```

Once the node reaches height 299, export the snapshot. The RPC reports the base block hash, the UTXO set hash and the cumulative transaction count. The expected UTXO set hash at this height is `a7514aaf3472e53a5ff4e5ac4f32c4b035c9e40364bbb5908eb05b8d83c527c6`.

```sh
qbit-cli -regtest -datadir=/tmp/qbitcoin-snapshot-source -rpcclienttimeout=0 dumptxoutset /tmp/qbitcoin-299.dat latest
```

On a second regtest node, sync the fixture's headers while its active chain is still below the snapshot's accumulated work. Give the destination node an absolute path it can read. The four-node functional test exercises this sequence, pruning, restarts and background validation. [Snapshot integration test](../test/functional/feature_assumeutxo.py)

```sh
qbit-cli -regtest -datadir=/path/to/destination -rpcclienttimeout=0 loadtxoutset /tmp/qbitcoin-299.dat
qbit-cli -regtest -datadir=/path/to/destination getchainstates
```

After activation, the node verifies the historical blocks and compares its reconstructed UTXO set with the checkpoint. Once complete, `getchainstates` reports one validated chainstate. A pruned node can use the same process. Indexes build in height order as the historical blocks become available.

To export a past height, use `dumptxoutset` with the `rollback` option. The node temporarily disconnects from its peers while it reconstructs the requested state. The `latest` option can also export the current tip on Mainnet or Aden for inspection.
