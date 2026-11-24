import sys, pymupdf
from pep_extractor import parsing, geometry
f, pno = sys.argv[1], int(sys.argv[2])
pg = parsing.load_geometry(pymupdf.open(f), [pno])[pno-1]
for t in geometry.geo_tables(pg):
    print("TABLE", [round(x) for x in t["bbox"]], {k for k in t if k not in ("cells","bbox")})
    rows = {}
    for c in t["cells"]: rows.setdefault(c["r"], {})[c["c"]] = c["text"]
    for r in sorted(rows): print("   ", [rows[r].get(c, "")[:14] for c in range(max(rows[r]) + 1)])
