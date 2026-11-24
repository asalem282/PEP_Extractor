"""Compare les résultats des modes (sortie de research/mesure_modes.py) à la référence vérifiée à la main.

Usage :
    .venv/bin/python research/mesure_gwp.py --reference research/verif/liste.txt \
        --resultats research/results/mesure_AAAA-MM-JJ

Écrit <resultats>/rapport.json et <resultats>/rapport.md (données dérivées du corpus : à garder hors de Git).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pep_extractor.evaluation import GWP_CODES, evaluate, parse_reference, restrict  # noqa: E402
from pep_extractor.review import review_rows  # noqa: E402


def load_mode(d: Path) -> dict:
    return {f.name[:-5]: json.loads(f.read_text("utf-8")) for f in sorted(d.glob("*.pdf.json"))}


def difficult_cases(results: dict) -> dict:
    """Repère dans les résultats les fiches qui présentent les difficultés suivies (sans jugement de justesse)."""
    out = {"ocr": [], "phases_regroupees": [], "gwp_sur_plusieurs_pages": [], "perimetre_non_extrait": []}
    for f, r in sorted(results.items()):
        g = [v for v in r.get("indicateurs", []) if v.get("indicateur_code") in GWP_CODES]
        if r.get("pages_ocr"):
            out["ocr"].append({"fichier": f, "pages": r["pages_ocr"]})
        grp = sorted({(v["page"], v["module"] or v["module_deduit"] + "*") for v in g
                      if "-" in (v["module"] or v["module_deduit"] or "")})
        if grp:
            out["phases_regroupees"].append({"fichier": f, "pages": sorted({p for p, _ in grp}),
                                             "regroupements": sorted({m for _, m in grp})})
        pages = sorted({v["page"] for v in g})
        if len(pages) > 1:
            out["gwp_sur_plusieurs_pages"].append({"fichier": f, "pages": pages})
        noscope = sorted({v["page"] for v in g if not (v.get("perimetre") or "").strip()})
        if noscope:
            out["perimetre_non_extrait"].append({"fichier": f, "pages": noscope})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference", required=True, type=Path)
    ap.add_argument("--resultats", required=True, type=Path)
    a = ap.parse_args()
    durees = json.loads((a.resultats / "durees.json").read_text("utf-8"))
    mesurees = {n for m in durees["modes"].values() for n in m["par_pdf_s"]}
    # la référence est limitée aux fiches traitées : un sous-ensemble du corpus ne compte pas les autres comme manquantes
    ref = restrict(parse_reference(a.reference.read_text("utf-8")), mesurees)
    rapport = {"reference": {"fichier": str(a.reference), "lignes": len(ref["lignes"]),
                             "valeurs": sum(len(l["valeurs"]) for l in ref["lignes"]),
                             "fiches": len({l["fichier"] for l in ref["lignes"]}), "doublons_ignores": ref["doublons"],
                             "fiches_hors_mesure": len(ref["fiches_exclues"])},
               "environnement": {k: durees[k] for k in ("moteur", "machine", "python", "n_pdf")}, "modes": {}}
    for mode, t in durees["modes"].items():
        res = load_mode(a.resultats / mode)
        ev = evaluate(ref, res)
        rows = [r for f, x in res.items() for r in review_rows(x, {})]
        per = list(t["par_pdf_s"].values())
        rapport["modes"][mode] = {
            "duree_totale_s": t["total_s"], "duree_mediane_s": round(statistics.median(per), 1),
            "duree_max_s": max(per), "pdf_le_plus_long": max(t["par_pdf_s"], key=t["par_pdf_s"].get),
            "mesure": ev["resume"],
            "liste_a_verifier": {"valeurs_gwp_extraites": len(rows), "a_verifier": sum(r["a_verifier"] for r in rows),
                                 "fiabilite_a_verifier": sum(r["fiabilite"] == "à vérifier" for r in rows),
                                 "perimetre_inconnu": sum(not r["perimetre_extrait"] for r in rows)},
            "ecarts": [d for d in ev["details"] if d["resultat"] != "correcte"],
            "hors_reference": ev["hors_reference"],
            "cas_difficiles": difficult_cases(res),
        }
    (a.resultats / "rapport.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=1), "utf-8")
    (a.resultats / "rapport.md").write_text(to_markdown(rapport), "utf-8")
    print(to_markdown(rapport))


def to_markdown(r: dict) -> str:
    modes = list(r["modes"])
    R = r["reference"]
    L = [f"# Mesure GWP – {R['valeurs']} valeurs de référence ({R['lignes']} lignes, {R['fiches']} fiches)", "",
         f"Moteur {r['environnement']['moteur']} · {r['environnement']['machine']} · Python {r['environnement']['python']}", "",
         "| Mesure | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]

    def row(label, fn):
        L.append(f"| {label} | " + " | ".join(str(fn(r["modes"][m])) for m in modes) + " |")
    n = R["valeurs"]
    row("Durée totale (s)", lambda m: m["duree_totale_s"])
    row("Durée médiane par PDF (s)", lambda m: m["duree_mediane_s"])
    row("Durée max (s)", lambda m: f"{m['duree_max_s']} ({m['pdf_le_plus_long']})")
    row(f"Valeur + phase : texte identique à la référence / {n}", lambda m: m["mesure"]["correctes"])
    row(f"Valeur + phase : même nombre (écarts de formatage inclus) / {n}", lambda m: m["mesure"]["correctes_numeriquement"])
    row("  dont écarts de formatage (espace, signe moins)", lambda m: m["mesure"]["ecarts_formatage"])
    row(f"Valeurs lues correctement / {n}", lambda m: m["mesure"]["valeurs_correctes"])
    row(f"Phases correctement associées / {n}", lambda m: m["mesure"]["phases_correctes"])
    row("Valeurs mal lues", lambda m: m["mesure"]["valeur_erronee"])
    row("Mauvaise phase", lambda m: m["mesure"]["phase_erronee"])
    row("Manquantes", lambda m: m["mesure"]["manquantes"])
    row("Corrections manuelles nécessaires", lambda m: m["mesure"]["corrections_necessaires"])
    row("Erreurs NON signalées « à vérifier »", lambda m: m["mesure"]["erreurs_non_signalees"])
    row(f"Valeurs de référence signalées « à vérifier » / {n}", lambda m: m["mesure"]["signalees_a_verifier"])
    row("Liste « À vérifier » (toutes valeurs GWP, avant décision)",
        lambda m: f"{m['liste_a_verifier']['a_verifier']} / {m['liste_a_verifier']['valeurs_gwp_extraites']}")
    row("  dont fiabilité « à vérifier »", lambda m: m["liste_a_verifier"]["fiabilite_a_verifier"])
    row("  dont périmètre inconnu", lambda m: m["liste_a_verifier"]["perimetre_inconnu"])
    row("Valeurs extraites hors référence (non comparables)", lambda m: m["mesure"]["hors_reference"])
    row("Fiches en erreur", lambda m: len(m["mesure"]["fiches_en_erreur"]))
    row("Écarts d'unité vs référence (non vérifiée)", lambda m: m["mesure"]["ecarts_unite"])
    row("Écarts de périmètre vs référence (non vérifiée)", lambda m: m["mesure"]["ecarts_perimetre"])
    row("Codes", lambda m: ", ".join(f"{k} {v}" for k, v in sorted(m["mesure"]["codes"].items())))
    for m in modes:
        e = r["modes"][m]["ecarts"]
        L += ["", f"## Écarts – mode {m} ({len(e)})"]
        L += [f"- {d['fichier']} p{d['page']} {d['table_id']} l{d['ligne']} {d['phase_attendue']} attendu {d['attendu']} → "
              f"{d['resultat']} : {d['obtenu']} {d['phase_obtenue'] or ''} [{d['fiabilite']}]" for d in e[:80]]
    c = r["modes"][modes[0]]["cas_difficiles"]
    L += ["", f"## Cas difficiles présents dans le corpus (d'après le mode {modes[0]})"]
    for k, items in c.items():
        L.append(f"- **{k}** ({len(items)}) : " + " ; ".join(f"{x['fichier']} p.{','.join(map(str, x['pages']))}"
                                                           + (f" {'/'.join(x['regroupements'])}" if 'regroupements' in x else "")
                                                           for x in items))
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
