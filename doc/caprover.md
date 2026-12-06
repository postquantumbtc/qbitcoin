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

The Core release includes the bridge. Follow the two-terminal instructions from the extracted release folder. The standalone ZIP also works with an existing Core installation. [Connect a node and mine](../README.md#connect-a-node-and-mine) · [Standalone peer ZIP](https://postquantumbtc.org/downloads/peer)

The bridge shows the Cloudflare IP used for TLS. Run `./qcli getpeerinfo` on mainnet or `./qcli --network chernobyl getpeerinfo` on Chernobyl to see the local bridge endpoint. For reconnection after a node restart, add `addnode=127.0.0.1:19338` under `[main]` or `addnode=127.0.0.1:49338` under `[chernobyl]` in `qbitcoin.conf`.

On the first Mainnet server, `QBIT_BOOTSTRAP_MINING=1` allows Core to issue work before peers connect. It also permits the first template when the genesis timestamp is over a day old and both the best valid header and active tip are at height 0. Return the setting to `0` once the first block is active and a peer is connected. Each public miner gets templates from their own Core node. Its genesis configuration and peer checks are in the [public mining instructions](../README.md#connect-a-node-and-mine). Chernobyl already serves templates without peers.

## Deploy Core from a commit

Use the full SHA of the reviewed Core commit. The packager reads its Git tree, including the Dockerfile and node entrypoint. The resulting image carries the same SHA in its OCI revision label. Build it once on the CapRover manager and deploy that image to both chains.

```sh
commit=$(git rev-parse origin/main)
archive=$(python3 contrib/caprover/package.py --commit "$commit")
docker build --build-arg "QBIT_REVISION=$commit" -t "qbit-core:git-$commit" - < "$archive"
python3 contrib/caprover/services.py publish --commit "$commit" qbit-core-chernobyl < "$CAPROVER_ACCESS_JSON"
```

Wait for Chernobyl to pass its health check. Confirm its previous tip remains in the chain, its wallet volume is mounted, and its peer bridge accepts connections. Then deploy the same image to mainnet.

```sh
python3 contrib/caprover/services.py publish --commit "$commit" qbit-core-main < "$CAPROVER_ACCESS_JSON"
```

The helper compares the image revision to the requested SHA before submitting it. The downloaded Core CLI packages are distributed independently on [GitHub Releases](https://github.com/postquantumbtc/qbitcoin/releases).

On the CapRover storage host, find the running task and verify its RPC identity. Substitute the intended app name in the Docker service label.

```sh
cid=$(docker ps -q --filter label=com.docker.swarm.service.name=qbit-core-chernobyl)
docker exec "$cid" qbitcoin-node health
docker exec "$cid" qbitcoin-node cli getblockchaininfo
docker exec "$cid" qbitcoin-node cli getconnectioncount
```

For a restore or rollback, keep the same chain, volume and app settings. Back up the volume with Core cleanly stopped or use a consistent storage snapshot. Back up any loaded wallet through Core's `backupwallet` as well. Check genesis and the expected tip after replacement.

## Deploy the web services

Each service uses the commit from its own repository. The following example runs on the CapRover manager from a workspace containing the five sibling repositories. Set `service` to `web`, `swap`, `explorer` or `wallet`.

```sh
service=wallet
commit=$(git -C "$service" rev-parse origin/main)
context=$(mktemp -d)
git -C "$service" archive "$commit" | tar -xf - -C "$context"
if [ "$service" = wallet ]; then
  (cd "$context" && bun install --frozen-lockfile && bun run build)
fi
docker build --label "org.opencontainers.image.revision=$commit" -t "qbit-$service:git-$commit" "$context"
python3 qbitcoin/contrib/caprover/services.py publish --commit "$commit" "qbit-$service" < "$CAPROVER_ACCESS_JSON"
```

Verify `GET /healthz` on the wallet and web service and `GET /api/v1/network` on the explorer. On Wallet, select **Create wallet** and save the recovery words to reveal the address. The testnet view shows the Chernobyl address for the same words. Check that the external peer bridge still connects to both networks.

## Mine on the operator's PC

The PC requests a template, pays the coinbase to your address, searches for proof of work with its own CPU, and submits the block to Core. One or more PCs can use the same node. Each template gets a random extra nonce. The miner checks its submitted block hash against the active chain and requests fresh work if the block lands on a side chain. Run the commands below from an extracted Core release with Python 3.10 or newer.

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
