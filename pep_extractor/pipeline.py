"""Chaîne complète pour un PDF : lecture, interprétation, contrôles, bilan du document."""
from __future__ import annotations

import time
import traceback
from collections import Counter
from pathlib import Path

from .identify import detect_language, extract_characteristics, extract_identity
from .parsing import parse_pdf
from .tables import extract_tables

ENGINE_VERSION = "1.0"
GWP_CODES = ("GWP-total", "GWP")


def _warn(level: str, message: str, page=None, champ: str = "") -> dict:
    return {"niveau": level, "message": message, "page": page, "champ": champ}


def process_pdf(path: str | Path, cache_dir: str | Path | None = None, progress=None, fast: bool = False) -> dict:
    """Traite une fiche PEP. Ne lève jamais d'exception : les erreurs sont dans le résultat."""
    t0 = time.time()
    path = Path(path)
    res = {"fichier": path.name, "chemin": str(path), "version_moteur": ENGINE_VERSION, "statut": "erreur",
           "identite": [], "indicateurs": [], "coefficients": [], "caracteristiques": [], "tableaux": [],
           "avertissements": [], "stats": {}}
    try:
        doc = parse_pdf(path, cache_dir, progress, fast=fast)
    except Exception as e:
        res["avertissements"].append(_warn("erreur", f"Lecture du PDF impossible : {e}"))
        res["erreur"] = traceback.format_exc()[-1500:]
        return res
    res.update({"sha256": doc["sha256"], "n_pages": doc["n_pages"], "pages_ocr": doc["ocr_pages"], "mode": doc["mode"],
                "moteur_ocr": doc.get("moteur_ocr", ""),
                "pages": [{"no": p["no"], "largeur": p["width"], "hauteur": p["height"], "ocr": p["ocr"]} for p in doc["pages"]]})
    W = res["avertissements"]
    try:
        if progress:
            progress("Interprétation des tableaux")
        tb = extract_tables(doc)
        res["indicateurs"], res["coefficients"], res["tableaux"] = tb["indicateurs"], tb["coefficients"], tb["tableaux"]
        for w in tb["avertissements"]:
            W.append(_warn("alerte", f"Tableau {w['table_id']} : {w['message']}", w["page"]))
        for e in doc.get("_errors", []):
            W.append(_warn("erreur", e))
    except Exception as e:
        W.append(_warn("erreur", f"Interprétation des tableaux interrompue : {e}"))
        res["erreur"] = traceback.format_exc()[-1500:]
    try:
        if progress:
            progress("Identification et caractéristiques")
        res["langue"] = detect_language(doc)
        res["identite"] = extract_identity(doc)
        res["caracteristiques"] = extract_characteristics(doc)
    except Exception as e:
        W.append(_warn("erreur", f"Identification interrompue : {e}"))
        res["erreur"] = traceback.format_exc()[-1500:]

    ident = {f["champ"]: f for f in res["identite"]}
    env = res["indicateurs"]

    # ---- bilan : ce qui manque, ce qui est douteux
    for champ, lib in (("identifiant_pep", "Identifiant PEP"), ("nom_produit", "Nom du produit"),
                       ("fabricant", "Fabricant"), ("reference_commerciale", "Référence commerciale")):
        f = ident.get(champ)
        if not f or not f["valeur"]:
            W.append(_warn("alerte", f"{lib} non trouvé dans le document", champ=champ))
        elif f["fiabilite"] == "à vérifier":
            W.append(_warn("info", f"{lib} à vérifier : « {f['valeur'][:80]} » ({f['methode']})", f.get("page"), champ))
    if doc["ocr_pages"]:
        W.append(_warn("alerte", "Pages sans couche texte exploitable, lues par OCR (valeurs à vérifier) : "
                       + ", ".join(str(p) for p in doc["ocr_pages"])))
    for k, v in doc.get("ocr_info", {}).items():
        if "error" in v:
            W.append(_warn("erreur", f"Page {k} : {v['error']}", int(k)))
    if not env:
        W.append(_warn("erreur", "Aucun tableau d'indicateurs environnementaux n'a été reconnu dans ce document"))
    gwp = [v for v in env if v["indicateur_code"] in GWP_CODES and v["valeur_texte"]]
    if env and not gwp:
        W.append(_warn("alerte", "Indicateur de changement climatique (GWP-total) non identifié"))
    if gwp:
        have = set()
        for v in gwp:
            code = v["module"] or v["module_deduit"]
            if v["etape"] == "Total":
                have.add("Total")
            for fam in "ABCD":
                if code.startswith(fam):
                    have.add({"A": code if code in ("A4", "A5") else "A1-A3", "B": "B", "C": "C", "D": "D"}[fam])
        missing = [lab for key, lab in (("A1-A3", "A1-A3 (fabrication)"), ("A4", "A4 (distribution)"), ("A5", "A5 (installation)"),
                                        ("B", "B (utilisation)"), ("C", "C (fin de vie)"), ("D", "D (bénéfices et charges)"))
                   if key not in have]
        if missing:
            W.append(_warn("info", "GWP : phases non présentées dans cette fiche : " + ", ".join(missing)))
        if any(v["indicateur_code"] == "GWP" for v in gwp) and not any(v["indicateur_code"] == "GWP-total" for v in gwp):
            pass
    unrec = sorted({v["indicateur_original"] for v in env if not v["indicateur_code"] and v["indicateur_original"]})
    if unrec:
        W.append(_warn("info", f"{len(unrec)} intitulé(s) d'indicateur non rattaché(s) à un code normalisé (conservés tels quels) : "
                       + " | ".join(u[:60] for u in unrec[:6]) + (" …" if len(unrec) > 6 else "")))
    alert_count = Counter()
    for v in env + res["coefficients"]:
        if v["fiabilite"] == "à vérifier":
            for a in v["alertes"]:
                alert_count[a.split(" (")[0].split(" : «")[0][:90]] += 1
    for a, n in alert_count.most_common(12):
        W.append(_warn("alerte", f"{n} valeur(s) à vérifier : {a}"))
    n_missing = sum(1 for v in env if v["fiabilite"] == "manquante")
    if n_missing:
        W.append(_warn("info", f"{n_missing} cellule(s) vide(s) dans les tableaux d'indicateurs"))
    if not res["coefficients"]:
        W.append(_warn("info", "Aucun tableau de coefficients d'extrapolation / CPEF reconnu dans ce document"))
    if not res["caracteristiques"]:
        W.append(_warn("info", "Aucune caractéristique technique repérée"))

    n_check = sum(1 for v in env if v["fiabilite"] == "à vérifier")
    n_ok = sum(1 for v in env if v["fiabilite"] == "élevée")
    n_coef_check = sum(1 for v in res["coefficients"] if v["fiabilite"] == "à vérifier")
    res["stats"] = {
        "valeurs_indicateurs": len([v for v in env if v["valeur_texte"]]), "fiabilite_elevee": n_ok, "a_verifier": n_check,
        "manquantes": n_missing, "coefficients": len(res["coefficients"]), "coefficients_a_verifier": n_coef_check,
        "caracteristiques": len(res["caracteristiques"]), "tableaux": len(res["tableaux"]),
        "tableaux_environnement": sum(1 for t in res["tableaux"] if t["type"] == "environnement"),
        "gwp_valeurs": len(gwp), "erreurs": sum(1 for w in W if w["niveau"] == "erreur"),
        "alertes": sum(1 for w in W if w["niveau"] == "alerte"), "duree_s": round(time.time() - t0, 1),
    }
    if any(w["niveau"] == "erreur" for w in W):
        res["statut"] = "erreur" if not env else "à vérifier"
    elif n_check or n_coef_check or any(w["niveau"] == "alerte" for w in W):
        res["statut"] = "à vérifier"
    else:
        res["statut"] = "ok"
    return res
