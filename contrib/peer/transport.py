"""Bridge a WebSocket to a byte stream, with backpressure in both directions."""
import asyncio
import ipaddress
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLOUDFLARE = tuple(ipaddress.ip_network(row) for version in ("v4", "v6")
                   for row in (ROOT / f"cloudflare-{version}.txt").read_text().split())
DOMAIN = "postquantumbtc.org"
NETWORKS = {"main": 9333, "chernobyl": 49333}
PROTOCOL = "qbit-p2p"


def cloudflare_address(value):
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return any(ip in network for network in CLOUDFLARE)


async def relay(reader, writer, send, receive):
    async def to_peer():
        while chunk := await reader.read(65536):
            await send(chunk)

    async def from_peer():
        while True:
            chunk = await receive()
            if not isinstance(chunk, bytes):
                return
            writer.write(chunk)
            await writer.drain()

    pumps = [asyncio.create_task(to_peer()), asyncio.create_task(from_peer())]
    try:
        await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for pump in pumps:
            pump.cancel()
        await asyncio.gather(*pumps, return_exceptions=True)
        writer.close()
