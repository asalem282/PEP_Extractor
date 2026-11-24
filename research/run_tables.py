import sys, json, glob, os, collections, time
sys.path.insert(0, ".")
from pep_extractor.parsing import parse_pdf
from pep_extractor.tables import extract_tables
want = sys.argv[1] if len(sys.argv)>1 else ""
detail = len(sys.argv)>2
for f in sorted(glob.glob("corpus/pdfs/*.pdf")):
    if want not in f: continue
    t0=time.time(); d = parse_pdf(f, "data/cache"); res = extract_tables(d)
    env, coef, tabs = res["indicateurs"], res["coefficients"], res["tableaux"]
    kinds = collections.Counter((t["type"], t["lecteur"][:3]) for t in tabs)
    al = collections.Counter(a.split(" (")[0].split(" :")[0][:48] for v in env for a in v["alertes"])
    fia = collections.Counter(v["fiabilite"] for v in env); dl = collections.Counter(v["double_lecture"].split(" (")[0] for v in env)
    print(f"\n=== {os.path.basename(f)} [{time.time()-t0:.1f}s] tables={dict(kinds)} env={len(env)} {dict(fia)} coef={len(coef)} errs={d.get('_errors')}")
    print("   DL:", dict(dl)); print("   alerts:", dict(al))
    seen=set()
    for v in env:
        if v["indicateur_code"] in ("GWP-total","GWP"):
            k=(v["table_id"],v["ligne"])
            if k not in seen:
                seen.add(k); row=[x for x in env if (x["table_id"],x["ligne"])==k]
                print(f"   GWP p{v['page']} {v['table_id']} [{v['perimetre']}] «{v['indicateur_original'][:38]}» {v['unite']}: " + " | ".join(f"{(x['module'] or (x['module_deduit']+'*' if x['module_deduit'] else '') or x['etape'] or '??')}={x['valeur_texte']}" for x in row))
    if detail:
        for v in env:
            if v["fiabilite"]!="élevée" and "-q" not in sys.argv: print("   !", v["page"], v["table_id"], v["ligne"], v["colonne"], repr(v["indicateur_original"][:40]), v["valeur_texte"], v["alertes"])
        for t in tabs:
            if t["type"]=="environnement": print("    HEADS", t["table_id"], [h[:28] for h,r in zip(t["entetes"],t["roles"]) if r=="value"])
        for lab in sorted(set((v["page"], v["indicateur_original"]) for v in env if not v["indicateur_code"])): print("    UNREC", lab)
        for t in tabs: print("   ", t["table_id"], "p", t["page"], t["type"], t["lecteur"][:3], t["n_lignes"], "x", t["n_colonnes"], "|", t["titre"][:70])
