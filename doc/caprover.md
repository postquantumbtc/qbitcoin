# Run Qbitcoin Core on CapRover and mine from a PC

One container runs one foreground `qbitd`. For mainnet only, create the first app below. To serve both chains on the same CapRover server, create the second app with the same image. Network names, genesis hashes, address formats and consensus rules are identical on developer and production machines. Peer addresses, storage mounts, credentials and published ports belong to the deployment. [Network identities](qbitcoin-networks.md)

## CapRover app settings

| Setting | Mainnet | Chernobyl |
| --- | --- | --- |
| Suggested app name | `qbit-core-main` | `qbit-core-chernobyl` |
| Required environment variable | `QBIT_NETWORK=main` | `QBIT_NETWORK=chernobyl` |
| Has Persistent Data, one instance | volume `qbit-core-main-data` | volume `qbit-core-chernobyl-data` |
| Persistent directory in container | `/var/lib/qbitcoin` | `/var/lib/qbitcoin` |
| Published host ports | none | none |
| Private Core RPC | `9332` | `49332` |

The CapRover project is `qbit`. Both Core apps are private. The landing page and P2P gateway share `qbit-web`. The other web apps are `qbit-explorer`, `qbit-wallet` and `qbit-swap`. Each web app listens on port 8080 inside the overlay. Core's P2P and RPC ports have no host mappings. Core accepts incoming connections from the private peer bridge and disables automatic outbound connections, seed discovery, port mapping and local-address advertisement. [CapRover app configuration](https://caprover.com/docs/reference/app-configuration)

The single-writer Core volumes are pinned to the storage node and owned by UID/GID 10001. Explorer has its own persistent volume. Core authenticates local operators with its cookie and assigns separate RPC method lists and passwords to Wallet and Explorer on the private overlay. The deployment helper generates credentials once in `/opt/qbit/shared/rpc.json` on the manager. Protect that directory and back it up along with chain and wallet data. [Persistent storage](https://caprover.com/docs/data-persistence)

## Connect a peer through Cloudflare

The public transport is `wss://postquantumbtc.org/p2p/main` or `wss://postquantumbtc.org/p2p/chernobyl` on port 443. The gateway forwards the binary P2P stream to its fixed Core service. CapRover’s web proxy overwrites `X-Qbit-Edge` with the actual upstream connection address. The gateway requires a Cloudflare source address, an HTTPS origin connection reported by the reverse proxy, the organization hostname and the Qbitcoin WebSocket subprotocol. The peer helper checks every DNS answer against the Cloudflare ranges, connects to one of those addresses and validates TLS for the domain. Both sides use the published IPv4 and IPv6 lists in the web repository and Core’s `contrib/peer/`. Refresh those files from Cloudflare when its ranges change. CapRover terminates origin HTTPS on its reverse proxy. Cloudflare proxies all four public hostnames and validates their origin certificates in Full (strict) mode. [Cloudflare IP ranges](https://www.cloudflare.com/ips/) · [Supported proxied ports](https://developers.cloudflare.com/fundamentals/reference/network-ports/) · [Full (strict)](https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/)

Download and extract the [Peer CLI](https://postquantumbtc.org/downloads/qbit-peer.zip) to connect from a PC without a Core source checkout. Its README includes the two network commands. From a Core checkout, install the bridge dependency in a virtual environment and keep the bridge running.

```sh
python3 -m venv .venv-peer
.venv-peer/bin/python -m pip install -r contrib/peer/requirements.txt
.venv-peer/bin/python qpeer --network main
```

Start a local mainnet node and give it the bridge address. Set the data directory flags used by that node when invoking the RPC client.

```sh
build/bin/qbit-cli -chain=main addnode "127.0.0.1:19338" add
build/bin/qbit-cli -chain=main getpeerinfo
```

Use `--network chernobyl`, `-chain=chernobyl` and loopback port `49338` for Chernobyl. The bridge reports the Cloudflare IP used by the TLS connection. Core sees the local bridge endpoint in `getpeerinfo`. For automatic reconnection after a local node restart, place the loopback peer under the correct network section as `addnode=127.0.0.1:19338` or `addnode=127.0.0.1:49338`.

For the **first standalone mainnet node**, set `QBIT_BOOTSTRAP_MINING=1` if RPC miners will connect before any P2P peers. This allows Core to issue work without peers. The initial-sync exception applies only while genesis is the highest known header and block. Return the setting to `0` once a P2P peer is available. Chernobyl already serves templates without peers. Block validation and proof of work apply in both cases.

## Deploy the source

From the Core checkout, the packaging command writes a plain source tar suitable for the CapRover CLI. It includes the tracked build inputs as they are in the working tree, the Dockerfile, entrypoint and Captain Definition. Local chainstate, wallet files in the node data directory, RPC cookies and the Git database stay on the operator's machine. [Captain Definition schema](https://caprover.com/docs/deployments/captain-definition)

```sh
python3 contrib/caprover/package.py
caprover deploy -n "$CAPROVER_NAME" -a qbit-core-main -t build/qbitcoin-caprover.tar
# For the second app, deploy exactly the same archive.
caprover deploy -n "$CAPROVER_NAME" -a qbit-core-chernobyl -t build/qbitcoin-caprover.tar
```

`CAPROVER_NAME` is the CLI profile for your server. The root `captain-definition` also supports deployment directly from a Git revision containing the build files. The multi-stage build produces native Linux binaries for the build host. The health check authenticates by cookie and verifies block zero against the selected chain.

On the CapRover storage host, find the running task and verify its RPC identity. Substitute the intended app name in the Docker service label.

```sh
cid=$(docker ps -q --filter label=com.docker.swarm.service.name=qbit-core-chernobyl)
docker exec "$cid" qbitcoin-node health
docker exec "$cid" qbitcoin-node cli getblockchaininfo
docker exec "$cid" qbitcoin-node cli getconnectioncount
```

For a restore or rollback, keep the same chain, volume and app settings. Back up the volume with Core cleanly stopped or use a consistent storage snapshot. Back up any loaded wallet through Core's `backupwallet` as well. Check genesis and the expected tip after replacement.

## Release all six services

Build the wallet bundle from its lockfile (`bun install --frozen-lockfile`, then `npm run build`). On the CapRover manager, build a tagged image for each product from its source context. The example assumes the five product repositories are siblings and that the shell is in the Core checkout. Choose a new release tag for each build.

```sh
docker build -t "qbit-core:${RELEASE:?set a release tag}" .
docker build -t "qbit-web:$RELEASE" ../web
docker build -t "qbit-swap:$RELEASE" ../swap
docker build -t "qbit-explorer:$RELEASE" ../explorer
docker build -t "qbit-wallet:$RELEASE" ../wallet
python3 contrib/caprover/services.py configure < "$CAPROVER_ACCESS_JSON"
python3 contrib/caprover/services.py publish --release "$RELEASE" < "$CAPROVER_ACCESS_JSON"
python3 contrib/caprover/services.py enable-https < "$CAPROVER_ACCESS_JSON"
```

The manager uses its loopback CapRover API with the token from the supplied JSON file. The helper checks project ownership, creates missing apps, attaches the four domains, configures the trusted peer ingress header, and publishes the local images. Each service has its own Captain Definition for source-based deployments. The HTTPS command enables a Let’s Encrypt certificate for each registered custom hostname and skips hostnames that already have HTTPS enabled. CapRover serves these certificates on port 443 and forwards requests to the web containers on their private HTTP ports. A Cloudflare 526 response indicates that the edge could not validate the origin certificate. Check the certificate served for that specific hostname. [Cloudflare error 526](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-526/)

The Explorer serves `/api/v1` for mainnet and `/chernobyl/api/v1` for Chernobyl. The wallet frontend sends a public commitment when the user selects **Create watch-only wallet**. Confirm the address and balance on Chernobyl with a disposable client key before accepting funds. After switching DNS to proxied mode, test `qpeer` with a separate node, verify `getpeerinfo` and check that the raw host ports are closed.

## Mine on the operator's PC

The PC requests a block template, pays the coinbase to your public address, searches SHA-256d nonces with its own CPU, and submits solved blocks. Core in the container validates and relays them. One or more PCs can use the same node. Each work item has a random extra nonce. The worker refreshes work when the tip changes. Use Python 3.10 or newer and the Core checkout on each miner.

```sh
cmake -S . -B build -DENABLE_IPC=OFF -DBUILD_UTIL=ON -DBUILD_TESTS=OFF
cmake --build build --parallel --target qbit-util
```

For operator-owned PCs, use an SSH alias that can execute Docker commands on the host running the CapRover task. SSH transports the RPC requests. The cookie stays inside the container. Use the recipient's own Chernobyl address from Wallet Generator or Core. The public fixture addresses in the integration guide are only for testing.

```sh
# Set CAPROVER_SSH to your SSH host alias and QBIT_REWARD to your own chernobyl1z… address.
cid=$(ssh -T "${CAPROVER_SSH:?set an SSH host alias}" docker ps -q \
  --filter label=com.docker.swarm.service.name=qbit-core-chernobyl) &&
  ./qbit --network chernobyl mine "${QBIT_REWARD:?set your reward address}" --blocks 1 \
    --rpc-command "ssh -T $CAPROVER_SSH docker exec -i ${cid:?no running task} qbitcoin-node cli"
```

For mainnet, substitute service `qbit-core-main`, `--network main` and a `qbc1z…` reward address. Look up the task ID again after a redeploy. On success the command prints the block hash. Ctrl+C stops the worker. The Core RPC `generatetoaddress` performs its hashing on the machine running the RPC server.

Independent miners can run their own Qbitcoin node, connect it through the Cloudflare peer bridge, and use `./qbit --network chernobyl mine "$QBIT_REWARD"` against their own local RPC. An account with Docker host access is suitable for trusted operators.
