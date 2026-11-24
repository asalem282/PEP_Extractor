import sys, pymupdf
d = pymupdf.open(sys.argv[1]); p = d[int(sys.argv[2])-1]
strategy = sys.argv[3] if len(sys.argv)>3 else "lines"
tabs = p.find_tables(strategy=strategy)
print("drawings:", len(p.get_drawings()), "tables:", len(tabs.tables))
for t in tabs.tables:
    print("--- table", t.bbox, t.row_count, "x", t.col_count)
    for r in t.extract()[:int(sys.argv[4]) if len(sys.argv)>4 else 12]:
        print(" | ".join((c or "∅").replace("\n"," ⏎ ")[:28] for c in r))
