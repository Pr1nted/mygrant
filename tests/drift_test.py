#!/usr/bin/env python3
"""The bridge must know what both games can say.

data/coverage.json lists every order kind of OD and of GD5 and what the bridge
does with it. This test fails when:

  * a kind marked translated/told is not in the bridge source,
  * a translated or told kind has no golden case (tests/golden/cases.json),
  * a game has grown an order kind nobody has classified (needs the game's
    source: GD5_DIR for GD5, OD_DIR for OpenDoctrines; without them that half
    is skipped and says so).

A game update that adds an order therefore stops this test until someone
decides: translate it, tell the player, or write down why it is dropped.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
cov = json.load(open(os.path.join(ROOT, "data", "coverage.json")))
cases = json.load(open(os.path.join(HERE, "golden", "cases.json")))
bridge = open(os.path.join(ROOT, "src", "bridge.cpp")).read()
bad, skipped = [], []

def known(side):
    c = cov[side]
    return set(c["translated"]) | set(c["told"]) | set(c["untranslated"])

# 1. listed kinds exist in the bridge
for side in ("od_orders", "gd5_commands"):
    for kind in cov[side]["translated"] + cov[side]["told"]:
        if '"%s"' % kind not in bridge:
            bad.append("%s %s is listed but not in bridge.cpp" % (side, kind))

# 2. listed kinds have golden cases
def od_keys(case):
    return set(case["input"]) if case["direction"] == "od_to_gd5" else set()
def gd5_types(case):
    return {c.get("type") for c in case["input"]} if case["direction"] == "gd5_to_od" else set()
od_used = set().union(*[od_keys(c) for c in cases])
gd5_used = set().union(*[gd5_types(c) for c in cases])
told_cases = [c for c in cases if c.get("notes_contain")]
told_od = set().union(*[od_keys(c) for c in told_cases])
told_gd5 = set().union(*[gd5_types(c) for c in told_cases])
for kind in cov["od_orders"]["translated"]:
    if kind not in od_used: bad.append("OD %s has no golden case" % kind)
for kind in cov["od_orders"]["told"]:
    if kind not in told_od: bad.append("OD %s has no golden case that checks the note" % kind)
for kind in cov["gd5_commands"]["translated"]:
    if kind not in gd5_used: bad.append("GD5 %s has no golden case" % kind)
for kind in cov["gd5_commands"]["told"]:
    if kind not in told_gd5: bad.append("GD5 %s has no golden case that checks the note" % kind)

# 3. the games have not grown an unclassified kind
def scan(text, opener, closer, start=0):
    out, i = set(), start
    while True:
        j = text.find(opener, i)
        if j < 0: return out
        k = text.find(closer, j + len(opener))
        out.add(text[j + len(opener):k]); i = k

gd5 = os.environ.get("GD5_DIR", os.path.join(os.path.dirname(ROOT), "bench-competitors", "gd5-release"))
pa = os.path.join(gd5, "map_logic", "actions", "player_actions.py")
if os.path.exists(pa):
    found = scan(open(pa).read(), '{"type": "', '"')
    for kind in sorted(found - known("gd5_commands")):
        bad.append("GD5 sends command '%s' and coverage.json does not list it" % kind)
else:
    skipped.append("GD5 command kinds (no GD5 checkout at %s; set GD5_DIR)" % gd5)

od = os.environ.get("OD_DIR", os.path.join(os.path.dirname(ROOT), "OpenDoctrines"))
mp = os.path.join(od, "src", "Game_Multiplayer.cpp")
ch = os.path.join(od, "src", "Game_MpChoices.cpp")
if os.path.exists(mp) and os.path.exists(ch):
    text = open(mp).read()
    body = text[text.index("std::vector<uint8_t> Game::mpSerializeOrders"):]
    found = scan(body[:body.index("\nstd::vector<uint8_t> Game::") if "\nstd::vector<uint8_t> Game::" in body[10:] else len(body)], 'j["', '"]')
    found |= scan(open(ch).read(), 'j["', '"]')
    for kind in sorted(found - known("od_orders")):
        bad.append("OD sends order '%s' and coverage.json does not list it" % kind)
else:
    skipped.append("OD order kinds (no OpenDoctrines tree at %s; set OD_DIR)" % od)

for s in skipped:
    print("  skipped:", s)
n_un = len(cov["od_orders"]["untranslated"]) + len(cov["gd5_commands"]["untranslated"])
print("  coverage: OD %d translated, %d told; GD5 %d translated, %d told; %d kinds dropped on purpose or not yet mapped" % (
    len(cov["od_orders"]["translated"]), len(cov["od_orders"]["told"]),
    len(cov["gd5_commands"]["translated"]), len(cov["gd5_commands"]["told"]), n_un))
for b in bad:
    print("  FAIL", b)
print("drift: %s" % ("FAILED" if bad else "ok"))
sys.exit(1 if bad else 0)
