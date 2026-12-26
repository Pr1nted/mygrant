#!/usr/bin/env python3
"""Offline golden tests: orders in one game's form, the other game's form out.

Each case in golden/cases.json names a direction, an input, the output it must
produce (compared as JSON, not text) and phrases the player-facing notes must
contain. The world is the toy one in fixtures/make_toyland.py, so a case
depends on nothing from either game. Cases were read by hand against both
games' rules before they were written down; a change in output is a
translation change and wants the same review, not a regenerated file.

    golden_test.py [--bin build/odmcl]
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "fixtures"))
import make_toyland

def main():
    args = sys.argv[1:]
    binary = args[args.index("--bin") + 1] if "--bin" in args else os.path.join(HERE, "..", "build", "odmcl")
    if not os.path.isfile(binary):
        print("bridge binary not found: %s" % binary); return 1
    work = tempfile.mkdtemp(prefix="mygrant-golden-")
    tables = os.path.join(work, "tables")
    make_toyland.main(tables)
    cases = json.load(open(os.path.join(HERE, "golden", "cases.json")))
    failures = 0
    for c in cases:
        inp = os.path.join(work, "in.json")
        json.dump(c["input"], open(inp, "w"))
        env = dict(os.environ, MYGRANT_TABLE_DIR=tables)
        env["MYGRANT_TRANSLATE_OD" if c["direction"] == "od_to_gd5" else "MYGRANT_TRANSLATE_GD5"] = inp
        if c.get("mirror"):
            mp = os.path.join(work, "mirror.json")
            json.dump(c["mirror"], open(mp, "w"))
            env["MYGRANT_MIRROR"] = mp
        out = subprocess.run([binary, "odmcl"], env=env, capture_output=True, text=True, timeout=60).stdout.splitlines()
        body = [l for l in out if not l.startswith(("Mygrant", "[GDMCL]", "NOTES:"))]
        notes = " ".join(l[len("NOTES:"):] for l in out if l.startswith("NOTES:"))
        try:
            got = json.loads(body[0]) if body else None
        except ValueError:
            got = "unparsable: %r" % body
        problems = []
        if got != c["expect"]:
            problems.append("output\n      want %s\n      got  %s" % (json.dumps(c["expect"]), json.dumps(got)))
        for phrase in c.get("notes_contain", []):
            if phrase not in notes:
                problems.append("note lacks %r (notes: %r)" % (phrase, notes.strip()))
        if not c.get("notes_contain") and notes.strip():
            problems.append("unexpected note: %r" % notes.strip())
        print("  %-4s %s %s" % ("FAIL" if problems else "ok", c["direction"], c["name"]))
        for p in problems:
            print("      " + p)
        failures += bool(problems)
    print("%d cases, %d failed" % (len(cases), failures))
    return 1 if failures else 0

if __name__ == "__main__":
    sys.exit(main())
