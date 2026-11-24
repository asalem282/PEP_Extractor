import sys, glob, time, os, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pep_extractor.parsing import parse_pdf
for f in sorted(glob.glob(sys.argv[1] + "/*.pdf")):
    t = time.time()
    try:
        d = parse_pdf(f, cache_dir=sys.argv[2])
        print(f"{os.path.basename(f):36s} pages={d['n_pages']:2d} ocr={d['ocr_pages']} tables={len(d['tables'])} items={len(d['items'])} {time.time()-t:.0f}s", flush=True)
    except Exception as e:
        print("FAIL", f, e, flush=True); traceback.print_exc()
