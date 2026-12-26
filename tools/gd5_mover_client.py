"""Scripted GD5 client for the live gdmcl test: recruit, then move what was recruited.

usage: gd5_mover_client.py <port> <from-province-id> <to-province-id> <key-of-from> <turns> <key-of-to> <map_data.json>

Joins the bridge as the USA. On its first turn it orders an infantry recruit in
<from> and a research pick. On each later turn it looks at the state the bridge
sent: once one of its infantry stands in <from> it orders it to <to> (a
unit_order MOVE), once. Every turn it prints where its infantry stand, so the
test can follow the unit across turns:

    POS turn=4 <province-id>=<count> ...
"""
import json, os, socket, ssl, struct, sys, time

port, src, dst, srckey, turns = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)))
s.settimeout(900)
rid = [0]

def send(t, payload):
    rid[0] += 1
    b = json.dumps({"version": 1, "game_version": "v50", "type": t, "session_id": "mygrant-bridge",
                    "request_id": "c-%d" % rid[0], "payload": payload}).encode()
    s.sendall(struct.pack(">I", len(b)) + b)

def recv():
    h = b""
    while len(h) < 4:
        c = s.recv(4 - len(h))
        if not c: return None
        h += c
    n = struct.unpack(">I", h)[0]; b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: return None
        b += c
    return json.loads(b)

def find_state(m):
    """(phase, turn, provinces) from any frame that carries a game state."""
    st = m.get("payload", {}).get("state") if isinstance(m.get("payload"), dict) else None
    if not isinstance(st, dict): return None
    gs = st.get("game_state") or {}
    return st.get("phase"), st.get("turn"), gs.get("provinces") or {}

def us_ships(provs):
    out = {}
    for key, p in provs.items():
        n = [i for i, u in enumerate(p.get("units", []))
             if u.get("naval_unit") and "United States" in str(u.get("owner"))
             and str(u.get("unit_id", "")).startswith("od-ship-")]
        if n: out[key] = n
    return out

def us_infantry(provs):
    out = {}
    for key, p in provs.items():
        n = [i for i, u in enumerate(p.get("units", []))
             if "Infantry" in str(u.get("type")) and "United States" in str(u.get("owner"))]
        if n: out[key] = n
    return out

send("join", {"name": "GD5 Player", "password": ""})
# The bridge sends the starting world once and then only the provinces that
# changed, so what stands where is accumulated across frames.
held = {}                     # province key -> number of USA infantry
ship_id = None; where = {}          # the ordered ship's unit_id, and where each od-ship stands
def absorb(provs):
    for key, p in provs.items():
        for uid in [u for u, k in where.items() if k == key]: del where[uid]
        for u in p.get("units", []):
            if str(u.get("unit_id", "")).startswith("od-ship-"): where[u["unit_id"]] = key
        held[key] = len(us_infantry({key: p}).get(key, []))
        ships_held[key] = len(us_ships({key: p}).get(key, []))
def indexes(provs, key):
    return us_infantry({key: provs[key]}).get(key, []) if key in provs else []

picked = False; sent = set(); moved = False; done = 0; t0 = time.time()
cur_turn = None; cur_phase = None; last_provs = {}
dstkey = sys.argv[6]
mapdata = json.load(open(sys.argv[7]))            # GD5 map: id, terrain and neighbours per province key
id_to_key = {str(v["id"]): k for k, v in mapdata.items() if "id" in v}
ship_from = ship_to = None; ship_moved = False; ships_held = {}
SEA = ("ocean", "coastal_sea")
s.settimeout(3)
def log_ship(tag):
    print("SPOS %s turn=%s at=%s" % (tag, cur_turn, (where.get(ship_id) or "-").replace(" ", "")), flush=True)

def log_pos(tag):
    print("POS %s turn=%s src=%d dst=%d" % (tag, cur_turn, held.get(srckey, 0), held.get(dstkey, 0)), flush=True)
while done < turns and time.time() - t0 < 900:
    try:
        m = recv()
    except socket.timeout:
        m = {"type": "_quiet"}
    except ssl.SSLError as e:
        if "timed out" not in str(e): raise
        m = {"type": "_quiet"}
    if m is None: print("closed"); break
    t = m.get("type")
    if t == "ok" and not picked:
        picked = True
        send("select_country", {"country_id": "USA"}); send("ready", {"ready": True}); print("joined, USA, ready", flush=True)
        continue
    if t == "ping":
        send("pong", {}); continue
    st = find_state(m) if t in ("state", "state_update", "ok") else None
    if st:
        cur_phase, cur_turn, provs = st
        if provs:
            absorb(provs); last_provs.update(provs); log_pos("frame")
            if ship_id: log_ship("frame")
    # Decide a turn once the frames for it have stopped arriving: the bridge
    # sends the turn's changes after the turn opens.
    if t == "_quiet" and cur_phase == "TURN" and isinstance(cur_turn, int) and cur_turn not in sent:
        sent.add(cur_turn); cmds = []
        if len(sent) == 1:
            cmds = [{"type": "province_queue", "province_id": src, "queue": "unit_queue",
                     "items": [{"unit_type": "Supported Rifle Infantry III"}]},
                    {"type": "research_queue", "tech_names": ["resource_refining"]}]
        elif not moved and held.get(srckey, 0) >= 1:
            idx = indexes(last_provs, srckey)
            if idx:
                cmds = [{"type": "unit_order", "province_id": src, "unit_index": idx[0],
                         "order": {"type": "MOVE", "path": [src, dst]}}]
                moved = True; log_pos("at-move"); print("MOVE sent turn=%s" % cur_turn, flush=True)
        if len(sent) >= 2 and not ship_moved:
            for key, idx in us_ships(last_provs).items():
                seas = [n for n in mapdata.get(key, {}).get("neighbors", [])
                        if mapdata.get(id_to_key.get(str(n), ""), {}).get("terrain") in SEA]
                if idx and seas and mapdata.get(key, {}).get("terrain") in SEA:
                    ship_from, ship_to = key, id_to_key[str(seas[0])]
                    ship_id = last_provs[key]["units"][idx[0]]["unit_id"]
                    cmds.append({"type": "unit_order", "province_id": mapdata[key]["id"], "unit_index": idx[0],
                                 "unit_id": last_provs[key]["units"][idx[0]]["unit_id"],
                                 "order": {"type": "MOVE", "path": [seas[0]]}})
                    ship_moved = True; log_ship("at-move")
                    print("SHIP sent turn=%s from=%s to=%s" % (cur_turn, key.replace(" ", ""), ship_to.replace(" ", "")), flush=True)
                    break
        print("turn", cur_turn, "sending", len(cmds), "commands", flush=True)
        send("sync_draft", {"turn": cur_turn, "commands": cmds}); time.sleep(0.5)
        send("submit", {"turn": cur_turn}); done += 1
print("finished", done, flush=True)
