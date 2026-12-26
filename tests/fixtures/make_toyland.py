"""Write the tiny world the offline tests translate in: 12 provinces in a 4x3 grid,
three countries, two ships. Nothing here comes from either game's map data.

    make_toyland.py <outdir>

  provinces          1  2  3  4      Canada (cid 2)   provinces 1-4
  (id = row*4+col+1) 5  6  7  8      USA    (cid 5)   provinces 5-8
                                     the right-hand column (4, 8, 12) is sea
                     9 10 11 12      Mexico (cid 7)   provinces 9-12
"""
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
COLS, ROWS = 4, 3
OWNER = {}
for p in range(1, COLS * ROWS + 1):
    OWNER[p] = 2 if p <= 4 else 5 if p <= 8 else 7
NAMES = {"2": "Canada", "5": "United States of America", "7": "Mexico"}
ISO = {"CAN": 2, "USA": 5, "MEX": 7}


def main(out):
    os.makedirs(out, exist_ok=True)
    def w(name, text):
        with open(os.path.join(out, name), "w") as f:
            f.write(text)
    w("mygrant_cid_to_name.json", json.dumps(NAMES))
    w("mygrant_nation_map.json", json.dumps(ISO))
    w("mygrant_id_to_key.json", json.dumps({str(p): "(%d, 0, 0)" % p for p in OWNER}))
    lines = []
    for p in OWNER:
        r, c = divmod(p - 1, COLS)
        nb = []
        if c > 0: nb.append(p - 1)
        if c < COLS - 1: nb.append(p + 1)
        if r > 0: nb.append(p - COLS)
        if r < ROWS - 1: nb.append(p + COLS)
        lines.append("%d %d %s" % (p, 1 if c == COLS - 1 else 0, " ".join(map(str, sorted(nb)))))
    w("mygrant_neighbors.txt", "\n".join(lines) + "\n")
    gw, gh = 16, 6        # 4 cells across a province, 2 down
    cells = []
    for y in range(gh):
        for x in range(gw):
            cells.append(str((y // 2) * COLS + x // 4 + 1))
    w("mygrant_sea_grid.txt", "%d %d 32\n%s\n" % (gw, gh, " ".join(cells)))
    cen = []
    for p in OWNER:
        r, c = divmod(p - 1, COLS)
        cen.append("%d %.4f %.4f" % (p, -180 + (c + 0.5) * 90, 90 - (r + 0.5) * 60))
    w("mygrant_prov_center.txt", "\n".join(cen) + "\n")
    # idx type cid lat lon hp  -- a US destroyer in sea province 8, a Canadian one in sea province 4
    w("mygrant_ships.txt", "0 destroyer 5 0.0 135.0 100\n1 destroyer 2 60.0 135.0 100\n")
    for name in ("mygrant_research_steps.txt", "mygrant_units.txt"):
        shutil.copy(os.path.join(HERE, "toyland", name), os.path.join(out, name))
    print("toyland ->", out)


if __name__ == "__main__":
    main(sys.argv[1])
