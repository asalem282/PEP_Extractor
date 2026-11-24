import sys, re, pymupdf
d = pymupdf.open(sys.argv[1]); pat = re.compile(sys.argv[2], re.I)
for i,p in enumerate(d):
    t = p.get_text("text", sort=True)
    if pat.search(t):
        print(f"=====PAGE {i+1}=====\n{t}")
