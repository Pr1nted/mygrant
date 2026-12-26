#!/usr/bin/env python3
"""Live: a GD5 client plays turns on a real OD dedicated server through the bridge.

The other direction from live_odmcl_test.py. OpenDoctrinesServer runs headless
with a stand-in account service (OD's tests/mock_issuer.mjs); a scripted OD
player takes Canada; the bridge (gdmcl) joins the server with a real ticket and
seats a scripted GD5 client as the United States. The GD5 client orders a recruit
in province 833 on its first turn; after the OD server resolves the turn the
state the bridge sends back must show the unit.

Needs both source trees, a built OpenDoctrinesServer and CampaignClient, node,
and Dragoman, so it is not in the default run:

    OD_DIR=... GD5_DIR=... [OD_BUILD=<od build dir>] python3 -I tests/live_gdmcl_test.py

Exit 0 pass, 1 fail, 77 skipped because something is missing.
"""
import json, os, signal, ssl, subprocess, sys, tempfile, time, socket, base64

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GD5 = os.environ.get("GD5_DIR", os.path.join(os.path.dirname(ROOT), "bench-competitors", "gd5-release"))
OD = os.environ.get("OD_DIR", os.path.join(os.path.dirname(ROOT), "OpenDoctrines"))
OD_BUILD = os.environ.get("OD_BUILD", os.path.join(OD, "cmake-build-debug"))
DRAGOMAN = os.environ.get("DRAGOMAN_BIN", os.path.join(os.path.dirname(ROOT), "dragoman", "build", "dragoman"))
BIN = os.path.join(ROOT, "build", "odmcl")
SERVER, CLIENT = os.path.join(OD_BUILD, "OpenDoctrinesServer"), os.path.join(OD_BUILD, "CampaignClient")
ISSUER_JS = os.path.join(OD, "tests", "mock_issuer.mjs")
PROVINCE = 833
CANADA = 2

need = [GD5, OD, SERVER, CLIENT, ISSUER_JS, DRAGOMAN, BIN]
missing = [p for p in need if not os.path.exists(p)]
if missing or subprocess.run(["which", "node"], capture_output=True).returncode:
    print("skipped: not found:", ", ".join(missing) or "node"); sys.exit(77)

procs, failures = [], 0
def check(ok, what):
    global failures
    print("  %s %s" % ("ok  " if ok else "FAIL", what)); failures += (not ok)

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-800:], r.stderr[-800:]); raise SystemExit("setup failed: %s" % cmd[:3])

def spawn(cmd, log, env=None):
    f = open(log, "w")
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
    procs.append(p); return p

def wait_for(path, text, secs):
    for _ in range(int(secs * 10)):
        if os.path.exists(path) and text in open(path, errors="replace").read(): return True
        time.sleep(0.1)
    return False

def set_config(path, **kv):
    """server.json: each `"key": value` line's value replaced; string methods only."""
    lines = open(path).read().split("\n")
    for k, v in kv.items():
        hit = 0
        for i, l in enumerate(lines):
            s = l.strip()
            if s.startswith('"%s":' % k):
                lead = l[:len(l) - len(l.lstrip())]
                lines[i] = '%s"%s": %s%s' % (lead, k, json.dumps(v), "," if s.endswith(",") else "")
                hit += 1
        if hit != 1: raise SystemExit("no single setting %s in %s" % (k, path))
    open(path, "w").write("\n".join(lines))

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def stop_all():
    for p in procs:
        if p.poll() is None: p.send_signal(signal.SIGTERM)
    time.sleep(1)
    for p in procs:
        if p.poll() is None: p.kill()

def find_key(o, key, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key: out.append(v)
            find_key(v, key, out)
    elif isinstance(o, list):
        for v in o: find_key(v, key, out)

def main():
    work = tempfile.mkdtemp(prefix="mygrant-livegd-")
    tables, raw, match, data = [os.path.join(work, d) for d in ("tables", "raw", "match", "data")]
    os.makedirs(tables); os.makedirs(os.path.join(data, "saves"))
    odmap = os.path.join(OD, "data", "STDmaps", "map.odmap")
    print("[1] converting OD's standard map for GD5 ->", work)
    run([DRAGOMAN, "convert", odmap, raw, "--to", "gd5"])
    run([sys.executable, "-I", os.path.join(ROOT, "tools", "make_nation_map.py"), odmap, tables, raw])
    run([sys.executable, "-I", os.path.join(ROOT, "tools", "make_gd5_match.py"), "--odmap", odmap, "--bundle", raw,
         "--gd5", GD5, "--no-units", "--out", match, "--tables", tables])

    print("[2] OD dedicated server with a stand-in account service")
    for e in os.listdir(os.path.join(OD, "data")):
        if e not in ("account.json", "config.json", "servers.json", "saves", "tools", "mods.json"):
            os.symlink(os.path.join(OD, "data", e), os.path.join(data, e))
    ilog = os.path.join(work, "issuer.log")
    spawn(["node", ISSUER_JS, "--port", "0"], ilog)
    if not wait_for(ilog, "ready on ", 10): print("issuer did not start"); return 1
    issuer = ""
    for tok in open(ilog).read().split():
        if tok.startswith("http://"): issuer = tok; break
    open(os.path.join(data, "config.json"), "w").write('{"accountIssuer": "%s", "accountAgreed": true}\n' % issuer)
    open(os.path.join(data, "account.json"), "w").write('{"issuer": "%s", "token": "dev-host"}\n' % issuer)
    cfg, port = os.path.join(work, "server.json"), free_port()
    subprocess.run([SERVER, "--write-config", "--config", cfg, "--data", data], capture_output=True)
    set_config(cfg, map="map", port=port, tunnel="off", **{"turn-seconds": 30, "auto.start-at-players": 2,
                                                          "auto.start-min-players": 2})
    slog = os.path.join(work, "server.log")
    spawn([SERVER, "--config", cfg, "--data", data], slog)
    if not wait_for(slog, "session open", 180): print("server never opened a session; see", slog); return 1

    print("[3] OD player takes Canada")
    clog = os.path.join(work, "canada.log")
    spawn([CLIENT, "--issuer", issuer, "--address", "127.0.0.1:%d" % port, "--code", "TEST-GAME",
           "--token", "dev-canada", "--claim", str(CANADA), "--seconds", "240"], clog)
    check(wait_for(clog, "ROSTER", 30), "Canada joined the dedicated server")

    print("[4] bridge (gdmcl) joins the server with a real ticket, seats the GD5 client as USA")
    bport = free_port()
    env = dict(os.environ, MYGRANT_TABLE_DIR=tables, MYGRANT_GD5_MAP_DIR=match, MYGRANT_COUNTRY="USA",
               MYGRANT_OD_TOKEN="dev-gd5")
    blog = os.path.join(work, "bridge.log")
    spawn([BIN, "gdmcl", "--server", "ws://127.0.0.1:%d" % port, "--port", str(bport)], blog, env)
    if not wait_for(blog, "Certificate fingerprint", 30): print("bridge never listened; see", blog); return 1
    fp = [l for l in open(blog).read().split("\n") if "Certificate fingerprint:" in l][0].split()[-1]
    invite = "gd5rt:" + base64.urlsafe_b64encode(json.dumps(
        {"v": 1, "host": "127.0.0.1", "port": bport, "session": "mygrant-bridge", "fingerprint": fp}).encode()).decode()
    time.sleep(2)
    btxt = open(blog).read()
    check("bridge-local" not in btxt, "the bridge sent a minted ticket, not the unchecked one")

    print("[5] scripted GD5 client: recruit in %d on its first turn" % PROVINCE)
    plan = os.path.join(work, "plan.json")
    cmds = [{"type": "province_queue", "province_id": PROVINCE, "queue": "unit_queue",
             "items": [{"unit_type": "Supported Rifle Infantry III"}]}]
    json.dump({"2": cmds}, open(plan, "w"))
    frames = os.path.join(work, "frames.jsonl")
    cenv = dict(os.environ, MYGRANT_CLIENT_FRAMES=frames)
    glog = os.path.join(work, "gd5client.log")
    gp = spawn([sys.executable, "-u", os.path.join(ROOT, "tools", "gd5_scripted_client.py"), str(bport), plan, "3"], glog, cenv)
    for _ in range(300):
        if gp.poll() is not None: break
        time.sleep(1)
    gtxt = open(glog).read()
    check("joined, USA, ready" in gtxt, "GD5 client joined and took the United States")
    check("sending 1 commands" in gtxt, "GD5 client sent its recruit order on its first turn")
    check("finished 3" in gtxt, "GD5 client played 3 turns on the OD server")
    check("TURN 2" in open(clog).read(), "the OD server resolved a turn and Canada saw turn 2")

    print("[6] what the OD server did with it")
    keys = json.load(open(os.path.join(tables, "mygrant_id_to_key.json")))
    key = keys.get(str(PROVINCE))
    # The first frame is GD5's own starting world (air units only here); every
    # later one carries the ground armies OD sent. A recruit that the OD server
    # resolved shows up as infantry in the province.
    counts = []
    for line in open(frames):
        hits = []
        if key: find_key(json.loads(line), key, hits)
        for h in hits:
            if isinstance(h, dict):
                counts.append(sum(1 for u in h.get("units", [])
                                  if "Infantry" in str(u.get("type", "")) and "United States" in str(u.get("owner", ""))))
    check(bool(counts), "state frames carried province %d (key %s)" % (PROVINCE, key))
    check(bool(counts) and counts[0] == 0 and max(counts) >= 1,
          "province %d: USA infantry %s before, %s after the OD server resolved the recruit" % (
              PROVINCE, counts[0] if counts else "?", max(counts) if counts else "?"))
    return 1 if failures else 0

if __name__ == "__main__":
    try:
        code = main()
    finally:
        stop_all()
    print("live gdmcl:", "FAILED" if code else "ok")
    sys.exit(code)
