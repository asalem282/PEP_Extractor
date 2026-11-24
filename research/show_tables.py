import sys, json, glob, os
name, page = sys.argv[1], (int(sys.argv[2]) if len(sys.argv)>2 else None)
w = int(sys.argv[3]) if len(sys.argv)>3 else 16
for f in glob.glob("data/cache/*.json"):
    d = json.load(open(f))
    if name not in d["file"]: continue
    for ti,t in enumerate(d["tables"]):
        if page and t["page"]!=page: continue
        g = [["" for _ in range(t["n_cols"])] for _ in range(t["n_rows"])]
        for c in t["cells"]:
            for r in range(c["r"], c["r"]+c["rs"]):
                for k in range(c["c"], c["c"]+c["cs"]):
                    g[r][k] = ("H:" if c["col_header"] else "")+c["text"].replace("\n"," ")
        print(f"### {d['file']} table#{ti} page {t['page']} {t['n_rows']}x{t['n_cols']} ocr={t['ocr']}")
        for r in g: print(" | ".join(x[:w] for x in r))
