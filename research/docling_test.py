import sys, time, json
from docling.document_converter import DocumentConverter
conv = DocumentConverter()
for f in sys.argv[2:]:
    t=time.time(); r = conv.convert(f); doc = r.document
    name = f.split("/")[-1][:-4]
    out = []
    for ti, tb in enumerate(doc.tables):
        pg = tb.prov[0].page_no if tb.prov else None
        df = tb.export_to_dataframe(doc)
        out.append(f"### table {ti} page {pg} shape {df.shape}\n{df.to_csv(sep='|')}")
    open(f"{sys.argv[1]}/{name}.tables.txt","w").write("\n".join(out))
    print(name, "tables", len(doc.tables), "time %.1fs"%(time.time()-t))
