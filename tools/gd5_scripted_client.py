"""Scripted GD5 client (plays through the bridge's gdmcl listener): join the bridge, take USA, ready, then submit plan[turn] each turn.
usage: gd5client.py <port> <plan.json> <turns>"""
import json, os, socket, ssl, struct, sys, time
port, plan, turns = int(sys.argv[1]), json.load(open(sys.argv[2])), int(sys.argv[3])
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port)))
s.settimeout(900)
rid = [0]; sid = "mygrant-bridge"
def send(t, payload):
    rid[0] += 1
    b = json.dumps({"version": 1, "game_version": "v50", "type": t, "session_id": sid,
                    "request_id": "c-%d" % rid[0], "payload": payload}).encode()
    s.sendall(struct.pack(">I", len(b)) + b)
def recv():
    h = b""
    while len(h) < 4:
        c = s.recv(4 - len(h)); 
        if not c: return None
        h += c
    n = struct.unpack(">I", h)[0]; b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: return None
        b += c
    return json.loads(b)
def find(d, key):
    if isinstance(d, dict):
        if key in d and not isinstance(d[key], (dict, list)): return d[key]
        for v in d.values():
            r = find(v, key)
            if r is not None: return r
    elif isinstance(d, list):
        for v in d:
            r = find(v, key)
            if r is not None: return r
send("join", {"name": "GD5 Player", "password": ""})
sent = set(); picked = False; done = 0; t0 = time.time()
while done < turns and time.time() - t0 < 600:
    m = recv()
    if m is None: print("closed"); break
    t = m.get("type")
    open(os.environ.get('MYGRANT_CLIENT_FRAMES','/tmp/gd5c_frames.jsonl'),'a').write(json.dumps(m)+'\n')
    if t in ("error",): print("ERROR", json.dumps(m)[:300])
    if t == "ok" and not picked:
        picked = True; send("select_country", {"country_id": "USA"}); send("ready", {"ready": True}); print("joined, USA, ready"); continue
    if t in ("state", "state_update", "ok"):
        phase, turn = find(m, "phase"), find(m, "turn")
        if phase == "TURN" and isinstance(turn, int) and turn not in sent:
            sent.add(turn); cmds = plan.get(str(turn), [])
            print("turn", turn, "sending", len(cmds), "commands")
            send("sync_draft", {"turn": turn, "commands": cmds}); time.sleep(0.5)
            send("submit", {"turn": turn}); done += 1
    elif t not in ("ping", "chat", "ok"):
        print("got", t, json.dumps(m)[:160])
    elif t == "chat": print("CHAT", json.dumps(m)[:200])
    elif t == "ping": send("pong", {"nonce": find(m, "nonce")})
print("finished", done)
