import sys, pymupdf
d = pymupdf.open(sys.argv[1])
for i,p in enumerate(d):
    ims = p.get_image_info()
    big = [ (round(im['bbox'][2]-im['bbox'][0]), round(im['bbox'][3]-im['bbox'][1])) for im in ims if (im['bbox'][2]-im['bbox'][0])>150]
    print(i+1, "chars", len(p.get_text()), "words", len(p.get_text('words')), "bigimgs", big, "drawings", len(p.get_drawings()))
