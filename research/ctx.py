import sys, re, pymupdf
d = pymupdf.open(sys.argv[1]); pat = re.compile(sys.argv[2], re.I); n=int(sys.argv[3]); w=int(sys.argv[4]) if len(sys.argv)>4 else 230
for i,p in enumerate(d):
    L = [l for l in p.get_text("text", sort=True).split("\n") if l.strip()]
    hit = [k for k,l in enumerate(L) if pat.search(l)]
    if hit:
        a=max(0,hit[0]-12); print(f"=====PAGE {i+1} ({len(L)} lines, first hit {hit[0]})=====")
        for l in L[a:a+n]: print(l[:w])
