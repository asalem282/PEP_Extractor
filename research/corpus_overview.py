import sys, glob, os, re
import pymupdf
for f in sorted(glob.glob(sys.argv[1]+"/*.pdf")):
    d = pymupdf.open(f)
    txt = "".join(p.get_text() for p in d)
    ids = set(re.findall(r"\b[A-Z]{4}-\d{5}-V\d{2}\.\d{2}-[A-Z]{2}\b", txt))
    first = " ".join(d[0].get_text().split())[:160]
    print(f"{os.path.basename(f):38s} p={len(d):2d} chars={len(txt):6d} ids={sorted(ids)[:2]} gwp={'GWP' in txt} cc={'limat' in txt}\n    {first}")
