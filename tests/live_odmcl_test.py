#!/usr/bin/env python3
"""Live: an OD client plays several turns against a real GD5 host through the bridge.

No window, no clicks. A scripted OD client speaks OD's wire protocol to the
bridge (odmcl mode); the bridge speaks GD5's to GD5's own realtime server,
running headless on a world converted from OD's standard map. After each turn
the host writes what it holds, and the test reads it back:

  turn 0   OD orders a research pick (ind_res) and a recruit in province 833
  later    GD5's queue holds the matching tech; the recruit stands in 833

Needs the two games' source trees, so it is not part of the default run:

    GD5_DIR=...gd5-release OD_DIR=...OpenDoctrines [GD5_PY=...python3] \
        python3 -I tests/live_odmcl_test.py

(Dragoman converts the map: DRAGOMAN_BIN, default ../dragoman/build/dragoman.)
Exit 0 pass, 1 fail, 77 skipped because a tree is missing.
"""
import json, os, signal, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from e2e_test import ws_connect, ws_send_text, ws_send_binary, ws_recv, encode_od_frame, decode_od_frame

GD5 = os.environ.get("GD5_DIR", os.path.join(os.path.dirname(ROOT), "bench-competitors", "gd5-release"))
OD = os.environ.get("OD_DIR", os.path.join(os.path.dirname(ROOT), "OpenDoctrines"))
DRAGOMAN = os.environ.get("DRAGOMAN_BIN", os.path.join(os.path.dirname(ROOT), "dragoman", "build", "dragoman"))
GD5_PY = os.environ.get("GD5_PY", os.path.join(os.path.dirname(GD5), "gd5-venv", "bin", "python3"))
BIN = os.path.join(ROOT, "build", "odmcl")
PROVINCE = 833          # a United States province with industry on OD's standard map
HOST_PORT, BRIDGE_PORT = 38581, 28581
TURNS = 4

missing = [p for p in (GD5, OD, DRAGOMAN, BIN) if not os.path.exists(p)]
if missing:
    print("skipped: not found:", ", ".join(missing)); sys.exit(77)
if not os.path.exists(GD5_PY): GD5_PY = sys.executable

procs, failures = [], 0
def check(ok, what):
    global failures
    print("  %s %s" % ("ok  " if ok else "FAIL", what)); failures += (not ok)

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode: print(r.stdout[-800:], r.stderr[-800:]); raise SystemExit("setup failed: %s" % cmd[:3])
    return r

def stop_all():
    for p in procs:
        if p.poll() is None:
            p.send_signal(signal.SIGTERM)
    time.sleep(1)
    for p in procs:
        if p.poll() is None:
            p.kill()

def main():
    work = tempfile.mkdtemp(prefix="mygrant-live-")
    tables, raw, match = [os.path.join(work, d) for d in ("tables", "raw", "match")]
    os.makedirs(tables)
    odmap = os.path.join(OD, "data", "STDmaps", "map.odmap")
    print("[1] converting OD's standard map for GD5 ->", work)
    run([DRAGOMAN, "convert", odmap, raw, "--to", "gd5"])
    run([sys.executable, "-I", os.path.join(ROOT, "tools", "make_nation_map.py"), odmap, tables, raw])
    run([sys.executable, "-I", os.path.join(ROOT, "tools", "make_gd5_match.py"), "--odmap", odmap,
         "--bundle", raw, "--gd5", GD5, "--out", match, "--tables", tables])

    print("[2] GD5 host (headless) on port %d" % HOST_PORT)
    dump, invite = os.path.join(work, "dump.jsonl"), os.path.join(work, "invite")
    host_log = open(os.path.join(work, "host.log"), "w")
    procs.append(subprocess.Popen([GD5_PY, "-u", os.path.join(ROOT, "tools", "gd5_host.py"), "--gd5", GD5,
        "--bundle", match, "--port", str(HOST_PORT), "--invite-file", invite, "--dump", dump,
        "--province", str(PROVINCE)], stdout=host_log, stderr=subprocess.STDOUT))
    for _ in range(180):
        if os.path.exists(invite): break
        time.sleep(1)
    else:
        print("host never came up; see", host_log.name); return 1

    print("[3] bridge (odmcl), seat: United States of America")
    env = dict(os.environ, MYGRANT_TABLE_DIR=tables, MYGRANT_COUNTRY="USA", MYGRANT_DUMP_OD="1")
    blog = open(os.path.join(work, "bridge.log"), "w")
    procs.append(subprocess.Popen([BIN, "odmcl", "--port", str(BRIDGE_PORT), "--invite", open(invite).read().strip()],
                                  env=env, stdout=blog, stderr=subprocess.STDOUT))
    time.sleep(3)

    print("[4] scripted OD client, %d turns" % TURNS)
    sock = ws_connect("127.0.0.1", BRIDGE_PORT)
    for _ in range(4):
        op, data = ws_recv(sock, timeout=10.0)
        if data: break
    check(op == 1 and data and b"nonce" in data, "OD handshake: challenge received")
    ws_send_text(sock, '{"ticket":"live-test","protocol":2,"caps":"","mods":""}')
    plan = {
        0: {"research": [{"node": "ind_res", "share": 50, "auto": False}],
            "pendingRecruitments": [{"provinceId": PROVINCE, "count": 1000, "turnsRemaining": 1, "troopType": 0}]},
    }
    played, deadline = set(), time.time() + 420
    while len(played) < TURNS and time.time() < deadline:
        op, data = ws_recv(sock, timeout=5.0)
        if os.environ.get("MYGRANT_TEST_DEBUG"):
            print("    frame op=%s len=%s type=%s" % (op, data and len(data), data and len(data) >= 6 and decode_od_frame(data)[0]), flush=True)
        if not (data and len(data) >= 6) or op != 2:
            continue
        mt, pl = decode_od_frame(data)
        if mt == 69 and len(pl) >= 4:
            turn = struct.unpack("<I", pl[:4])[0]
            if turn in played: continue
            played.add(turn)
            orders = json.dumps(plan.get(turn, {})).encode()
            ws_send_binary(sock, encode_od_frame(2, struct.pack("<II", turn, len(orders)) + orders))
            ws_send_binary(sock, encode_od_frame(3, struct.pack("<I", turn)))
            print("    turn %d: sent %s" % (turn, sorted(plan.get(turn, {}))))
    check(len(played) >= TURNS, "OD client played %d turns (%d)" % (TURNS, len(played)))
    time.sleep(5)

    print("[5] what the GD5 host holds")
    rows = [json.loads(l) for l in open(dump)] if os.path.exists(dump) else []
    check(len(rows) >= TURNS, "host reached turn %d (turns seen: %s)" % (TURNS, [r["turn"] for r in rows]))
    queued = any("resource_refining" in r["research"].get("United States of America", []) for r in rows)
    check(queued, "USA's research queue held resource_refining after the OD research pick")
    def usa(r): return [u for u in r["units"].get(str(PROVINCE), []) if u["owner"] == "United States of America"]
    if rows:
        first, last = len(usa(rows[0])), len(usa(rows[-1]))
        check(last > first, "province %d: USA units %d -> %d after the OD recruit order" % (PROVINCE, first, last))
    log = open(blog.name).read()
    check("refused" not in log and "was refused" not in log, "no order refused by GD5 (bridge log: %s)" % blog.name)
    return 1 if failures else 0

if __name__ == "__main__":
    try:
        code = main()
    finally:
        stop_all()
    print("live odmcl:", "FAILED" if code else "ok")
    sys.exit(code)
