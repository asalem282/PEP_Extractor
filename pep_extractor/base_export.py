"""Feuille « base » de l'export : une ligne par fiche PEP, 24 colonnes du modèle client.

Règles (confirmées par le métier) :
- une ligne par fiche (PEP / produit de référence) ; aucun coefficient d'extrapolation appliqué, aucune ligne
  pour les références couvertes dont les valeurs devraient être extrapolées ;
- colonnes DATA_* alimentées uniquement par le GWP-total (l'ancien indicateur GWP reste à part) ;
- valeurs par unité déclarée du produit ; jamais de conversion depuis l'unité fonctionnelle ;
- valeur regroupée écrite dans le PDF utilisée telle quelle ; sinon somme des sous-phases seulement si elles
  couvrent toute la catégorie, sans recouvrement, et sont toutes exportables ; DATA_USE = B6 si seul B6 est fourni ;
- DATA_TOTAL = somme des cinq phases A1-A3, A4, A5, B1-B7, C1-C4 (sans D), vide si l'une manque ;
- valeur « à vérifier » ou « erronée sans correction » : cellule vide et avertissement ; correction validée : la
  valeur corrigée est retenue (l'original reste dans Controle_GWP) ;
- métadonnées recopiées seulement si leur sens est clair et qu'elles sont lues sous un libellé explicite du PDF ;
  aucun identifiant, code, pays, statut ou date n'est inventé ni calculé.
"""
from __future__ import annotations

import math
import re

from .review import review_rows
from .semantics import norm, parse_number
from .store import value_key

BASE_COLUMNS = ["PROD_BRAND", "PROD_MANUFACTURER_PRODUCT_NUMBER", "PROD_EAN", "PROD_UPC", "LOCAL_PRODUCT_DESCRIPTION",
                "PEP_IND", "PEP_OPERATOR", "PEP_VERSION", "PEP_COUNTRY_OF_VALIDITY", "PEP_UF", "PEP_LIFE_SPAN", "PEP_UFUD",
                "PEP_DATE_CREA", "PEP_DATE_VALIDITY", "DATA_TOTAL", "DATA_PRODUCTION", "DATA_TRANSPORT", "DATA_INSTALLATION",
                "DATA_USE", "DATA_END_OF_LIFE", "DATA_BENEFITS", "PEP_VERIFIED", "MODIFIED_BY_REXEL", "PROVIDED_BY_REXEL"]

# colonne -> (code regroupé, sous-modules de la catégorie)
PHASES = [("DATA_PRODUCTION", "A1-A3", ("A1", "A2", "A3")), ("DATA_TRANSPORT", "A4", ("A4",)),
          ("DATA_INSTALLATION", "A5", ("A5",)), ("DATA_USE", "B1-B7", tuple(f"B{i}" for i in range(1, 8))),
          ("DATA_END_OF_LIFE", "C1-C4", ("C1", "C2", "C3", "C4")), ("DATA_BENEFITS", "D", ("D",))]
PEP_IND = "IND19"  # règle métier : valeur fixe du modèle client
DATA_FORMAT = "0.00E+00"  # affichage scientifique (1,23E+04 en Excel français), valeur numérique complète
TOTAL_PARTS = ("DATA_PRODUCTION", "DATA_TRANSPORT", "DATA_INSTALLATION", "DATA_USE", "DATA_END_OF_LIFE")
DU, UF = "unité déclarée / produit", "unité fonctionnelle"
EMPTY_REASONS = {
    "PROD_EAN": "aucun code EAN dans les données extraites du PDF",
    "PROD_UPC": "aucun code UPC dans les données extraites du PDF",
    "PEP_OPERATOR": "code d'opérateur attendu non établi (seul le nom du programme figure dans le PDF)",
    "PEP_COUNTRY_OF_VALIDITY": "pays de validité non extrait du PDF",
    "PEP_UFUD": "rapport unité déclarée / unité fonctionnelle non extrait (jamais calculé)",
    "PEP_DATE_VALIDITY": "aucune date de fin explicite extraite (non calculée depuis la durée de validité)",
    "PEP_VERIFIED": "statut de vérification externe non lisible de façon fiable dans les données extraites",
    "MODIFIED_BY_REXEL": "signification et source non établies",
    "PROVIDED_BY_REXEL": "signification et source non établies",
}
_MONTHS = {"jan": 1, "janv": 1, "janvier": 1, "january": 1, "feb": 2, "fev": 2, "fevr": 2, "fevrier": 2, "february": 2,
           "mar": 3, "mars": 3, "march": 3, "apr": 4, "avr": 4, "avril": 4, "april": 4, "may": 5, "mai": 5, "jun": 6, "juin": 6,
           "june": 6, "jul": 7, "juil": 7, "juillet": 7, "july": 7, "aug": 8, "aou": 8, "aout": 8, "august": 8, "sep": 9,
           "sept": 9, "septembre": 9, "september": 9, "oct": 10, "octobre": 10, "october": 10, "nov": 11, "novembre": 11,
           "november": 11, "dec": 12, "decembre": 12, "december": 12}


def _expand(code: str) -> frozenset | None:
    """Sous-modules couverts par un code de module (« A1-A3 », « B3-B5,B7 », « D ») ; None si le code est à cheval
    sur plusieurs lettres (« A-C », « A1-C4 ») ou n'est pas un code de module."""
    out = set()
    for tok in (t.strip() for t in (code or "").replace(" ", "").split(",")):
        if tok == "D":
            out.add("D")
            continue
        m = re.fullmatch(r"([A-C])(\d)(?:-([A-C])(\d))?", tok)
        if not m or (m[3] and m[3] != m[1]):
            return None
        lo, hi = int(m[2]), int(m[4] or m[2])
        if hi < lo:
            return None
        out |= {f"{m[1]}{i}" for i in range(lo, hi + 1)}
    return frozenset(out) or None


def _unit_ok(u: str) -> bool:
    t = re.sub(r"[\s.\-_]", "", (u or "").lower().replace("₂", "2"))
    return t.startswith("kgco2eq") or t in ("kgco2e", "kgéqco2", "kgeqco2")


def _module(v: dict) -> tuple[str, bool]:
    if v.get("module"):
        return v["module"], False
    return (v.get("module_deduit") or ""), bool(v.get("module_deduit"))


def _fmt(x: float) -> str:
    return f"{x:.6g}"


def _date(raw: str) -> str | None:
    """Mois et année de la date d'édition (MM/AAAA), uniquement pour des formats sans ambiguïté."""
    s = (raw or "").strip()
    m = re.fullmatch(r"(\d{1,2})\s*[-/.]\s*(\d{4})", s)
    if m and 1 <= int(m[1]) <= 12:
        return f"{int(m[1]):02d}/{m[2]}"
    m = re.fullmatch(r"([A-Za-zéûÉÛ]+)\.?\s+(\d{4})", s)
    if m and norm(m[1]).rstrip(".") in _MONTHS:
        return f"{_MONTHS[norm(m[1]).rstrip('.')]:02d}/{m[2]}"
    return None  # jour/mois/année : ordre jour-mois non garanti, non converti


# « Product Category: », « Référence : »… : la valeur lue contient le libellé d'un autre champ
_OTHER_LABEL = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’ ]{2,40}\s?:\s")


def _explicit(f: dict | None) -> bool:
    """Valeur lue sous un libellé explicite du PDF (ou dans l'identifiant du PEP), pas par une heuristique."""
    m = (f or {}).get("methode", "")
    return bool(f and f.get("valeur")) and (m.startswith("libellé") or m.startswith("lu dans l'identifiant"))


def base_row(res: dict, validations: dict | None = None) -> tuple[list, list[dict], list[str]]:
    """Ligne de la feuille base pour une fiche, décisions (pour Controle_GWP) et avertissements."""
    V = validations or {}
    row = {c: None for c in BASE_COLUMNS}
    decisions: list[dict] = []
    warnings: list[str] = []

    def decide(col, val, motif, src: list | None = None, **extra):
        d = {"colonne_base": col, "valeur_base": val, "motif": motif, "cles": [value_key(v) for v in (src or [])]}
        if src and len(src) == 1:
            v = src[0]
            d.update(page=v.get("page"), table_id=v.get("table_id"), ligne=v.get("ligne"), valeur_extraite=v.get("valeur_texte"))
        d.update(extra)
        decisions.append(d)

    # ------------------------------------------------------------------ métadonnées
    ident = {f["champ"]: f for f in res.get("identite", [])}

    def meta(col, champ, label, single_field=False):
        f = ident.get(champ)
        if single_field and _explicit(f) and _OTHER_LABEL.search(f["valeur"]):
            decide(col, None, f"{label} mêlé à un autre libellé du PDF : « {f['valeur'][:80]} » (non recopié)",
                   page=f.get("page"), valeur_extraite=f["valeur"])
        elif _explicit(f):
            row[col] = f["valeur"]
            decide(col, f["valeur"], f"{label} lu dans le PDF ({f.get('methode', '')}), fiabilité {f.get('fiabilite')}",
                   page=f.get("page"), valeur_extraite=f["valeur"])
        elif f and f.get("valeur"):
            decide(col, None, f"valeur supposée non recopiée : « {f['valeur'][:80]} » ({f.get('methode', '')})",
                   page=f.get("page"), valeur_extraite=f["valeur"])
        else:
            decide(col, None, f"{label} non trouvé dans le PDF")

    # marque : celle indiquée explicitement dans le PEP si elle est distincte du fabricant ; sinon le fabricant
    mq, fab = ident.get("marque"), ident.get("fabricant")
    if _explicit(mq) and mq["valeur"] != (fab or {}).get("valeur"):
        row["PROD_BRAND"] = mq["valeur"]
        decide("PROD_BRAND", mq["valeur"], f"marque indiquée dans le PEP ({mq.get('methode', '')})",
               page=mq.get("page"), valeur_extraite=mq["valeur"])
    elif fab and fab.get("valeur"):
        row["PROD_BRAND"] = fab["valeur"]
        decide("PROD_BRAND", fab["valeur"], f"pas de marque distincte indiquée dans le PEP : fabricant repris "
               f"({fab.get('methode', '')}, fiabilité {fab.get('fiabilite')})", page=fab.get("page"), valeur_extraite=fab["valeur"])
    else:
        decide("PROD_BRAND", None, "ni marque ni fabricant trouvés dans le PDF")
    row["PEP_IND"] = PEP_IND
    decide("PEP_IND", PEP_IND, "valeur fixe du modèle client (indice 19)")
    ref = ident.get("reference_commerciale")
    if _explicit(ref) and re.search(r"[,;]", ref["valeur"]):
        decide("PROD_MANUFACTURER_PRODUCT_NUMBER", None, "plusieurs références dans le même champ : non recopiées",
               valeur_extraite=ref["valeur"])
    else:
        meta("PROD_MANUFACTURER_PRODUCT_NUMBER", "reference_commerciale", "référence commerciale", single_field=True)
    meta("LOCAL_PRODUCT_DESCRIPTION", "produit_de_reference", "désignation du produit de référence", single_field=True)
    meta("PEP_VERSION", "version_pep", "version du document PEP")
    meta("PEP_UF", "unite_fonctionnelle", "unité fonctionnelle")
    de = ident.get("date_edition")
    if de and de.get("valeur") and de.get("fiabilite") == "élevée" and _date(de["valeur"]):
        row["PEP_DATE_CREA"] = _date(de["valeur"])
        decide("PEP_DATE_CREA", row["PEP_DATE_CREA"], f"date d'édition « {de['valeur']} » mise au format MM/AAAA",
               page=de.get("page"), valeur_extraite=de["valeur"])
    else:
        decide("PEP_DATE_CREA", None, f"date d'édition absente ou au format ambigu : « {(de or {}).get('valeur', '')} »",
               valeur_extraite=(de or {}).get("valeur"))
    life = {c["valeur_texte"] for c in res.get("caracteristiques", []) if c.get("categorie") == "durée de vie"
            and re.search(r"r[ée]f[ée]rence|reference", c.get("intitule_original", ""), re.I)
            and re.fullmatch(r"(ans?|years?)", (c.get("unite") or "").strip().lower())}
    if len(life) == 1:
        row["PEP_LIFE_SPAN"] = next(iter(life))
        decide("PEP_LIFE_SPAN", row["PEP_LIFE_SPAN"], "durée de vie de référence (années) écrite dans le PDF")
    else:
        decide("PEP_LIFE_SPAN", None, "durée de vie de référence non trouvée" if not life
               else f"plusieurs durées de vie de référence : {', '.join(sorted(life))}")
    for col, why in EMPTY_REASONS.items():
        decide(col, None, why)

    # ------------------------------------------------------------------ GWP-total : choix des lignes
    allv = res.get("indicateurs", [])
    old = [v for v in allv if v.get("indicateur_code") == "GWP" and v.get("valeur_texte")]
    gwp = [v for v in allv if v.get("indicateur_code") == "GWP-total" and v.get("valeur_texte")]
    data_cols = [c for c, _, _ in PHASES] + ["DATA_TOTAL"]
    if res.get("statut") == "erreur" and not gwp:
        for c in data_cols:
            decide(c, None, "fiche en erreur : aucune valeur lue")
        return [row[c] for c in BASE_COLUMNS], decisions, warnings
    if not gwp:
        why = ("seul l'ancien indicateur GWP (« Réchauffement climatique ») est présent : il n'alimente pas base"
               if old else "aucune valeur GWP-total trouvée")
        for c in data_cols:
            decide(c, None, why)
        return [row[c] for c in BASE_COLUMNS], decisions, warnings
    lines: dict = {}
    for v in gwp:
        lines.setdefault((v.get("page"), v.get("table_id"), v.get("ligne")), []).append(v)
    by_scope = {"du": [], "uf": [], "inconnu": []}
    for k, vs in lines.items():
        p = (vs[0].get("perimetre") or "").strip()
        by_scope["du" if p == DU else "uf" if p == UF else "inconnu"].append(k)
    if by_scope["du"]:
        chosen, scope_note = by_scope["du"], "ligne(s) par unité déclarée / produit"
    elif by_scope["inconnu"] and not by_scope["uf"]:
        chosen, scope_note = by_scope["inconnu"], "périmètre non précisé dans le PDF (seule ligne GWP-total disponible)"
    else:
        why = ("valeurs GWP-total par unité fonctionnelle uniquement : pas de conversion vers l'unité déclarée"
               if not by_scope["inconnu"] else "périmètres mélangés (unité fonctionnelle et non précisé) : ligne du produit non identifiable")
        for c in data_cols:
            decide(c, None, why)
        warnings.append(why)
        return [row[c] for c in BASE_COLUMNS], decisions, warnings
    used = [v for k in chosen for v in lines[k]]
    if old:
        decide("DATA_TOTAL", None, f"{len(old)} valeur(s) de l'ancien indicateur GWP ignorée(s) (non utilisées dans base)")
    reviews = {r["cle"]: r for r in review_rows({"indicateurs": used}, V)}

    def exportable(v) -> tuple[float | None, str]:
        r = reviews[value_key(v)]
        if not _unit_ok(v.get("unite")):
            return None, f"unité « {v.get('unite') or '—'} » non reconnue comme kg CO2 éq."
        if r["etat"] == "corrigée":
            num = parse_number(r["correction"])["num"]
            return (num, "corrigée manuellement") if num is not None else (None, f"correction non numérique « {r['correction']} »")
        if r["a_verifier"] or r["valeur_retenue"] is None:
            return None, f"valeur {r['etat']} ({', '.join(r['raisons'][:2])})"
        return v.get("valeur_num"), "validée" if r["etat"] == "validée" else "fiabilité élevée"

    # regroupement des valeurs par code de module ; un même code avec deux valeurs différentes est ambigu
    by_code: dict = {}
    for v in used:
        code, _ = _module(v)
        if code:
            by_code.setdefault(code, []).append(v)

    def pick(code):
        vs = by_code.get(code, [])
        texts = {v["valeur_texte"] for v in vs}
        return (vs[0] if len(texts) == 1 else None), len(texts) > 1

    pdf_totals = [v for v in used if v.get("etape") == "Total" and not v.get("module")] + \
                 [v for c, vs in by_code.items() if _expand(c) is None for v in vs]
    for col, group, subs in PHASES:
        universe = frozenset(subs)
        v, conflict = pick(group)
        if conflict:
            decide(col, None, f"plusieurs valeurs {group} différentes pour le produit ({scope_note})", by_code[group])
            warnings.append(f"{col} : plusieurs valeurs {group} différentes")
            continue
        if v is not None:
            num, how = exportable(v)
            ded = " ; module déduit du nom d'étape" if _module(v)[1] else ""
            if num is None:
                decide(col, None, f"{group} {how}{ded}", [v], correction=reviews[value_key(v)]["correction"])
                warnings.append(f"{col} laissé vide : {group} {how}")
            else:
                row[col] = num
                decide(col, num, f"{group} écrit dans le PDF ({how}{ded} ; {scope_note})", [v],
                       correction=reviews[value_key(v)]["correction"])
            continue
        parts = {c: vs for c, vs in by_code.items() if (s := _expand(c)) is not None and s < universe}
        if not parts:
            decide(col, None, f"{group} absent du PDF")
            continue
        sets = {c: _expand(c) for c in parts}
        conflicts = [c for c in parts if len({v["valeur_texte"] for v in parts[c]}) > 1]
        codes = sorted(parts, key=lambda c: sorted(sets[c]))
        overlap = any(sets[a] & sets[b] for i, a in enumerate(codes) for b in codes[i + 1:])
        cover = frozenset().union(*sets.values())
        if conflicts or overlap:
            decide(col, None, f"sous-phases ambiguës ({', '.join(codes)}) : recouvrement ou valeurs différentes",
                   [v for c in codes for v in parts[c]])
            warnings.append(f"{col} laissé vide : sous-phases ambiguës")
            continue
        if cover != universe:
            if col == "DATA_USE" and codes == ["B6"]:
                v = parts["B6"][0]
                num, how = exportable(v)
                if num is None:
                    decide(col, None, f"seul B6 fourni, {how}", [v])
                    warnings.append(f"{col} laissé vide : B6 {how}")
                else:
                    row[col] = num
                    decide(col, num, f"seul B6 est fourni : B6 utilisé ({how} ; {scope_note})", [v])
                continue
            missing = sorted(universe - cover)
            decide(col, None, f"sous-phases incomplètes : {', '.join(codes)} présentes, {', '.join(missing)} absentes",
                   [v for c in codes for v in parts[c]])
            warnings.append(f"{col} laissé vide : sous-phases incomplètes")
            continue
        vals = [parts[c][0] for c in codes]
        nums = [exportable(v) for v in vals]
        units = {re.sub(r"\s", "", (v.get("unite") or "").lower()) for v in vals}
        if any(n is None for n, _ in nums) or len(units) > 1:
            why = "unités différentes" if len(units) > 1 else "; ".join(f"{c} {h}" for c, (n, h) in zip(codes, nums) if n is None)
            decide(col, None, f"somme impossible ({why})", vals)
            warnings.append(f"{col} laissé vide : {why}")
            continue
        total = math.fsum(n for n, _ in nums)
        row[col] = total
        decide(col, total, f"somme de {' + '.join(codes)} (toutes les sous-phases présentes, aucun regroupement écrit ; {scope_note})", vals)

    missing = [c for c in TOTAL_PARTS if row[c] is None]
    written = "; ".join(f"« {v['valeur_texte']} » ({v.get('phase_originale') or v.get('module') or 'total'}, p. {v.get('page')})"
                        for v in pdf_totals)
    info = f" Total écrit dans le PDF, pour information : {written}." if written else ""
    if missing:
        decide("DATA_TOTAL", None, f"total non calculé : {', '.join(missing)} vide(s).{info}")
    else:
        row["DATA_TOTAL"] = math.fsum(row[c] for c in TOTAL_PARTS)
        decide("DATA_TOTAL", row["DATA_TOTAL"], f"somme des cinq phases sans D = {_fmt(row['DATA_TOTAL'])}.{info}")
    return [row[c] for c in BASE_COLUMNS], decisions, warnings
