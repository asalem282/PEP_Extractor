import sys, json, glob
sys.path.insert(0, ".")
import pymupdf
from pep_extractor.parsing import load_geometry, sha256_file
from pep_extractor.geometry import geo_tables
f, page = sys.argv[1], int(sys.argv[2]); w = int(sys.argv[3]) if len(sys.argv)>3 else 14
sha = sha256_file(f)
try: ocr = json.load(open(glob.glob(f"data/cache/{sha}*.json")[0]))["ocr_pages"]
except Exception: ocr = []
pg = load_geometry(pymupdf.open(f), ocr)[page-1]
for t in geo_tables(pg):
    g = [["" for _ in range(t["n_cols"])] for _ in range(t["n_rows"])]
    for c in t["cells"]: g[c["r"]][c["c"]] = c["text"]
    print(f"### geo page {page} {t["n_rows"]}x{t["n_cols"]} ruled={t["ruled"]} vruled={t["vruled"]} amb={t["ambiguous_cols"]} titles={t['titles']} label_head={t['label_head']} alerts={t['alerts']}")
    meta = {m["r"]: m for m in t["row_meta"]}
    for i, r in enumerate(g):
        m = meta.get(i, {})
        flag = ("M" if m.get("multi") else " ") + ("?" if m.get("ambiguous") else " ")
        print(flag, (r[0][:int(sys.argv[4]) if len(sys.argv)>4 else 46]).ljust(46), "|", " | ".join(x[:w] for x in r[1:]), ("  §"+m["section"][:20]) if m.get("section") else "", ("  STRAY "+str(m["stray"])) if m.get("stray") else "")
