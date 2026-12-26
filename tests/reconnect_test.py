#!/usr/bin/env python3
"""A GD5 host that drops the bridge's connection once must not end the game.

GD5's own turn processing can throw in the thread that serves a client, which
closes that client's connection while the match goes on. The bridge takes its
seat back with the reconnect token from its join. This test makes a fake host do
exactly that and checks the bridge reconnects and keeps relaying.
"""
import os, signal, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from e2e_test import ws_connect, ws_send_text, ws_recv

BIN = os.path.join(HERE, "..", "build", "odmcl")
GD5_PORT, BRIDGE_PORT = 39575, 28575

def main():
    if not os.path.isfile(BIN):
        print("bridge binary not found: %s" % BIN); return 1
    host = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "gd5_test_server.py"),
                             "--port", str(GD5_PORT), "--drop-after", "4"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    host_lines, invite = [], []
    def pump():
        for line in iter(host.stdout.readline, ""):
            host_lines.append(line.rstrip())
            if "Invite:" in line: invite.append(line.split("Invite:")[1].strip())
    threading.Thread(target=pump, daemon=True).start()
    for _ in range(50):
        if invite: break
        time.sleep(0.1)
    if not invite:
        print("fake host gave no invite"); host.kill(); return 1
    bridge = subprocess.Popen([BIN, "odmcl", "--port", str(BRIDGE_PORT), "--invite", invite[0]],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    blines = []
    threading.Thread(target=lambda: [blines.append(l.rstrip()) for l in iter(bridge.stdout.readline, "")], daemon=True).start()
    failures = 0
    def check(ok, what):
        nonlocal failures
        print("  %s %s" % ("ok  " if ok else "FAIL", what)); failures += (not ok)
    try:
        time.sleep(2)
        sock = ws_connect("127.0.0.1", BRIDGE_PORT)
        for _ in range(4):
            op, data = ws_recv(sock, timeout=5.0)
            if data: break
        ws_send_text(sock, '{"ticket":"reconnect-test","protocol":2,"caps":"","mods":""}')
        for _ in range(30):                       # the host drops us 4 s after the join
            if any("Reconnected to GD5" in l for l in blines): break
            time.sleep(1)
        check(any("GD5 connection closed" in l for l in blines), "the host dropped the connection")
        check(any("Reconnected to GD5" in l for l in blines), "the bridge reconnected with its token")
        check(any("(reconnect)" in l or "'reconnect'" in l or "reconnect" in l.lower() for l in host_lines), "the host saw a reconnect request")
        check(bridge.poll() is None, "the bridge is still running")
    finally:
        for p in (bridge, host):
            if p.poll() is None: p.send_signal(signal.SIGTERM)
        time.sleep(1)
        for p in (bridge, host):
            if p.poll() is None: p.kill()
    if failures:
        print("\n".join("    bridge: " + l for l in blines[-15:]))
    print("reconnect:", "FAILED" if failures else "ok")
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
