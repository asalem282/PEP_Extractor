"""Contrôle humain des valeurs GWP-total (et de l'ancien « Réchauffement climatique », code GWP).

Une ligne par valeur : ce qui a été extrait, d'où cela vient, la décision humaine éventuelle et la valeur retenue.
Rien n'est recalculé ni déduit : un périmètre absent reste « Inconnu », la valeur extraite n'est jamais remplacée.
"""
from __future__ import annotations

from .store import GWP_CODES, value_key

PERIMETRE_INCONNU = "Inconnu"


def _etat(v: dict, decision: dict | None) -> str:
    if decision:
        if decision.get("etat") == "validée":
            return "validée"
        if decision.get("etat") == "erronée":
            return "corrigée" if decision.get("correction") else "erronée sans correction"
    if v.get("fiabilite") == "manquante":
        return "manquante"
    if v.get("fiabilite") != "élevée":
        return "à vérifier"
    return "non contrôlée"


def review_row(v: dict, decision: dict | None, doc: dict | None = None) -> dict:
    etat = _etat(v, decision)
    scope = (v.get("perimetre") or "").strip()
    raisons = []
    if etat == "erronée sans correction":
        raisons.append("signalée erronée, sans valeur corrigée")
    if v.get("fiabilite") == "manquante":
        raisons.append("cellule vide dans la fiche")
    elif v.get("fiabilite") != "élevée":
        raisons += v.get("alertes") or ["fiabilité « à vérifier »"]
    if not scope:
        raisons.append("périmètre non extrait")
    if not (v.get("unite") or "").strip():
        raisons.append("unité non extraite")
    if etat == "corrigée":
        retenue, origine = decision["correction"], "corrigée manuellement"
    elif etat == "erronée sans correction" or not v.get("valeur_texte"):
        retenue, origine = None, "aucune"
    else:
        retenue, origine = v["valeur_texte"], "extraite"
    module, deduit = v.get("module") or "", v.get("module_deduit") or ""
    return {
        "cle": value_key(v), "doc_id": (doc or {}).get("id"), "fichier": (doc or {}).get("filename", ""),
        "page": v.get("page"), "bbox": v.get("bbox"), "table_id": v.get("table_id"), "ligne": v.get("ligne"),
        "colonne": v.get("colonne"), "indicateur_original": v.get("indicateur_original", ""),
        "indicateur_code": v.get("indicateur_code", ""), "unite": v.get("unite", ""),
        "phase_originale": v.get("phase_originale", ""), "module": module, "module_deduit": deduit,
        "module_est_deduit": bool(deduit and not module),
        "phase": module or deduit or ("Total" if v.get("etape") == "Total" else v.get("etape", "")),
        "perimetre": scope or PERIMETRE_INCONNU, "perimetre_extrait": bool(scope),
        "valeur_extraite": v.get("valeur_texte", ""), "valeur_num": v.get("valeur_num"),
        "fiabilite": v.get("fiabilite", ""), "alertes": v.get("alertes", []), "source_lecture": v.get("source", ""),
        "etat": etat, "correction": (decision or {}).get("correction", "") if etat != "validée" else "",
        "date_decision": (decision or {}).get("date", ""), "valeur_retenue": retenue, "origine": origine,
        "raisons": raisons, "a_verifier": etat not in ("validée", "corrigée") and bool(raisons),
    }


def review_rows(res: dict | None, validations: dict | None, doc: dict | None = None) -> list[dict]:
    if not res:
        return []
    V = validations or {}
    return [review_row(v, V.get(value_key(v)), doc) for v in res.get("indicateurs", [])
            if v.get("indicateur_code") in GWP_CODES]


def orphan_validations(res: dict | None, validations: dict | None) -> list[str]:
    """Décisions dont la valeur n'existe plus à la même place dans le résultat courant (fiche retraitée)."""
    if not res:
        return sorted(validations or {})
    keys = {value_key(v) for v in res.get("indicateurs", []) + res.get("coefficients", [])}
    return sorted(k for k in (validations or {}) if k not in keys)
