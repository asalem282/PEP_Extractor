import sys, json, glob
sys.path.insert(0, ".")
import pymupdf
from pep_extractor.parsing import load_geometry
from pep_extractor.geometry import build_lines
f, page, y0, y1 = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
pg = load_geometry(pymupdf.open(f), [])[page-1]
for ln in build_lines(pg["words"]):
    if y0 <= ln.cy <= y1:
        print(f"y={ln.y0:.1f}-{ln.y1:.1f} h={ln.h:.1f} :: " + " ¦ ".join(f"[{s.kind[0]}]{s.text}@{s.x0:.0f}-{s.x1:.0f}" for s in ln.segs)[:300])
