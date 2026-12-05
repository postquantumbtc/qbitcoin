#!/bin/sh
set -eu

case "${QBIT_NETWORK:-}" in
    main) genesis=00000000640d0c82c305402d11e5018add66a264e038d72f295e08e4049a2f7d ;;
    chernobyl) genesis=000000003df68208bf350ff2c6ac634afc908138b28a1b730f8193a2e4f5bc50 ;;
    *) echo "Set QBIT_NETWORK to main or chernobyl." >&2; exit 64 ;;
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
