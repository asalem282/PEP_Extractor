import sys, pymupdf
d = pymupdf.open(sys.argv[1])
pages = [int(x) for x in sys.argv[2].split(",")] if len(sys.argv)>2 else range(len(d))
for i in pages:
    print(f"=====PAGE {i+1}=====")
    print(d[i].get_text("text", sort=True))
