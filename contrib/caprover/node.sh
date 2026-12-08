#!/bin/sh
set -eu

case "${QBIT_NETWORK:-}" in
    main) genesis=0000072e42966adef84443a521477bfa0113e1c6329d1248aef34836b37d7d10 ;;
    aden) genesis=0001480589d1675d1b28aca2f2e5e624d2b322f1609b177476ae1fae0794c0d6 ;;
    *) echo "Set QBIT_NETWORK to main or aden." >&2; exit 64 ;;
esac

datadir=/var/lib/qbitcoin
case "${1:-}" in
    node)
        [ "$#" -eq 1 ] || { echo "Place additional node settings in $datadir/qbitcoin.conf." >&2; exit 64; }
        set -- qbitd "-chain=$QBIT_NETWORK" "-datadir=$datadir" -daemon=0 -server=1 -listen=1 -printtoconsole=1
        set -- "$@" -noconnect -discover=0 -dnsseed=0 -fixedseeds=0 -listenonion=0 -natpmp=0
        case "${QBIT_BOOTSTRAP_MINING:-0}" in
            0) ;;
            1) set -- "$@" -bootstrapmining ;;
            *) echo "QBIT_BOOTSTRAP_MINING must be 0 or 1." >&2; exit 64 ;;
        esac
        if [ -n "${QBIT_RPC_SUBNET:-}" ]; then
            : "${QBIT_EXPLORER_RPCAUTH:?Set the explorer rpcauth hash}"
            : "${QBIT_WALLET_RPCAUTH:?Set the wallet rpcauth hash}"
            set -- "$@" -rpcbind=0.0.0.0 "-rpcallowip=$QBIT_RPC_SUBNET" \
                "-rpcauth=$QBIT_EXPLORER_RPCAUTH" "-rpcauth=$QBIT_WALLET_RPCAUTH" \
                -rpcwhitelistdefault=0 \
                -rpcwhitelist=explorer:getblockchaininfo,getblockhash,getblock,getmempoolinfo,getrawmempool,getmempoolentry,getrawtransaction,validateaddress \
                -rpcwhitelist=wallet:getblockhash,listwalletdir,createwallet,loadwallet,getwalletinfo,getdescriptorinfo,deriveaddresses,importdescriptors,getaddressinfo,getbalances
        fi
        exec "$@"
        ;;
    cli)
        shift
        exec qbit-cli "-chain=$QBIT_NETWORK" "-datadir=$datadir" "$@"
        ;;
    health)
        hash=$(qbit-cli "-chain=$QBIT_NETWORK" "-datadir=$datadir" -rpcconnect=127.0.0.1 -rpcclienttimeout=5 getblockhash 0)
        [ "$hash" = "$genesis" ]
        ;;
    *) echo "Usage: qbitcoin-node node | cli [RPC options] COMMAND | health" >&2; exit 64 ;;
esac
