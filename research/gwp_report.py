import sys, glob, os
sys.path.insert(0, ".")
from pep_extractor.pipeline import process_pdf
want = sys.argv[1] if len(sys.argv) > 1 else ""
for f in sorted(glob.glob("corpus/pdfs/*.pdf")):
    if want not in f: continue
    r = process_pdf(f, "data/cache")
    env = r["indicateurs"]
    print(f"\n=== {r['fichier']} [{r['statut']}] ocr={r.get('pages_ocr')} env={len(env)} verif={r['stats'].get('a_verifier')}")
    g = {}
    for v in env:
        if v["indicateur_code"] in ("GWP-total", "GWP"): g.setdefault((v["page"], v["table_id"], v["ligne"]), []).append(v)
    if not g: print("   !!! AUCUN GWP")
    for (pg, tid, li), vs in g.items():
        v0 = vs[0]
        print(f"   p{pg} {tid} [{v0['perimetre'] or '-'}] «{v0['indicateur_original'][:45]}» u=«{v0['unite']}» {v0['lecteur'][:3]}")
        print("      " + " | ".join(f"{(x['module'] or (x['module_deduit']+'*' if x['module_deduit'] else '') or x['etape'] or '??')}={x['valeur_texte'] or '∅'}{'' if x['fiabilite']=='élevée' else '!'}" for x in vs))
        al = sorted({a[:70] for x in vs for a in x["alertes"]})
        if al: print("      alertes:", al)
        if "-h" in sys.argv: print("      heads:", [x["phase_originale"][:30] for x in vs])
