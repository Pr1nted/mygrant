"""A headless GD5 host for the live tests: Greater Diplomacy 5's own realtime
server on a converted match, the host seated and submitting empty drafts.

    python3 gd5_host.py --gd5 <gd5 checkout> --bundle <converted bundle> --port N
                        [--country Canada] [--dump state.jsonl --province ID ...]

Run it with GD5's own interpreter (it imports GD5). Writes the invite to
--invite-file, and after every turn one JSON line to --dump: the turn, each
nation's research queue and the units standing in the --province ids, and the province of every od-ship-*.
"""
import argparse, base64, json, os, sys, tempfile, time

ap = argparse.ArgumentParser()
ap.add_argument("--gd5", required=True)
ap.add_argument("--bundle", required=True)
ap.add_argument("--port", type=int, default=38480)
ap.add_argument("--country", default="Canada")
ap.add_argument("--invite-file", default="/tmp/gd5host.invite")
ap.add_argument("--dump", default="")
ap.add_argument("--province", type=int, action="append", default=[])
args = ap.parse_args()

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.chdir(args.gd5); sys.path.insert(0, args.gd5)
from tests import app_harness
app_harness.boot()
from data.map.load_map import load_backend_state
from data import queries
from data.multiplayer.realtime.session import (RealtimeConfig, RealtimeSession, RealtimeServer,
    MapRealtimeDriver, create_match_certificate)

m = load_backend_state(args.bundle, is_scenario=False)
countries = queries.get_active_playable_nations(m.map_data, m.nation_data)
cfg = RealtimeConfig(args.bundle, {}, 2, 200, 30, "127.0.0.1", args.port)
drv = MapRealtimeDriver(m)
sess = RealtimeSession(cfg, countries, "Host", drv, "")
cert, key, fp = create_match_certificate(tempfile.mkdtemp(prefix="gd5-rt-"))
srv = RealtimeServer(sess, cert, key)
srv.start(args.port)
invite = "gd5rt:" + base64.urlsafe_b64encode(json.dumps(
    {"v": 1, "host": "127.0.0.1", "port": args.port, "session": sess.session_id, "fingerprint": fp}).encode()).decode()
open(args.invite_file, "w").write(invite)
sess.select_country(sess.host_id, args.country); sess.set_ready(sess.host_id, True)
print("host seated as", args.country, flush=True)

def snapshot(turn):
    out = {"turn": turn, "research": {}, "units": {}, "ships": {}}
    for name, n in m.nation_data.items():
        q = n.get("research_queue") or []
        if q: out["research"][name] = [e.get("tech_name") for e in q]
    for v in m.map_data.values():
        for u in v.get("units", []):
            if str(u.get("unit_id", "")).startswith("od-ship-"): out["ships"][u["unit_id"]] = v.get("id")
    ids = set(args.province)
    for v in m.map_data.values():
        if v.get("id") in ids:
            out["units"][str(v["id"])] = [{"type": u.get("type"), "owner": u.get("owner"), "health": u.get("health")}
                                          for u in v.get("units", [])]
    return out

last_turn = None
while True:
    time.sleep(1)
    try:
        if sess.phase == "LOBBY" and len(sess.players) >= 2:
            ok, why = sess.can_start()
            if ok:
                sess.start(sess.host_id); print("STARTED", flush=True)
        elif sess.phase == "TURN":
            if args.dump and sess.turn_number != last_turn:
                last_turn = sess.turn_number
                with open(args.dump, "a") as f:
                    f.write(json.dumps(snapshot(last_turn)) + "\n")
            h = sess.players[sess.host_id]
            if not h.submitted and not sess._processing:
                sess.sync_draft(sess.host_id, sess.turn_number, [])
                sess.submit(sess.host_id, sess.turn_number)
                print("host submitted turn", sess.turn_number, flush=True)
    except Exception as e:
        print("loop error", e, flush=True)
