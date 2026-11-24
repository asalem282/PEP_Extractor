import sys, json, glob, os
sys.path.insert(0, ".")
from pep_extractor.pipeline import process_pdf
os.makedirs("research/results", exist_ok=True)
want = sys.argv[1] if len(sys.argv) > 1 else ""
for f in sorted(glob.glob("corpus/pdfs/*.pdf")):
    if want not in f: continue
    r = process_pdf(f, "data/cache")
    json.dump(r, open(f"research/results/{os.path.basename(f)[:-4]}.json", "w"), ensure_ascii=False, indent=1)
    idt = {x["champ"]: x["valeur"] for x in r["identite"]}
    print(f"\n=== {r['fichier']} [{r['statut']}] {r['stats']}")
    for k in ("identifiant_pep","fabricant","marque","nom_produit","produit_de_reference","reference_commerciale","nombre_references_couvertes","date_edition","duree_validite","regles_pcr","regles_psr","habilitation_verificateur","logiciel_base_de_donnees","unite_fonctionnelle"):
        print(f"   {k:28s}: {idt.get(k,'—')[:110]}")
    if "-c" in sys.argv:
        for c in r["caracteristiques"][:40]: print("   CAR", c["page"], c["categorie"], "|", c["intitule_original"][:50], "|", c["valeur_texte"], c["unite"], "|", c["fiabilite"])
    if "-w" in sys.argv:
        for w in r["avertissements"]: print("   W", w["niveau"], w["message"][:160])
