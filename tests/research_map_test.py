"""research_lines.json must name only OD nodes the game defines and GD5 techs the bridge knows."""
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(here)
data = json.load(open(os.path.join(root, "data", "research_lines.json")))
bridge_src = open(os.path.join(root, "src", "bridge.cpp")).read()
# The OD node names are checked against the game when its tree is at hand
# (OD_DIR, default ../OpenDoctrines); alone, only the GD5 side is checked.
od_dir = os.environ.get("OD_DIR", os.path.join(os.path.dirname(root), "OpenDoctrines"))
od_file = os.path.join(od_dir, "src", "Game_Research.cpp")
research_src = open(od_file).read() if os.path.exists(od_file) else None
if research_src is None:
    print("note: no OD tree at %s, OD node names not checked" % od_dir)

bad = []
for line, nodes in data["od_lines"].items():
    for n in nodes:
        if research_src is not None and '"' + n + '"' not in research_src:
            bad.append("OD node %s (line %s) is not in Game_Research.cpp" % (n, line))
for tech, line in data["tech_line"].items():
    if line not in data["od_lines"]:
        bad.append("tech %s points at unknown line %s" % (tech, line))
    if '"' + tech + '"' not in bridge_src:
        bad.append("tech %s is not in bridge.cpp" % tech)
if bad:
    print("\n".join(bad))
    sys.exit(1)
print("research_lines.json: %d lines, %d techs OK" % (len(data["od_lines"]), len(data["tech_line"])))
