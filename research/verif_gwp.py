"""Contrôle visuel des lignes GWP-total : découpe l'en-tête du tableau + la ligne dans le PDF, et liste les valeurs extraites."""
import json, sqlite3, sys
from pathlib import Path
import pymupdf
ROOT = Path(__file__).resolve().parent.parent
out = ROOT / "research" / "verif"
db = sqlite3.connect(ROOT / "donnees" / "pep.sqlite"); db.row_factory = sqlite3.Row
lines = []
n = 0
for d in db.execute("SELECT * FROM documents ORDER BY id"):
    f = ROOT / "donnees" / "resultats" / f"{d['id']}.json"
    if not f.exists(): continue
    r = json.loads(f.read_text())
    tabs = {t["table_id"]: t for t in r["tableaux"]}
    groups = {}
    for v in r["indicateurs"]:
        if v["indicateur_code"] in ("GWP-total", "GWP"):
            groups.setdefault((v["table_id"], v["ligne"]), []).append(v)
    pdf = pymupdf.open(d["path"])
    for (tid, li), vs in groups.items():
        n += 1
        page = pdf[vs[0]["page"] - 1]
        if page.rotation: page.remove_rotation()
        tb = tabs[tid]["bbox"]
        bb = [v["bbox"] for v in vs if v.get("bbox")]
        y0r, y1r = min(b[1] for b in bb) - 4, max(b[3] for b in bb) + 4
        x0, x1 = max(0, tb[0] - 5), min(page.rect.width, max(tb[2], max(b[2] for b in bb)) + 5)
        top = tb[1] - 14
        parts = [pymupdf.Rect(x0, top, x1, y1r)] if y0r - top < 150 else [pymupdf.Rect(x0, top, x1, top + 95), pymupdf.Rect(x0, y0r - 3, x1, y1r)]
        pix = [page.get_pixmap(clip=p, dpi=130) for p in parts]
        W, H = max(p.width for p in pix), sum(p.height for p in pix) + 4 * (len(pix) - 1)
        img = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, W, H)); img.clear_with(255)
        y = 0
        for p in pix:
            p.set_origin(0, y); img.copy(p, pymupdf.IRect(0, y, p.width, y + p.height)); y += p.height + 4
        name = f"{n:02d}_{d['id']}_{tid}_{li}.png"; img.save(out / name)
        lines.append(f"## {n:02d} {d['filename']} p{vs[0]['page']} {tid} l{li} [{vs[0]['indicateur_original'][:40]}] unité={vs[0]['unite']} | {vs[0]['perimetre']}")
        for v in sorted(vs, key=lambda v: v["colonne"]):
            lines.append(f"   {(v['module'] or (v['module_deduit']+'*' if v['module_deduit'] else '') or v['etape'] or '?'):9} «{v['phase_originale'][:38]}» = {v['valeur_texte']}  {'' if v['fiabilite']=='élevée' else '['+v['fiabilite']+']'}")
(out / "liste.txt").write_text("\n".join(lines))
print(n, "lignes")
