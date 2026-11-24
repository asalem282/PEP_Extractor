import sys, collections, pymupdf
d = pymupdf.open(sys.argv[1]); p = d[int(sys.argv[2])-1]
print("rotation", p.rotation, "rect", p.rect)
cnt = collections.Counter(); ex = collections.defaultdict(list)
for dr in p.get_drawings():
    for it in dr["items"]:
        k = it[0]
        if k == "re":
            r = it[1]; k = "re-h" if r.height < 2.5 and r.width > 15 else "re-v" if r.width < 2.5 and r.height > 8 else "re-box"
        elif k == "l":
            a, b = it[1], it[2]; k = "l-h" if abs(a.y-b.y) < 1 and abs(a.x-b.x) > 15 else "l-v" if abs(a.x-b.x) < 1 and abs(a.y-b.y)>8 else "l-other"
        cnt[k] += 1
        if len(ex[k]) < 2: ex[k].append((str(it[1])[:60], dr.get("type"), dr.get("fill"), dr.get("color")))
print(dict(cnt)); [print(" ", k, v) for k, v in ex.items()]
