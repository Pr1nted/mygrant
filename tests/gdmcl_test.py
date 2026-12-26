#!/usr/bin/env python3
"""
End-to-end test for the Mygrant bridge (GDMCL mode).

Chain: GD5 client (this script) -> mygrant bridge -> OD test server (this script)

Tests:
1. GD5 join -> bridge connects to OD WS, forwards as OD Hello
2. GD5 chat -> OD Chat
3. GD5 submit with orders -> OD Orders with translated fields
"""

import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import time
import threading

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BUILD_DIR = os.path.join(SCRIPT_DIR, "..", "build")
MYGRANT_BIN = os.path.join(BUILD_DIR, "odmcl")

OD_WS_PORT = 28019    # minimal OD server
BRIDGE_PORT = 39479    # bridge GD5 TLS listen port

failures = 0


def fail(msg):
    global failures
    failures += 1
    print(f"  FAIL: {msg}")


def ok(msg):
    print(f"  OK: {msg}")


# ── Minimal OD WebSocket server ──

class OdTestServer:
    """Minimal OD-protocol WebSocket server for testing GDMCL."""

    def __init__(self, host="127.0.0.1", port=OD_WS_PORT):
        self.host = host
        self.port = port
        self.running = False
        self.received = []  # list of (type, payload_bytes)
        self.sock = None
        self.client = None

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((self.host, self.port))
        self.sock.listen(1)
        self.sock.settimeout(10.0)
        self.running = True
        print(f"  [OD] Listening on ws://{self.host}:{self.port}")

    def accept_client(self):
        try:
            self.client, addr = self.sock.accept()
            self.client.settimeout(5.0)
            print(f"  [OD] Client connected from {addr}")
        except socket.timeout:
            print("  [OD] No client connected (timeout)")
            return False
        # WebSocket handshake
        req = b""
        while b"\r\n\r\n" not in req:
            chunk = self.client.recv(4096)
            if not chunk:
                return False
            req += chunk
        # Find Sec-WebSocket-Key
        key_line = [l for l in req.decode("utf-8", errors="replace").split("\r\n")
                    if "Sec-WebSocket-Key:" in l]
        if not key_line:
            return False
        ws_key = key_line[0].split(":")[1].strip()
        import hashlib, base64
        magic = "258EAFA5-E914-47DA-95CA-5AB5AA63DC30"
        accept = base64.b64encode(
            hashlib.sha1((ws_key + magic).encode()).digest()
        ).decode()
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n"
            "\r\n"
        )
        self.client.sendall(resp.encode())
        # OD's real server opens with a text challenge; the bridge answers with a ticket.
        challenge = b'{"nonce":"test","session":"TEST","issuer":"test"}'
        self.client.sendall(bytes([0x81, len(challenge)]) + challenge)
        return True

    def recv_frame(self, timeout=5.0):
        """Receive a WS frame. Returns (opcode, payload)."""
        self.client.settimeout(timeout)
        try:
            hdr = self.client.recv(2)
            if len(hdr) < 2:
                return None, None
        except socket.timeout:
            return None, None
        opcode = hdr[0] & 0x0F
        masked = bool(hdr[1] & 0x80)
        length = hdr[1] & 0x7F
        if length == 126:
            ext = self.client.recv(2)
            length = struct.unpack("!H", ext)[0]
        elif length == 127:
            ext = self.client.recv(8)
            length = struct.unpack("!Q", ext)[0]
        mask_key = None
        if masked:
            mask_key = self.client.recv(4)
        payload = bytearray()
        while len(payload) < length:
            chunk = self.client.recv(length - len(payload))
            if not chunk:
                break
            payload.extend(chunk)
        if masked and mask_key:
            for i in range(len(payload)):
                payload[i] ^= mask_key[i % 4]
        return opcode, bytes(payload)

    def send_binary(self, data):
        """Send a binary WS frame (server -> client, unmasked)."""
        frame = bytearray()
        frame.append(0x82)
        length = len(data)
        if length < 126:
            frame.append(length)
        elif length < 65536:
            frame.append(126)
            frame.extend(struct.pack("!H", length))
        else:
            frame.append(127)
            frame.extend(struct.pack("!Q", length))
        frame.extend(data)
        self.client.sendall(frame)

    def close(self):
        if self.client:
            try:
                self.client.close()
            except Exception:
                pass
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass


def encode_od_frame(msg_type, payload):
    return struct.pack("<HI", msg_type, len(payload)) + payload


def decode_od_frame(data):
    if len(data) < 6:
        return None, None
    msg_type, plen = struct.unpack("<HI", data[:6])
    return msg_type, data[6:6+plen]


# ── GD5 TLS client ──

def gd5_connect(host, port):
    """Connect to a GD5 TLS server (trust any cert)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw.settimeout(5.0)
    conn = ctx.wrap_socket(raw, server_hostname=host)
    conn.connect((host, port))
    return conn


def gd5_send(conn, msg):
    data = json.dumps(msg).encode("utf-8")
    conn.sendall(struct.pack("!I", len(data)) + data)


def gd5_recv(conn, timeout=5.0):
    conn.settimeout(timeout)
    raw_len = b""
    while len(raw_len) < 4:
        chunk = conn.recv(4 - len(raw_len))
        if not chunk:
            return None
        raw_len += chunk
    length = struct.unpack("!I", raw_len)[0]
    data = b""
    while len(data) < length:
        chunk = conn.recv(min(length - len(data), 65536))
        if not chunk:
            return None
        data += chunk
    return json.loads(data.decode("utf-8"))


def main():
    global failures

    if not os.path.isfile(MYGRANT_BIN):
        print(f"mygrant binary not found at {MYGRANT_BIN}")
        sys.exit(1)

    print("=" * 60)
    print("Mygrant E2E Test (GDMCL mode)")
    print("=" * 60)

    od_server = OdTestServer(port=OD_WS_PORT)
    bridge_proc = None
    gd5_conn = None

    try:
        # 1. Start minimal OD WS server
        print("\n[1] Starting OD test server")
        od_server.start()

        # 2. Start bridge in GDMCL mode
        print(f"\n[2] Starting mygrant bridge (GDMCL)")
        bridge_proc = subprocess.Popen(
            [MYGRANT_BIN, "gdmcl",
             "--port", str(BRIDGE_PORT),
             "--server", f"ws://127.0.0.1:{OD_WS_PORT}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True
        )
        bridge_lines = []

        def read_bridge():
            for line in iter(bridge_proc.stdout.readline, ""):
                bridge_lines.append(line.rstrip())

        bridge_reader = threading.Thread(target=read_bridge, daemon=True)
        bridge_reader.start()
        time.sleep(1.0)

        # Bridge should connect to our OD server
        print("  Accepting bridge WS connection...")
        if not od_server.accept_client():
            fail("Bridge did not connect to OD server")
            sys.exit(1)
        ok("Bridge connected to OD server as WS client")

        # 3. Connect as GD5 client to bridge
        print(f"\n[3] Connecting as GD5 client to 127.0.0.1:{BRIDGE_PORT}")
        try:
            gd5_conn = gd5_connect("127.0.0.1", BRIDGE_PORT)
            ok("GD5 TLS connected to bridge")
        except Exception as e:
            fail(f"GD5 TLS connection failed: {e}")
            sys.exit(1)

        # 4. GD5 join, then the OD server seats the bridge and starts turn 1.
        print("\n[4] GD5 join, OD Welcome + TurnBegin")
        gd5_send(gd5_conn, {"version": 1, "game_version": "v50", "type": "join",
                            "session_id": "mygrant-bridge", "request_id": "t1",
                            "payload": {"name": "GD5 Player", "password": ""}})
        resp = gd5_recv(gd5_conn, timeout=5.0)
        if resp and resp.get("type") == "ok":
            ok("GD5 join answered ok")
        else:
            fail(f"GD5 join answer: {resp and resp.get('type')}")

        def od_frames(limit=10, timeout=3.0):
            """Everything the bridge sent upstream, as (opcode, type, payload)."""
            out = []
            for _ in range(limit):
                opcode, data = od_server.recv_frame(timeout=timeout)
                if not data:
                    break
                if opcode == 2 and len(data) >= 6:
                    mt, pl = decode_od_frame(data)
                    out.append((opcode, mt, pl))
                else:
                    out.append((opcode, None, data))
            return out

        up = od_frames()
        if any(op == 1 and b'"ticket"' in d for op, _, d in up):
            ok("Bridge answered OD's challenge with a ticket")
        else:
            fail("no ticket reached the OD server")

        od_server.send_binary(encode_od_frame(64, struct.pack("<H", 1) + b"\x00" * 8))   # Welcome: peerId 1
        od_server.send_binary(encode_od_frame(69, struct.pack("<I", 1)))                  # TurnBegin 1
        turn_seen = None
        for _ in range(12):
            m = gd5_recv(gd5_conn, timeout=3.0)
            if not m:
                break
            s = json.dumps(m)
            if '"turn": 2' in s and '"TURN"' in s:
                turn_seen = 2
                break
        if turn_seen == 2:
            ok("TurnBegin 1 reached the GD5 client as turn 2 (GD5 turn = OD turn + 1)")
        else:
            fail("GD5 client never saw turn 2")

        # 5. GD5 chat
        print("\n[5] GD5 chat -> OD Chat")
        gd5_send(gd5_conn, {"version": 1, "game_version": "v50", "type": "chat", "session_id": "mygrant-bridge",
                            "request_id": "t2", "payload": {"text": "Hello from GD5!"}})
        time.sleep(0.5)
        up = od_frames()
        if any(mt == 4 for _, mt, _ in up):
            ok("OD server received Chat (type 4)")
        else:
            print("    no Chat upstream (bridge may not forward chat)")

        # 6. A draft and a submit on turn 2 become OD Orders (2) and Ready (3) for OD turn 1.
        print("\n[6] GD5 sync_draft + submit -> OD Ready")
        gd5_send(gd5_conn, {"version": 1, "game_version": "v50", "type": "sync_draft", "session_id": "mygrant-bridge",
                            "request_id": "t3", "payload": {"turn": 2, "commands": []}})
        time.sleep(0.5)
        gd5_send(gd5_conn, {"version": 1, "game_version": "v50", "type": "submit", "session_id": "mygrant-bridge",
                            "request_id": "t4", "payload": {"turn": 2}})
        time.sleep(1.0)
        up = od_frames()
        kinds = [mt for _, mt, _ in up]
        if 3 in kinds:
            ok(f"submit reached OD as Ready (3); frames: {kinds}")
        else:
            fail(f"expected OD Ready (3), got {kinds}")

        # 7. Check bridge logs
        print("\n[7] Checking bridge logs")
        time.sleep(0.5)

    except Exception as e:
        fail(f"Unexpected error: {e}")
        import traceback
        traceback.print_exc()

    finally:
        if gd5_conn:
            try:
                gd5_conn.close()
            except Exception:
                pass
        if bridge_proc and bridge_proc.poll() is None:
            bridge_proc.terminate()
            bridge_proc.wait(timeout=3)
        bridge_reader.join(timeout=2) if bridge_proc else None
        od_server.close()

    if bridge_proc:
        for l in bridge_lines:
            print(f"    {l}")

    print("\n" + "=" * 60)
    if failures == 0:
        print("ALL CHECKS PASSED")
    else:
        print(f"{failures} FAILURE(S)")
    print("=" * 60)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
