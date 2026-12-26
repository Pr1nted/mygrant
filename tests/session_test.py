#!/usr/bin/env python3
"""The embeddable API: what a game's menu does, through the Python binding.

For each mode: start a session, watch the status a menu would show, check the
join information it gives, check it reaches "playing" when the other side
arrives, then stop it and start another (a menu is used more than once).
"""
import os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "bindings", "python"))
import mygrant
from e2e_test import ws_connect, ws_recv, ws_send_text
from gdmcl_test import OdTestServer
import subprocess

GD5_PORT, OD_PORT = 39675, 28675
failures = 0
def check(ok, what):
    global failures
    print("  %s %s" % ("ok  " if ok else "FAIL", what)); failures += (not ok)

def wait_state(s, want, secs=15):
    end = time.time() + secs
    while time.time() < end:
        st = s.status()
        if st["state"] in want: return st
        time.sleep(0.1)
    return s.status()

def start_gd5_host():
    p = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "gd5_test_server.py"), "--port", str(GD5_PORT)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    inv = []
    def pump():
        for line in iter(p.stdout.readline, ""):
            if "Invite:" in line: inv.append(line.split("Invite:")[1].strip())
    threading.Thread(target=pump, daemon=True).start()
    for _ in range(60):
        if inv: break
        time.sleep(0.1)
    return p, inv[0] if inv else None

def main():
    if not mygrant.available():
        print("libmygrant not built (cmake --build build); skipped"); return 77
    check(mygrant.version() == "0.2.2", "version %s" % mygrant.version())

    # bad calls fail with a reason instead of crashing
    for cfg, what in (({"mode": "nonsense"}, "unknown mode"), ({"mode": "join_gd5"}, "join_gd5 without an invite"),
                      ({"mode": "host_for_gd5"}, "host_for_gd5 without a server")):
        try:
            mygrant.start(**cfg); check(False, "start refuses " + what)
        except mygrant.MygrantError as e:
            check(True, "start refuses %s (%s)" % (what, e))

    print("[1] join_gd5: an OD player joining a GD5 host")
    host, invite = start_gd5_host()
    try:
        for round_ in (1, 2):
            s = mygrant.start(mode="join_gd5", gd5_invite=invite, listen_port=0 if round_ == 1 else 0, player_name="Menu Test")
            st = wait_state(s, ("waiting_for_game", "failed"))
            check(st["state"] == "waiting_for_game", "round %d: reaches waiting_for_game (%s)" % (round_, st["message"]))
            url = st.get("local_url", "")
            check(url.startswith("ws://127.0.0.1:") and st.get("port", 0) > 0, "round %d: gives the local address %s" % (round_, url))
            if url:
                sock = ws_connect("127.0.0.1", st["port"])
                op, data = ws_recv(sock, timeout=5.0)
                ws_send_text(sock, '{"ticket":"session-test","protocol":2,"caps":"","mods":""}')
                st = wait_state(s, ("playing", "failed"))
                check(st["state"] == "playing", "round %d: playing once the OD client connects" % round_)
            if round_ == 1:
                try:
                    mygrant.start(mode="join_gd5", gd5_invite=invite); check(False, "a second session is refused")
                except mygrant.MygrantError:
                    check(True, "a second session is refused while one runs")
            t0 = time.time(); s.stop(); dt = time.time() - t0
            check(s.status()["state"] in ("stopped", "failed") and dt < 8, "round %d: stop returns in %.1fs, state %s" % (round_, dt, s.status()["state"]))
            s.close()
    finally:
        host.kill()

    print("[2] host_for_gd5: a GD5 player joining an OD host")
    od = OdTestServer(port=OD_PORT); od.start()
    got = {}
    threading.Thread(target=lambda: got.setdefault("ok", od.accept_client()), daemon=True).start()
    s = mygrant.start(mode="host_for_gd5", od_server="ws://127.0.0.1:%d" % OD_PORT, country="USA")
    st = wait_state(s, ("waiting_for_game", "failed"), 30)
    check(st["state"] == "waiting_for_game", "reaches waiting_for_game (%s)" % st["message"])
    check(st.get("gd5_invite", "").startswith("gd5rt:") and st.get("port", 0) > 0, "gives the invite a GD5 player pastes")
    t0 = time.time(); s.stop(); dt = time.time() - t0
    check(s.status()["state"] in ("stopped", "failed") and dt < 8, "stop returns in %.1fs while waiting for the GD5 player" % dt)
    s.close()

    print("[3] a host that is not there")
    s = mygrant.start(mode="host_for_gd5", od_server="ws://127.0.0.1:1")
    st = wait_state(s, ("failed",), 60)
    check(st["state"] == "failed" and "Open Doctrines" in st["message"], "fails with a sentence a player can read: %s" % st["message"])
    s.close()
    return 1 if failures else 0

if __name__ == "__main__":
    code = main()
    print("session:", "FAILED" if code == 1 else ("skipped" if code == 77 else "ok"))
    sys.exit(code)
