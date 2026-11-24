import sys, time
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode, OcrMacOptions
mode, f, pages = sys.argv[1], sys.argv[2], sys.argv[3]
o = PdfPipelineOptions()
o.do_table_structure = True
o.table_structure_options.mode = TableFormerMode.ACCURATE
o.table_structure_options.do_cell_matching = True
if mode == "noocr": o.do_ocr = False
else:
    o.do_ocr = True
    o.ocr_options = OcrMacOptions(force_full_page_ocr=True, lang=["fr-FR","en-US"])
conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=o)})
a,b = [int(x) for x in pages.split("-")]
t=time.time(); r = conv.convert(f, page_range=(a,b)); doc=r.document
print("time %.1fs tables %d"%(time.time()-t, len(doc.tables)))
for tb in doc.tables[:int(sys.argv[4]) if len(sys.argv)>4 else 3]:
    print("### page", tb.prov[0].page_no); print(tb.export_to_dataframe(doc).to_csv(sep="|")[:2500])
