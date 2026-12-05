#!/usr/bin/env python3
"""Connect a local Qbitcoin node to the public Cloudflare WebSocket endpoint."""
import argparse
import asyncio
import socket
import ssl
import sys

try:
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException
except ImportError:
    raise SystemExit("Install the peer bridge dependency with python -m pip install websockets==15.0.1")
from transport import DOMAIN, NETWORKS, PROTOCOL, cloudflare_address, relay


async def edge_socket():
    loop = asyncio.get_running_loop()
    records = await loop.getaddrinfo(DOMAIN, 443, type=socket.SOCK_STREAM)
    if not records or not all(cloudflare_address(row[4][0]) for row in records):
        raise OSError("The domain does not resolve exclusively to Cloudflare. Waiting for proxied DNS.")
    for family, kind, proto, _, addr in records:
        sock = socket.socket(family, kind, proto)
        sock.setblocking(False)
        try:
            await asyncio.wait_for(loop.sock_connect(sock, addr), 5)
            return sock
        except OSError:
            sock.close()
    raise OSError("Cloudflare is unreachable.")


async def run(net, port):
    async def accept(reader, writer):
        sock = None
        try:
            sock = await edge_socket()
            async with connect(f"wss://{DOMAIN}/p2p/{net}", sock=sock, ssl=ssl.create_default_context(),
                               server_hostname=DOMAIN, proxy=None, compression=None, subprotocols=[PROTOCOL],
                               max_queue=4, max_size=262144) as ws:
                if ws.subprotocol != PROTOCOL:
                    raise OSError("The gateway did not negotiate Qbitcoin P2P.")
                print(f"Connected to Cloudflare {ws.remote_address[0]} ({net})", flush=True)
                await relay(reader, writer, ws.send, ws.recv)
        except (OSError, WebSocketException) as error:
            print(str(error), file=sys.stderr, flush=True)
        finally:
            writer.close()
            if sock is not None:
                sock.close()
    async with await asyncio.start_server(accept, "127.0.0.1", port) as listener:
        print(f"Local peer for {net}: 127.0.0.1:{port}", flush=True)
        await listener.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", choices=NETWORKS, default="main")
    parser.add_argument("--port", type=int, help="Local loopback listener port")
    args = parser.parse_args()
    port = args.port if args.port is not None else {"main": 19338, "chernobyl": 49338}[args.network]
    if not 1 <= port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        asyncio.run(run(args.network, port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
