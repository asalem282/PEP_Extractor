"""Connaissance métier PEP : indicateurs, phases du cycle de vie, unités, nombres.

Rien ici ne modifie les valeurs : on ajoute seulement des codes normalisés À CÔTÉ des
intitulés originaux, pour pouvoir comparer des fiches de fabricants différents.
"""
from __future__ import annotations

import re
import unicodedata

# ----------------------------------------------------------------------------- texte


def norm(s: str) -> str:
    """Minuscules, sans accents, tirets et espaces unifiés (pour la comparaison seulement)."""
    if not s:
        return ""
    s = s.replace("ﬁ", "fi").replace("ﬂ", "fl").replace("œ", "oe").replace("’", "'")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[‐‑‒–—−]", "-", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def squash(s: str) -> str:
    """Forme sans aucun espace, pour comparer deux lectures d'une même valeur."""
    return re.sub(r"\s+", "", (s or "").replace("−", "-").replace("–", "-"))


# ----------------------------------------------------------------------------- nombres

_SCI = re.compile(r"^([-+]?)\s*(\d+(?:[.,]\d+)?)\s*[eE]\s*([-+]?)\s*(\d+)$")
_SCI10 = re.compile(r"^([-+]?)\s*(\d+(?:[.,]\d+)?)\s*[x×*.·]\s*10\s*\^?\s*([-+]?)\s*(\d+)$")
_DEC = re.compile(r"^([-+]?)\s*(\d+(?:[.,]\d+)?)$")
_THOUSANDS = re.compile(r"^[-+]?\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?$")
NUM_IN_TEXT = re.compile(r"[-+−–]?\s?\d+(?:[.,]\s?\d+)?(?:\s?[eE]\s?[-+−–]?\s?\d+)?")
FOOTNOTE_MARK = re.compile(r"\s*(\(\*+\)|\*+|\(\d\)|[¹²³])\s*$")


def parse_number(text: str) -> dict:
    """Interprète une cellule comme un nombre SANS jamais l'arrondir ni la corriger.

    Renvoie {'num': float|None, 'kind': ..., 'notes': [...]}.
    kind : 'number' | 'empty' | 'na' | 'percent' | 'text' | 'inequality'
    """
    raw = (text or "").strip()
    notes: list[str] = []
    if raw == "":
        return {"num": None, "kind": "empty", "notes": notes}
    t = raw.replace("−", "-").replace("–", "-").replace("—", "-").replace(" ", " ").replace(" ", " ")
    low = norm(t)
    if low in {"-", "--", "/", "n/a", "na", "nd", "n.d.", "nr", "n.r.", "mnd", "inc", "ina", "x", "s.o.", "so", "non declare", "not declared"}:
        return {"num": None, "kind": "na", "notes": notes}
    m = FOOTNOTE_MARK.search(t)
    if m and re.search(r"\d", t[: m.start()]):
        notes.append(f"renvoi « {m.group(1)} »")
        t = t[: m.start()].strip()
    if t.endswith("%"):
        return {"num": None, "kind": "percent", "notes": notes}
    if t[:1] in "<>≤≥~≈":
        return {"num": None, "kind": "inequality", "notes": notes}
    t2 = re.sub(r"\s+", "", t)  # « 3 .48E+01 » -> « 3.48E+01 »
    for rx in (_SCI, _SCI10):
        m = rx.match(t2)
        if m:
            sign, mant, esign, exp = m.groups()
            try:
                v = float(f"{sign}{mant.replace(',', '.')}e{esign}{exp}")
            except ValueError:
                break
            return {"num": v, "kind": "number", "notes": notes}
    if _THOUSANDS.match(t):
        t3 = re.sub(r"[ ]", "", t)
        m = _DEC.match(t3)
        if m:
            notes.append("séparateur de milliers interprété")
            return {"num": float((m.group(1) + m.group(2)).replace(",", ".")), "kind": "number", "notes": notes}
    m = _DEC.match(t2)
    if m:
        sign, body = m.groups()
        if re.fullmatch(r"\d{1,3},\d{3}", body):
            notes.append("virgule ambiguë (décimale ou milliers)")
        return {"num": float((sign + body).replace(",", ".")), "kind": "number", "notes": notes}
    return {"num": None, "kind": "text", "notes": notes}


def is_value_like(text: str) -> bool:
    k = parse_number(text)["kind"]
    return k in ("number", "na")


# ----------------------------------------------------------------------------- unités

_UNIT_RX = re.compile(
    r"^(kg|g|mg|t|mj|kwh|wh|gj|m3|m³|m2|m²|mol|mole|moles|ctu[eh]?|kbq|bq|incidence|disease|personnes?|pt|points?|"
    r"sans dimension|dimensionless|l|litres?|%|-)(\b|$)|"
    r"\b(eq|equiv|equivalent|co2|cfc|so2|po4|sb|nmvoc|covnm|u235|u-235|h\+|c2h4|ethylene|de c|of c|privation|deprivation|"
    r"maladies|ctuh|ctue)\b"
)


def looks_like_unit(text: str) -> bool:
    t = norm(text).replace("~", " ")
    if not t or len(t) > 45:
        return False
    if parse_number(text)["kind"] == "number":
        return False
    return bool(_UNIT_RX.search(t))


def clean_unit(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("~", " ")).strip()


# ----------------------------------------------------------------------------- indicateurs

# code -> (libellé FR, libellé EN, famille)
INDICATORS = {
    "GWP-total": ("Changement climatique – total", "Climate change – total", "impact"),
    "GWP-fossil": ("Changement climatique – fossile", "Climate change – fossil", "impact"),
    "GWP-biogenic": ("Changement climatique – biogénique", "Climate change – biogenic", "impact"),
    "GWP-luluc": ("Changement climatique – occupation des sols", "Climate change – land use and LUC", "impact"),
    "GWP": ("Réchauffement climatique (référentiel antérieur à EN 15804+A2)", "Global warming (pre-EN 15804+A2)", "impact"),
    "ODP": ("Appauvrissement de la couche d'ozone", "Ozone depletion", "impact"),
    "AP": ("Acidification", "Acidification", "impact"),
    "EP-freshwater": ("Eutrophisation eau douce", "Eutrophication freshwater", "impact"),
    "EP-marine": ("Eutrophisation marine", "Eutrophication marine", "impact"),
    "EP-terrestrial": ("Eutrophisation terrestre", "Eutrophication terrestrial", "impact"),
    "EP": ("Eutrophisation (référentiel antérieur)", "Eutrophication (previous standard)", "impact"),
    "POCP": ("Formation d'ozone photochimique", "Photochemical ozone formation", "impact"),
    "ADP-elements": ("Épuisement des ressources abiotiques – éléments/minéraux et métaux", "Abiotic depletion – minerals & metals", "impact"),
    "ADP-fossil": ("Épuisement des ressources abiotiques – fossiles", "Abiotic depletion – fossil", "impact"),
    "WDP": ("Besoin en eau", "Water use / deprivation", "impact"),
    "PM": ("Émissions de particules fines", "Particulate matter", "impact_optionnel"),
    "IRP": ("Rayonnements ionisants", "Ionising radiation", "impact_optionnel"),
    "ETP-fw": ("Écotoxicité eau douce", "Ecotoxicity freshwater", "impact_optionnel"),
    "HTP-c": ("Toxicité humaine – cancérigène", "Human toxicity – cancer", "impact_optionnel"),
    "HTP-nc": ("Toxicité humaine – non cancérigène", "Human toxicity – non-cancer", "impact_optionnel"),
    "SQP": ("Occupation des sols / qualité du sol", "Land use / soil quality", "impact_optionnel"),
    "WP": ("Pollution de l'eau", "Water pollution", "impact"),
    "AirP": ("Pollution de l'air", "Air pollution", "impact"),
    "PERE": ("Énergie primaire renouvelable hors matières premières", "Renewable primary energy excl. raw materials", "flux"),
    "PERM": ("Énergie primaire renouvelable utilisée comme matières premières", "Renewable primary energy as raw materials", "flux"),
    "PERT": ("Énergie primaire renouvelable – total", "Total renewable primary energy", "flux"),
    "PENRE": ("Énergie primaire non renouvelable hors matières premières", "Non-renewable primary energy excl. raw materials", "flux"),
    "PENRM": ("Énergie primaire non renouvelable utilisée comme matières premières", "Non-renewable primary energy as raw materials", "flux"),
    "PENRT": ("Énergie primaire non renouvelable – total", "Total non-renewable primary energy", "flux"),
    "PET": ("Énergie primaire totale", "Total primary energy", "flux"),
    "SM": ("Utilisation de matière secondaire", "Use of secondary material", "flux"),
    "RSF": ("Combustibles secondaires renouvelables", "Renewable secondary fuels", "flux"),
    "NRSF": ("Combustibles secondaires non renouvelables", "Non-renewable secondary fuels", "flux"),
    "FW": ("Utilisation nette d'eau douce", "Net use of fresh water", "flux"),
    "HWD": ("Déchets dangereux éliminés", "Hazardous waste disposed", "flux"),
    "NHWD": ("Déchets non dangereux éliminés", "Non-hazardous waste disposed", "flux"),
    "RWD": ("Déchets radioactifs éliminés", "Radioactive waste disposed", "flux"),
    "CRU": ("Composants destinés à la réutilisation", "Components for reuse", "flux"),
    "MFR": ("Matières destinées au recyclage", "Materials for recycling", "flux"),
    "MER": ("Matières destinées à la valorisation énergétique", "Materials for energy recovery", "flux"),
    "EE": ("Énergie fournie à l'extérieur", "Exported energy", "flux"),
    "BCP": ("Carbone biogénique du produit", "Biogenic carbon content – product", "flux"),
    "BCPK": ("Carbone biogénique de l'emballage", "Biogenic carbon content – packaging", "flux"),
}

# abréviations rencontrées dans les fiches -> code (clé = forme normalisée sans séparateurs)
_ABBR = {
    "gwptotal": "GWP-total", "gwpt": "GWP-total", "gwptot": "GWP-total", "pefgwp": "GWP-total",
    "gwpfossil": "GWP-fossil", "gwpf": "GWP-fossil", "pefgwpf": "GWP-fossil", "gwpfos": "GWP-fossil",
    "gwpbiogenic": "GWP-biogenic", "gwpb": "GWP-biogenic", "pefgwpb": "GWP-biogenic", "gwpbio": "GWP-biogenic",
    "gwpluluc": "GWP-luluc", "gwplu": "GWP-luluc", "pefgwplu": "GWP-luluc", "gwpl": "GWP-luluc",
    "odp": "ODP", "pefodp": "ODP",
    "ap": "AP", "pefap": "AP",
    "epfreshwater": "EP-freshwater", "epfw": "EP-freshwater", "epf": "EP-freshwater", "pefepf": "EP-freshwater",
    "epmarine": "EP-marine", "epm": "EP-marine", "pefepm": "EP-marine",
    "epterrestrial": "EP-terrestrial", "ept": "EP-terrestrial", "pefept": "EP-terrestrial",
    "pocp": "POCP", "pefpocp": "POCP",
    "adpe": "ADP-elements", "adpelements": "ADP-elements", "pefadpe": "ADP-elements", "adpmineralsmetals": "ADP-elements",
    "adpmm": "ADP-elements", "adpmineralsandmetals": "ADP-elements",
    "adpf": "ADP-fossil", "adpfossil": "ADP-fossil", "pefadpf": "ADP-fossil",
    "wdp": "WDP", "wu": "WDP", "pefwu": "WDP",
    "pm": "PM", "pefpm": "PM", "irp": "IRP", "ir": "IRP", "pefir": "IRP",
    "ctue": "ETP-fw", "pefctue": "ETP-fw", "etpfw": "ETP-fw",
    "ctuhc": "HTP-c", "pefctuhc": "HTP-c", "htpc": "HTP-c",
    "ctuhnc": "HTP-nc", "pefctuhnc": "HTP-nc", "htpnc": "HTP-nc",
    "lu": "SQP", "peflu": "SQP", "sqp": "SQP",
    "pere": "PERE", "perm": "PERM", "pert": "PERT", "penre": "PENRE", "penrm": "PENRM", "penrt": "PENRT",
    "sm": "SM", "rsf": "RSF", "nrsf": "NRSF", "fw": "FW", "hwd": "HWD", "nhwd": "NHWD", "rwd": "RWD",
    "cru": "CRU", "mfr": "MFR", "mer": "MER", "eee": "EE", "eet": "EE", "ee": "EE",
}
_ABBR_TOKEN = re.compile(r"(?<![a-z0-9])((?:pef[- ]?)?(?:gwp|odp|adp|ep|pocp|wdp|wu|ctu[eh]|htp|etp|irp|ir|pm|lu|sqp|ap|"
                         r"pere|perm|pert|penre|penrm|penrt|sm|rsf|nrsf|fw|hwd|nhwd|rwd|cru|mfr|mer|eee|eet|ee)"
                         r"(?:\s?-\s?[a-z&]+(?:\s?-\s?[a-z]+)?|[a-z]{0,3})?)(?![a-z0-9])")


def _abbr_code(label_norm: str, whole: bool) -> str | None:
    """Cherche une abréviation normalisée : entre parenthèses, ou le libellé entier."""
    cands = []
    if whole:
        cands.append(label_norm)
    cands += re.findall(r"\(([^()]{2,24})\)", label_norm)
    for c in cands:
        key = re.sub(r"[^a-z0-9]", "", c)
        if key in _ABBR:
            return _ABBR[key]
        # « gwp- lu », « ep- fw » : essai après retrait d'un éventuel préfixe pef
        if key.startswith("pef") and key[3:] in _ABBR:
            return _ABBR[key[3:]]
    return None


def classify_indicator(label: str) -> tuple[str, str]:
    """Renvoie (code, méthode) ; code = '' si l'intitulé n'est pas reconnu.

    méthode : 'abréviation' | 'intitulé' | 'abréviation+intitulé' | ''
    """
    t = norm(label)
    if not t:
        return "", ""
    by_abbr = _abbr_code(t, whole=len(t) <= 24)
    by_text = _classify_text(t)
    if by_abbr and by_text:
        if by_abbr == by_text:
            return by_abbr, "abréviation+intitulé"
        # l'intitulé est plus explicite qu'un sigle ambigu, sauf sigles sans équivoque
        if by_abbr.startswith(("GWP-", "EP-", "ADP-")) and by_text in ("GWP-total", "GWP", "EP", "SQP"):
            return by_abbr, "abréviation"
        return by_text, "intitulé"
    if by_abbr:
        return by_abbr, "abréviation"
    if by_text:
        return by_text, "intitulé"
    return "", ""


def _has(t: str, *words: str) -> bool:
    return all(w in t for w in words)


def _any(t: str, *words: str) -> bool:
    return any(w in t for w in words)


def _classify_text(t: str) -> str:
    climate = _any(t, "changement climatique", "climate change", "rechauffement climat", "global warming",
                   "rechauffement global", "effet de serre", "greenhouse")
    if climate:
        if _any(t, "biogen", "biogenic", "biogenique"):
            return "GWP-biogenic"
        if _any(t, "occupation des sols", "land use", "luluc", "affectation des terres", "utilisation des terres",
                "transformation", "usage des sols", "utilisation des sols"):
            return "GWP-luluc"
        if _any(t, "fossil"):
            return "GWP-fossil"
        # « total » écrit dans l'intitulé : GWP-total (EN 15804+A2). Sinon, ancien indicateur « Réchauffement
        # climatique » / « Global warming » : il garde son propre code et n'est pas renommé en GWP-total.
        return "GWP-total" if re.search(r"(?<![a-z])tot(?:al)?(?![a-z])", t) else "GWP"
    if _any(t, "couche d'ozone", "ozone depletion", "ozone layer", "stratospheric", "depletion de l'ozone",
            "destruction de la couche"):
        return "ODP"
    if _any(t, "ozone photochimique", "photochemical", "photochimiq", "ozone tropospherique", "tropospheric"):
        return "POCP"
    if "acidif" in t:
        return "AP"
    if "eutroph" in t:
        if _any(t, "eau douce", "eaux douces", "freshwater", "fresh water"):
            return "EP-freshwater"
        if "marin" in t:
            return "EP-marine"
        if "terrest" in t:
            return "EP-terrestrial"
        return "EP"
    abiotic = _any(t, "ressources abiotiques", "abiotic", "epuisement des ressources", "depletion of abiotic",
                   "utilisation des ressources,", "resource use,", "appauvrissement des ressources")
    if abiotic:
        fossil = "fossil" in t
        elem = _any(t, "element", "mineraux", "minerals", "metaux", "metals", "non-fossil", "non fossil")
        if fossil and not elem:
            return "ADP-fossil"
        if elem and not fossil:
            return "ADP-elements"
        if _any(t, "non-fossil", "non fossil"):
            return "ADP-elements"
        if fossil and elem:  # « ... éléments ou épuisement des ressources » vs « combustibles fossiles ou ... - fossiles »
            return "ADP-fossil" if _any(t, "combustibles fossiles", "fossil fuels", "energies fossiles") else "ADP-elements"
        return ""
    if _any(t, "ecotox"):
        return "ETP-fw"
    if _any(t, "toxicite humaine", "human toxicity") or ("toxicity" in t and "human" in t) or ("toxicite" in t and "humain" in t):
        return "HTP-nc" if _any(t, "non canc", "non-canc", "non cancer", "non-carc", "non carc") else "HTP-c"
    if _any(t, "particules fines", "particulate matter", "matiere particulaire", "emissions de particules",
            "fine particles", "emission of fine", "matieres particulaires"):
        return "PM"
    if _any(t, "rayonnements ionisants", "ionising radiation", "ionizing radiation", "radiations ionisantes"):
        return "IRP"
    if _any(t, "qualite du sol", "soil quality", "occupation du sol", "impacts lies a l'occupation des sols"):
        return "SQP"
    if _any(t, "pollution de l'eau", "water pollution"):
        return "WP"
    if _any(t, "pollution de l'air", "air pollution"):
        return "AirP"
    # ---- flux d'inventaire : énergie primaire
    if _any(t, "energie primaire", "primary energy"):
        nonren = _any(t, "non renouvelable", "non-renouvelable", "non renewable", "non-renewable", "nonrenewable")
        ren = _any(t, "renouvelable", "renewable")
        total = _any(t, "utilisation totale", "total use", "totale de", "total d'", "total de", "total primary",
                     "total energie", "energie primaire totale", "renouvelable totale", "renouvelables totale") \
            or t.startswith("total ") or t.endswith(" totale") or t.endswith(" total")
        raw = _any(t, "comme matieres premieres", "as raw material", "en tant que matiere", "utilisees en tant que",
                   "used as raw", "utilisees comme matiere", "as material", "comme matiere")
        excl = _any(t, "a l'exclusion", "excluding", "hors ressources", "excl.", "matiere exclue", "used as energy",
                    "utilisee comme energie", "utilisees comme energie", "as energy carrier", "en tant qu'energie")
        if nonren:
            if total and not excl:
                return "PENRT"
            if excl:
                return "PENRE"
            if raw:
                return "PENRM"
            return "PENRT" if total else ""
        if ren:
            if total and not excl:
                return "PERT"
            if excl:
                return "PERE"
            if raw:
                return "PERM"
            return "PERT" if total else ""
        if total or _any(t, "energie primaire utilisee", "primary energy used"):
            return "PET"
        return ""
    if _any(t, "matiere secondaire", "matieres secondaires", "secondary material", "ressources secondaires",
            "secondary resources"):
        return "SM"
    if _any(t, "combustibles secondaires", "secondary fuels"):
        return "NRSF" if _any(t, "non renouvelable", "non-renouvelable", "non renewable", "non-renewable") else "RSF"
    if _any(t, "eau douce", "fresh water", "freshwater") and _any(t, "nette", "net ", "volume net", "net use", "consomm"):
        return "FW"
    if _any(t, "besoin en eau", "water scarcity", "water deprivation", "water use", "utilisation d'eau",
            "utilisation de l'eau", "water (user) deprivation", "privation d'eau", "epuisement des ressources en eau"):
        return "WDP"
    if _any(t, "dechets", "waste"):
        if _any(t, "radioacti"):
            return "RWD"
        if _any(t, "non dangereux", "non-dangereux", "non hazardous", "non-hazardous"):
            return "NHWD"
        if _any(t, "dangereux", "hazardous"):
            return "HWD"
        return ""
    if _any(t, "reutilisation", "re-use", "reuse"):
        return "CRU"
    if _any(t, "recyclage", "recycling"):
        return "MFR"
    if _any(t, "valorisation energetique", "energy recovery", "recuperation d'energie"):
        return "MER"
    if _any(t, "energie fournie", "exported energy", "energie exportee"):
        return "EE"
    if _any(t, "carbone biogenique", "biogenic carbon"):
        return "BCPK" if _any(t, "emballage", "packaging") else "BCP"
    return ""


# ----------------------------------------------------------------------------- phases

_MODULE = re.compile(r"(?<![A-Za-z0-9])([ABCD])\s?(\d)?(?:\s?(?:-|à|a|to|/)\s?([ABC])?\s?(\d))?(?![A-Za-z0-9])")
_MODULE_LIST = re.compile(r"(?<![A-Za-z0-9])((?:[ABC]\d(?:\s?-\s?[ABC]?\d)?)(?:\s?[,+&]\s?(?:[ABC]\d(?:\s?-\s?[ABC]?\d)?))+)(?![A-Za-z0-9])")
_AC = re.compile(r"(?<![A-Za-z0-9])A\s?-\s?C(?![A-Za-z0-9])")

STAGE_NAMES = {
    "Total": "Total",
    "A1-A3": "Fabrication", "A1": "Fabrication", "A2": "Fabrication", "A3": "Fabrication",
    "A4": "Distribution", "A5": "Installation",
    "B1-B7": "Utilisation", "B1": "Utilisation", "B2": "Utilisation", "B3": "Utilisation", "B4": "Utilisation",
    "B5": "Utilisation", "B6": "Utilisation", "B7": "Utilisation",
    "C1-C4": "Fin de vie", "C1": "Fin de vie", "C2": "Fin de vie", "C3": "Fin de vie", "C4": "Fin de vie",
    "D": "Bénéfices et charges au-delà du système",
}


def _keep_case(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[‐‑‒–—−]", "-", s)).strip()


def _explicit_modules(raw: str) -> str:
    """Code de module écrit en toutes lettres dans l'en-tête (« A1 - A3 », « B3-B5,B7 », « D »...).

    La casse est respectée : seuls des codes en MAJUSCULES sont acceptés, pour ne pas
    confondre avec des mots courants (« de 1 à 3 », « d'utilisation »).
    """
    t = _keep_case(raw)
    m = _MODULE_LIST.search(t)
    if m:
        return re.sub(r"\s", "", m.group(1))
    if _AC.search(t):
        return "A-C"
    best = ""
    for m in _MODULE.finditer(t):
        l1, d1, l2, d2 = m.groups()
        if d1 is None:
            if l1 == "D" and (re.search(r"[Mm]odule\s?-?\s?D\b", t) or re.fullmatch(r"\W*D\W*", t)
                              or re.search(r"[\[(]\s?D\s?[\])]", t) or re.search(r"(^|\s)D\s?-\s", t)
                              or re.search(r"(^|\s)D$", t)):
                best = best or "D"
            continue
        code = f"{l1}{d1}"
        if d2:
            code += f"-{l2 or l1}{d2}"
        if not best or best == "D":
            best = code
    return best


def classify_phase(header: str) -> dict:
    """Interprète un en-tête de colonne (ou de ligne) comme une phase du cycle de vie.

    Renvoie {} si ce n'est pas une phase, sinon :
      module         : code tel qu'écrit dans la fiche (« A1-A3 »), '' s'il n'y figure pas
      module_deduit  : code usuel déduit du nom d'étape quand la fiche ne l'écrit pas
      etape          : nom d'étape normalisé (Fabrication, Distribution, ...)
    """
    t = norm(header)
    if not t or len(t) > 140:
        return {}
    t = re.sub(r"([a-z])- ([a-z])", r"\1\2", t)  # césure de fin de ligne : « bene- fits »
    explicit = _explicit_modules(header)
    is_total = bool(re.search(r"\b(total|totale|sum|somme|cycle de vie|life cycle|whole life|global|globale)\b", t))
    if is_total and (explicit in ("", "D", "A-C") or re.fullmatch(r"A\d?-C\d?", explicit)):
        if explicit not in ("", "D"):
            return {"module": explicit, "module_deduit": "", "etape": "Total"}
        # « Total (hors module D) » reste un total ; le libellé original conserve la précision
        return {"module": "A-C" if explicit == "A-C" else "", "module_deduit": "", "etape": "Total"}
    name = ""
    if _any(t, "benefice", "benefit", "au-dela", "beyond", "module d", "module - d", "charges et benefices"):
        name = "D"
    elif _any(t, "fin de vie", "end of life", "end-of-life", "eol", "end of live"):
        name = "C1-C4"
    elif _any(t, "fabrication", "manufactur", "production", "matiere premiere", "raw material", "manu- facturing"):
        name = "A1-A3"
    elif _any(t, "distribution", "distri- bution"):
        name = "A4"
    elif _any(t, "installation", "mise en oeuvre"):
        name = "A5"
    elif _any(t, "utilisation", "usage", "use", "operational", "exploitation"):
        name = "B1-B7"
    elif _any(t, "maintenance"):
        name = "B2"
    elif _any(t, "reparation", "repair"):
        name = "B3"
    elif _any(t, "remplacement", "replacement"):
        name = "B4"
    elif _any(t, "rehabilitation", "refurbishment"):
        name = "B5"
    elif re.search(r"\b(total|sum|somme|cycle de vie|life cycle|whole life)\b", t):
        name = "Total"
    if explicit == "A-C":
        return {"module": "A-C", "module_deduit": "", "etape": "Total"}
    m_span = re.fullmatch(r"A\d?-C\d?", explicit or "")
    if m_span:  # « A1-C4 » : tout le cycle de vie hors module D
        return {"module": explicit, "module_deduit": "", "etape": "Total"}
    if explicit == "D" and name and name != "D":
        explicit = ""  # « Distribution D » : ici « D » est une abréviation maison, pas le module D
    if not explicit and not name:
        return {}
    if explicit:
        etape = STAGE_NAMES.get(explicit) or STAGE_NAMES.get(explicit.split("-")[0].split(",")[0], "")
        return {"module": explicit, "module_deduit": "", "etape": etape}
    if name == "Total":
        return {"module": "", "module_deduit": "", "etape": "Total"}
    return {"module": "", "module_deduit": name, "etape": STAGE_NAMES[name]}


# ----------------------------------------------------------------------------- périmètre

_FU_WORDS = ("unite fonctionnelle", "functional unit", "par kw", "per kw", "par litre", "par kwh", "per kwh")
_DU_WORDS = ("unite declaree", "declared unit", "par equipement", "a l'echelle de l'equipement", "per equipment",
             "produit de reference", "reference product", "per product", "par produit")


def scope_is_mixed(context: str) -> bool:
    """Le texte cite à la fois l'unité fonctionnelle et l'unité déclarée : périmètre ambigu."""
    t = norm(context)
    return _any(t, *_FU_WORDS) and _any(t, *_DU_WORDS)


def detect_scope(context: str) -> str:
    """Unité à laquelle se rapportent les valeurs d'un tableau, d'après son titre/texte voisin."""
    t = norm(context)
    fu = _any(t, *_FU_WORDS)
    du = _any(t, *_DU_WORDS)
    if fu and not du:
        return "unité fonctionnelle"
    if du and not fu:
        return "unité déclarée / produit"
    if fu and du:
        # le dernier terme cité est en général le plus proche du tableau
        pos_fu = max(t.rfind(w) for w in ("unite fonctionnelle", "functional unit"))
        pos_du = max(t.rfind(w) for w in ("unite declaree", "declared unit", "equipement", "equipment"))
        return "unité fonctionnelle" if pos_fu > pos_du else "unité déclarée / produit"
    return ""


COEF_WORDS = ("extrapol", "coefficient", "cpef", "facteur", "factor", "multipl", "regle de proportion",
              "proportionnal", "proportional", "ratio")


def is_coef_context(text: str) -> bool:
    t = norm(text)
    return any(w in t for w in COEF_WORDS)
