"""Read-only OD client: connects to an OD host, saves the Snapshot body to /tmp/snap_body.bin.
The state JSON starts at byte 23 (see docs/protocols.md)."""
import asyncio, json, struct, websockets
async def main():
    async with websockets.connect("ws://127.0.0.1:27015", max_size=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"ticket": "snap-probe", "protocol": 2, "caps": "snapz,fog", "mods": ""}))
        end = asyncio.get_event_loop().time() + 40
        while asyncio.get_event_loop().time() < end:
            try: msg = await asyncio.wait_for(ws.recv(), 10)
            except asyncio.TimeoutError: break
            if isinstance(msg, str): print("text", msg[:80]); continue
            t, n = struct.unpack("<HI", msg[:6]); body = msg[6:]
            print("frame", t, len(body), flush=True)
            if t == 66: open("/tmp/snap_body.bin", "wb").write(body)
asyncio.run(main())
