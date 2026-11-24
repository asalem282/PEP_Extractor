"""Mesure de l'extraction GWP face à une référence vérifiée à la main.

La référence est le fichier texte produit par `research/verif_gwp.py` (une ligne GWP par bloc « ## », puis une ligne
par valeur : étiquette de phase, intitulé de phase tel qu'écrit dans le PDF, valeur telle qu'écrite). Elle reste
locale (données du corpus de test) et n'est jamais modifiée ici.

Pour chaque valeur de référence, le résultat est l'un de :
- « correcte »        : même valeur ET même phase (intitulé + étiquette, regroupements compris) ;
- « phase_erronee »   : la valeur est lue, mais rattachée à une autre phase ou à un autre regroupement ;
- « valeur_erronee »  : la phase est trouvée, mais la valeur lue diffère ;
- « manquante »       : ni la valeur ni la phase ne sont retrouvées dans la ligne extraite.
Les valeurs extraites sans équivalent dans la référence sont comptées à part (« hors_reference ») :
elles ne peuvent être jugées ni justes ni fausses.
L'unité et le périmètre de la référence n'ont pas été vérifiés à la main : leurs écarts sont rapportés, pas comptés
comme erreurs.
"""
from __future__ import annotations

import re
from collections import Counter

GWP_CODES = ("GWP-total", "GWP")
_HEAD = re.compile(r"^## (\d+) (.+?) p(\d+) (\S+) l(\d+) \[(.*?)\] unité=(.*?) \| (.*)$")
_VAL = re.compile(r"^   (\S+)\s+«(.*)» = (.*?)(?:  \[(.+)\])?\s*$")


def phase_tag(v: dict) -> str:
    """Étiquette de phase au format de la référence : module écrit, sinon module déduit suivi de « * »."""
    return v.get("module") or ((v.get("module_deduit") or "") + "*" if v.get("module_deduit") else "") or v.get("etape") or "?"


def parse_reference(text: str) -> dict:
    lignes, seen, doublons = [], set(), 0
    cur = None
    for raw in text.splitlines():
        m = _HEAD.match(raw)
        if m:
            cur = {"n": int(m[1]), "fichier": m[2], "page": int(m[3]), "table_id": m[4], "ligne": int(m[5]),
                   "indicateur_original": m[6], "unite": m[7], "perimetre": m[8], "valeurs": []}
            key = (cur["fichier"], cur["page"], cur["table_id"], cur["ligne"])
            if key in seen:  # même fiche importée deux fois dans la base : une seule référence
                doublons += 1
                cur = None
            else:
                seen.add(key)
                lignes.append(cur)
            continue
        m = _VAL.match(raw)
        if m and cur is not None:
            cur["valeurs"].append({"tag": m[1], "phase": m[2], "valeur": m[3].strip(), "fiabilite": m[4] or "élevée"})
    return {"lignes": lignes, "doublons": doublons}


def _num(text) -> float | None:
    """Nombre écrit, sans tenir compte des espaces ni du signe moins typographique (« - 3,33E+00 » = « -3,33E+00 »)."""
    if not text:
        return None
    t = str(text).replace("\u2212", "-").replace("\u2013", "-").replace(" ", "").replace("\u00a0", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def restrict(reference: dict, files: set) -> dict:
    """Référence limitée aux fiches effectivement mesurées (sous-ensemble du corpus). Les fiches écartées sont listées."""
    return {"lignes": [l for l in reference["lignes"] if l["fichier"] in files], "doublons": reference.get("doublons", 0),
            "fiches_exclues": sorted({l["fichier"] for l in reference["lignes"]} - set(files))}


def _phase_key(v: dict) -> tuple:
    return phase_tag(v), (v.get("phase_originale") or "")[:38]


def _best_line(rl: dict, groups: dict) -> tuple | None:
    """Ligne extraite qui correspond le mieux à la ligne de référence (même page de préférence)."""
    want = Counter((x["tag"], x["phase"], x["valeur"]) for x in rl["valeurs"])
    best, best_score = None, (0, 0, 0)
    for key, vals in groups.items():
        have = Counter(_phase_key(v) + (v.get("valeur_texte", ""),) for v in vals)
        texts = Counter(x["valeur"] for x in rl["valeurs"]) & Counter(v.get("valeur_texte", "") for v in vals)
        score = (sum((want & have).values()) + sum(texts.values()), int(key[0] == rl["page"]),
                 int(key == (rl["page"], rl["table_id"], rl["ligne"])))
        if score[0] and score > best_score:
            best, best_score = key, score
    return best


def evaluate(reference: dict, results: dict) -> dict:
    """reference : sortie de parse_reference ; results : {nom_du_pdf: résultat de process_pdf}."""
    details, used_lines = [], {}
    ref_files = {l["fichier"] for l in reference["lignes"]}
    groups_by_file = {}
    for f, res in results.items():
        g = {}
        for v in (res or {}).get("indicateurs", []):
            if v.get("indicateur_code") in GWP_CODES:
                g.setdefault((v.get("page"), v.get("table_id"), v.get("ligne")), []).append(v)
        groups_by_file[f] = g
    ecarts = Counter()
    for rl in reference["lignes"]:
        groups = groups_by_file.get(rl["fichier"], {})
        key = _best_line(rl, {k: g for k, g in groups.items() if k not in used_lines.get(rl["fichier"], set())})
        ext = list(groups.get(key, [])) if key else []
        if key:
            used_lines.setdefault(rl["fichier"], set()).add(key)
        if ext:
            v0 = ext[0]
            if (v0.get("unite") or "") != rl["unite"]:
                ecarts["unite"] += len(rl["valeurs"])
            if (v0.get("perimetre") or "") != rl["perimetre"]:
                ecarts["perimetre"] += len(rl["valeurs"])
            if (v0.get("indicateur_original") or "")[:40] != rl["indicateur_original"]:
                ecarts["intitule"] += len(rl["valeurs"])
        pending = list(enumerate(rl["valeurs"]))
        free = list(ext)
        out = {}

        def take(pred, verdict):
            for i, x in list(pending):
                for v in free:
                    if pred(x, v):
                        out[i] = (verdict, v)
                        free.remove(v)
                        pending.remove((i, x))
                        break

        take(lambda x, v: _phase_key(v) == (x["tag"], x["phase"]) and v.get("valeur_texte") == x["valeur"], "correcte")
        take(lambda x, v: _phase_key(v) == (x["tag"], x["phase"]), "valeur_erronee")
        take(lambda x, v: v.get("valeur_texte") == x["valeur"], "phase_erronee")
        for i, x in pending:
            out[i] = ("manquante", None)
        for i, x in enumerate(rl["valeurs"]):
            verdict, v = out[i]
            details.append({"fichier": rl["fichier"], "page": rl["page"], "table_id": rl["table_id"], "ligne": rl["ligne"],
                            "phase_attendue": f"{x['tag']} «{x['phase']}»", "attendu": x["valeur"], "resultat": verdict,
                            "obtenu": v.get("valeur_texte") if v else None,
                            "phase_obtenue": f"{phase_tag(v)} «{(v.get('phase_originale') or '')[:38]}»" if v else None,
                            "fiabilite": v.get("fiabilite") if v else None, "code": v.get("indicateur_code") if v else None,
                            "page_obtenue": v.get("page") if v else None})
    hors = []
    for f, groups in groups_by_file.items():
        if f not in ref_files:
            continue
        for key, vals in groups.items():
            if key not in used_lines.get(f, set()):
                hors += [(f, key, v.get("valeur_texte")) for v in vals]
    n = len(details)
    cnt = Counter(d["resultat"] for d in details)
    found = [d for d in details if d["resultat"] != "manquante"]
    erreurs = [d for d in details if d["resultat"] in ("valeur_erronee", "phase_erronee")]
    formatage = [d for d in details if d["resultat"] == "valeur_erronee" and _num(d["attendu"]) is not None
                 and _num(d["attendu"]) == _num(d["obtenu"])]
    for d in formatage:
        d["ecart_de_formatage"] = True
    resume = {
        "n_reference": n, "n_lignes_reference": len(reference["lignes"]), "doublons_reference": reference.get("doublons", 0),
        "correctes": cnt["correcte"], "ecarts_formatage": len(formatage),
        "correctes_numeriquement": cnt["correcte"] + len(formatage), "valeurs_correctes": cnt["correcte"] + cnt["phase_erronee"],
        "phases_correctes": cnt["correcte"] + cnt["valeur_erronee"],
        "valeur_erronee": cnt["valeur_erronee"], "phase_erronee": cnt["phase_erronee"], "manquantes": cnt["manquante"],
        "corrections_necessaires": cnt["valeur_erronee"] + cnt["phase_erronee"] + cnt["manquante"],
        "signalees_a_verifier": sum(1 for d in found if d["fiabilite"] != "élevée"),
        "erreurs_non_signalees": sum(1 for d in erreurs if d["fiabilite"] == "élevée"),
        "hors_reference": len(hors), "codes": dict(Counter(d["code"] for d in found)),
        "ecarts_unite": ecarts["unite"], "ecarts_perimetre": ecarts["perimetre"], "ecarts_intitule": ecarts["intitule"],
        "fiches_en_erreur": sorted(f for f, r in results.items() if (r or {}).get("statut") == "erreur" and f in ref_files),
        "fiches_sans_reference": sorted(f for f in results if f not in ref_files),
    }
    return {"resume": resume, "details": details, "hors_reference": hors}
