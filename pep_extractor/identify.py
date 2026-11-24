"""Identification de la fiche et du produit, métadonnées et caractéristiques techniques.

Chaque champ extrait garde : sa valeur telle qu'écrite, la page, l'extrait de texte d'où il
vient, la méthode employée et un niveau de fiabilité. Un champ non trouvé reste vide.
"""
from __future__ import annotations

import re
from collections import Counter

from .geometry import build_lines
from .semantics import norm, parse_number

PEP_ID = re.compile(r"\b([A-Z]{4})\s?-\s?(\d{5})\s?-\s?V\s?(\d{2})\s?\.\s?(\d{2})\s?-\s?([A-Z]{2})\b")

# Préfixes d'enregistrement PEP ecopassport rencontrés (code déclarant -> déclarant)
PREFIXES = {
    "LGRP": "Legrand", "SCHN": "Schneider Electric", "HAGE": "Hager", "ABBG": "ABB", "EATO": "Eaton",
    "SCGA": "Groupe Atlantic", "ALDE": "Aldes", "CHAP": "Chappée", "CORD": "Cordivari", "ELEC": "Electra",
    "DDOR": "Delta Dore", "MEFR": "Mitsubishi Electric",
}
KNOWN_NAMES = [
    "Schneider Electric", "Legrand", "Hager", "ABB", "Eaton", "Atlantic", "Thermor", "Sauter", "Aldes", "Chappée",
    "Cordivari", "Electra", "Delta Dore", "Mitsubishi Electric", "Daikin", "Siemens", "Signify", "Philips", "Nexans",
    "De Dietrich", "Viessmann", "Bosch", "Vaillant", "Saunier Duval", "Panasonic", "Toshiba", "Carrier", "Zehnder",
    "Somfy", "Theben", "Socomec", "Prysmian", "Acome", "Thorn", "Zumtobel", "Trilux", "Sylvania", "Ledvance", "Osram",
    "Niko", "Gewiss", "Vimar", "Bticino", "Unelvent", "France Air", "Atlantic Climatisation", "Airzone", "Hitachi",
    "LG Electronics", "Samsung", "Fujitsu", "Rexel", "Sonepar", "Arnould", "Planet Wattohm", "Sarlam", "URA", "Kaufel",
    "Cooper", "Wago", "Phoenix Contact", "Weidmüller", "General Electric", "Rockwell", "Danfoss", "Grundfos", "Wilo",
    "Salmson", "Ariston", "Chaffoteaux", "Frisquet", "Elm Leblanc", "Auer", "Intuis", "Noirot", "Campa", "Applimo",
    "Airelec", "Muller", "Acova", "Finimetal", "Rettig", "Radson", "Jaga", "S&P", "Soler & Palau", "Helios", "Vortice",
    "Swegon", "Systemair", "FläktGroup", "Trane", "Lennox", "CIAT", "Aermec", "Clivet", "Swep", "Nibe", "Stiebel Eltron",
]

GENERIC_TITLES = ("profil environnemental", "product environmental profile", "pep ecopassport", "environmental profile",
                  "declaration environnementale", "www.", "http")


def _field(champ, valeur, page=None, extrait="", methode="", fiabilite="élevée"):
    return {"champ": champ, "valeur": (valeur or "").strip(), "page": page, "extrait": (extrait or "").strip()[:300],
            "methode": methode, "fiabilite": fiabilite if (valeur or "").strip() else "manquante"}


def _lines(page: dict) -> list[str]:
    return [l.strip() for l in page["text"].split("\n") if l.strip()]


def _page_text(page: dict) -> str:
    if page.get("ocr") and page.get("ocr_segments"):
        return page["text"] + "\n" + "\n".join(s[4] for s in page["ocr_segments"])
    return page["text"]


def _search(doc: dict, rx: re.Pattern, max_page: int | None = None):
    """Première occurrence d'une expression : (match, n° de page, ligne source)."""
    for p in doc["pages"]:
        if max_page and p["no"] > max_page:
            break
        for line in _page_text(p).split("\n"):
            m = rx.search(line)
            if m:
                return m, p["no"], line
    return None, None, ""


def _search_all(doc: dict, rx: re.Pattern):
    out = []
    for p in doc["pages"]:
        for line in _page_text(p).split("\n"):
            for m in rx.finditer(line):
                out.append((m, p["no"], line))
    return out


def detect_language(doc: dict) -> str:
    text = norm(" ".join(p["text"] for p in doc["pages"][:4]))[:20000]
    fr = sum(text.count(w) for w in (" le ", " la ", " les ", " des ", " du ", " et ", " pour ", " est "))
    en = sum(text.count(w) for w in (" the ", " of ", " and ", " for ", " is ", " with ", " to "))
    if fr == 0 and en == 0:
        return ""
    return "fr" if fr >= en else "en"


def _after_label(doc: dict, labels: list[str], max_page: int = 4, min_len: int = 3):
    """Valeur située sur la même ligne après un libellé, sinon sur la ligne suivante."""
    for p in doc["pages"]:
        if p["no"] > max_page:
            break
        lines = _lines(p)
        for i, line in enumerate(lines):
            n = norm(line)
            for lab in labels:
                k = n.find(lab)
                if k < 0:
                    continue
                # la portion après le libellé, dans la ligne d'origine
                rest = line[len(line) - len(line.lstrip()):]
                idx = norm(rest).find(lab)
                tail = rest[idx + len(lab):] if idx >= 0 else ""
                tail = re.sub(r"^[\s:：\-–]+", "", tail).strip()
                tail = re.split(r"\s{4,}", tail)[0].strip()
                if len(tail) >= min_len and not norm(tail).startswith(("les engagements", "produits concernes")):
                    return tail, p["no"], line
                for nxt in lines[i + 1:i + 3]:
                    cand = re.split(r"\s{4,}", nxt.strip())[0]
                    if len(cand) >= min_len and len(cand) < 200:
                        return cand, p["no"], line + " ⏎ " + nxt
    return "", None, ""


def collect_kv(doc: dict, max_page: int = 99) -> list[tuple[str, str, int, str]]:
    """Couples (libellé, valeur, page, origine) : lignes de tableaux à 2 colonnes et lignes « libellé   valeur »."""
    out = []
    for t in doc.get("tables", []):
        if t["page"] > max_page or t["n_cols"] < 2 or t["n_cols"] > 4:
            continue
        rows: dict[int, dict[int, str]] = {}
        for c in t["cells"]:
            rows.setdefault(c["r"], {})[c["c"]] = c["text"].replace("\n", " ").strip()
        if 0 in rows and 1 in rows and sum(1 for v in rows[0].values() if norm(v).strip(" :") in _LABEL_VALUES) >= 2:
            for c, key in rows[0].items():
                below = rows[1].get(c, "")
                if key and below and 2 < len(key) < 70 and below != key:
                    out.append((key, below, t["page"], "tableau (colonne)"))
        for r in sorted(rows):
            cells = [rows[r][c] for c in sorted(rows[r]) if rows[r][c]]
            cells = list(dict.fromkeys(cells))
            if len(cells) >= 2 and 2 < len(cells[0]) < 70:
                out.append((cells[0], " ".join(cells[1:]), t["page"], "tableau"))
    for p in doc["pages"]:
        if p["no"] > max_page:
            break
        lines = build_lines(p["words"])
        for i, ln in enumerate(lines):
            segs = [sg for sg in ln.segs]
            if len(segs) >= 2 and 2 < len(segs[0].text) < 70:
                out.append((segs[0].text.strip(), " ".join(sg.text.strip() for sg in segs[1:]), p["no"], "ligne"))
            m = re.match(r"^(.{3,60}?)\s*[:：]\s+(.{2,})$", " ".join(sg.text.strip() for sg in segs))
            if m:
                out.append((m.group(1), m.group(2), p["no"], "ligne"))
    return out


def kv_lookup(kv, labels: list[str], min_len: int = 3, reject=()):
    """Première valeur dont le libellé commence par (ou égale) l'un des libellés recherchés."""
    for exact in (True, False):
        for key, val, page, src in kv:
            k = norm(key).strip(" :-")
            for lab in labels:
                ok = k == lab if exact else k.startswith(lab) and len(k) <= len(lab) + 6
                if ok and len(val.strip()) >= min_len and not any(r in norm(val) for r in reject) \
                        and norm(val).strip(" :") not in _LABEL_VALUES:
                    return val.strip(), page, f"{key} → {val}"[:300], src
    return "", None, "", ""


_GENERIC_RX = re.compile(r"profil environnemental (?:du )?produit|product environmental profile|pep ecopassport\s?®?(?: n°)?|"
                         r"d[ée]claration environnementale(?: de)? produit", re.I)
_LABEL_VALUES = {"unite fonctionnelle", "functional unit", "produit de reference", "reference product",
                 "reference product identification", "identification du produit de reference", "categorie de produit",
                 "product category", "unite declaree", "declared unit"}


def _strip_generic(txt: str) -> str:
    return re.sub(r"\s+", " ", _GENERIC_RX.sub(" ", txt)).strip(" -–—:")


def _title_candidates(page: dict) -> list[tuple[float, str, list[str]]]:
    """Blocs de texte de la première page classés par taille de caractères : (taille, texte, lignes)."""
    lines = build_lines(page["layer_words"] or page["words"])
    items = []
    for ln in lines:
        if ln.cy > 0.86 * page["height"]:
            continue  # pied de page
        txt = " ".join(w[4] for w in ln.words).strip()
        n = norm(txt)
        if PEP_ID.search(txt) or "www." in n or "http" in n or "#" in txt:
            continue
        if len(txt) < 3 or not re.search(r"[A-Za-zÀ-ÿ]{3}", txt):
            continue
        if re.match(r"^(les engagements|produit de reference|produits concernes|eco conception|iso \d|reference product|"
                    r"representative product|registration|status |approved)", n) \
                or re.search(r"\b(tel|fax|cedex|av\.|avenue|rue|votre agence)\b", n):
            continue
        items.append((ln, txt))
    blocks = []
    for ln, txt in items:  # lignes consécutives de même taille = un même titre sur plusieurs lignes
        if blocks and abs(blocks[-1]["h"] - ln.h) <= 0.06 * ln.h and 0 <= ln.y0 - blocks[-1]["y1"] < 0.9 * ln.h:
            blocks[-1]["lines"].append(txt)
            blocks[-1]["y1"] = ln.y1
        else:
            blocks.append({"h": ln.h, "y1": ln.y1, "lines": [txt]})
    out = []
    vocab = {"product", "environmental", "profile", "profil", "environnemental", "produit", "du", "information", "pep",
             "ecopassport", "families", "covered", "de", "the"}
    for b_ in blocks:
        txt = _strip_generic(" ".join(b_["lines"]))
        words = [norm(w).strip(".,:;®") for w in txt.split()]
        if len(txt) < 4 or all(w in vocab for w in words):
            continue
        ls = [x for x in (_strip_generic(l) for l in b_["lines"]) if len(x) >= 4]
        out.append((round(b_["h"], 1), txt, ls))
    out.sort(key=lambda x: -x[0])
    return out


def extract_identity(doc: dict) -> list[dict]:
    F = []
    full = "\n".join(_page_text(p) for p in doc["pages"])

    # ---- identifiant PEP
    ids = Counter()
    first_page = {}
    for p in doc["pages"]:
        for m in PEP_ID.finditer(_page_text(p)):
            pid = f"{m.group(1)}-{m.group(2)}-V{m.group(3)}.{m.group(4)}-{m.group(5)}"
            ids[pid] += 1
            first_page.setdefault(pid, p["no"])
    pep_id = ""
    if ids:
        pep_id, n = ids.most_common(1)[0]
        others = [k for k in ids if k != pep_id]
        F.append(_field("identifiant_pep", pep_id, first_page[pep_id], f"cité {n} fois dans le document",
                        "motif d'enregistrement PEP ecopassport", "élevée" if not others else "à vérifier"))
        if others:
            F.append(_field("autres_identifiants_pep_cites", ", ".join(others), first_page[others[0]], "",
                            "motif d'enregistrement PEP ecopassport", "à vérifier"))
        pre, num, v1, v2, lang = PEP_ID.match(pep_id).groups()
        F.append(_field("version_pep", f"V{v1}.{v2}", first_page[pep_id], pep_id, "lu dans l'identifiant"))
        F.append(_field("langue_declaree", lang, first_page[pep_id], pep_id, "lu dans l'identifiant"))
    else:
        val, pg, ex = _after_label(doc, ["n° d'enregistrement", "n°enregistrement", "registration number",
                                         "numero d'enregistrement", "registration n°"], max_page=len(doc["pages"]))
        F.append(_field("identifiant_pep", val, pg, ex, "libellé « n° d'enregistrement »", "à vérifier"))

    # ---- fabricant / marque
    names = Counter()
    low = norm(full)
    for name in KNOWN_NAMES:
        c = len(re.findall(r"(?<![a-z])" + re.escape(norm(name)) + r"(?![a-z])", low))
        if c:
            names[name] = c
    prefix = pep_id[:4] if pep_id else ""
    by_prefix = PREFIXES.get(prefix, "")
    if by_prefix:
        confirmed = any(norm(by_prefix).split()[-1] in norm(n) or norm(n) in norm(by_prefix) for n in names)
        F.append(_field("fabricant", by_prefix, first_page.get(pep_id),
                        f"préfixe d'enregistrement {prefix}" + (" ; nom présent dans le texte" if confirmed else " ; nom non retrouvé dans le texte"),
                        "préfixe du n° d'enregistrement", "élevée" if confirmed else "à vérifier"))
    elif names:
        best, n = names.most_common(1)[0]
        F.append(_field("fabricant", best, None, f"nom cité {n} fois", "nom d'entreprise connu repéré dans le texte", "à vérifier"))
    else:
        m, pg, line = _search(doc, re.compile(r"www\.([a-z0-9\-]+)\.(?:com|fr|it|de|eu|net|org)", re.I))
        dom = m.group(1) if m and "pep-ecopassport" not in m.group(0).lower() else ""
        F.append(_field("fabricant", dom.capitalize() if dom else "", pg, line, "nom de domaine du site web cité", "à vérifier"))
    if names:
        brand = [n for n, _c in names.most_common(3) if norm(n) != norm(by_prefix)]
        own = [n for n, _c in names.most_common(1)]
        F.append(_field("marque", (own[0] if own else ""), None,
                        "noms cités : " + ", ".join(f"{n} ({c})" for n, c in names.most_common(4)),
                        "nom de marque le plus cité dans le texte", "à vérifier"))
    else:
        F.append(_field("marque", "", None, "", "", "manquante"))
    m, pg, line = _search(doc, re.compile(r"(?:https?://)?(www\.[a-z0-9\-\.]+\.[a-z]{2,4})", re.I))
    sites = [mm.group(1).lower() for mm, _p, _l in _search_all(doc, re.compile(r"(www\.[a-z0-9\-\.]+\.[a-z]{2,4})", re.I))
             if "pep-ecopassport" not in mm.group(1).lower()]
    if sites:
        F.append(_field("site_web", Counter(sites).most_common(1)[0][0], None, "", "adresse web la plus citée"))

    # ---- nom du produit
    p1 = doc["pages"][0]
    kv = collect_kv(doc, max_page=4)
    cands = [(h, t, ls) for h, t, ls in _title_candidates(p1)
             if len(t) <= 200 and not any(norm(n) == norm(t) for n in KNOWN_NAMES)]
    others = [re.sub(r"\s+", " ", norm(_page_text(p))) for p in doc["pages"][1:]]
    title, how, fia = "", "", "à vérifier"
    for h, t, ls in cands[:8]:
        keys = [norm(x) for x in ls if len(norm(x)) >= 10] + ([norm(t)] if len(norm(t)) >= 10 else [])
        if any(sum(1 for o in others if k in o) >= max(1, min(2, len(others))) for k in keys):
            title, how, fia = t, "titre de la première page, répété sur les autres pages", "élevée"
            break
    if not title and cands:
        title, how = cands[0][1], "plus grands caractères de la première page"
    F.append(_field("nom_produit", title, 1 if title else None, title, how, fia))
    val, pg, ex, src = kv_lookup(kv, ["produit de reference", "reference product", "representative product",
                                      "produit representatif", "designation", "product name", "nom du produit"],
                                 reject=("insert the picture", "jpg"))
    F.append(_field("produit_de_reference", val, pg, ex, f"libellé « produit de référence » ({src})" if src else "",
                    "à vérifier" if val else "manquante"))
    val, pg, ex = _after_label(doc, ["categorie de produit", "product category", "categorie produit"])
    if val:
        F.append(_field("categorie_produit", val, pg, ex, "libellé « catégorie de produit »", "à vérifier"))

    # ---- référence commerciale
    rx_ref = re.compile(r"(?:\bR[ée]f(?:[ée]rence)?s?\b\.?|\bReference\b|\bProduct (?:number|code|reference)\b|\bCode article\b|"
                        r"\bArticle (?:number|no)\b|\bCommercial ref(?:erence)?\b|\bItem number\b)\s*(?:commerciale|produit|produit de référence)?"
                        r"\s*[:.n°]*\s*([A-Z0-9][A-Z0-9\-/\.]*(?: ?[A-Z0-9\-/\.]+){0,4})")
    m, pg, line = _search(doc, rx_ref, max_page=3)
    ref = m.group(1).strip() if m else ""
    if ref and (not re.search(r"\d", ref) or len(ref.replace(" ", "")) < 4):
        ref = ""
    how_ref = "libellé « réf. / référence / product number »"
    if not ref:
        pr = next((f for f in F if f["champ"] == "produit_de_reference" and f["valeur"]), None)
        if pr:
            m2 = re.search(r"(?:[-–]\s*|\(|r[ée]f[ée]rence\s+)([A-Z0-9][A-Z0-9\-]{4,20})\)?(?:\s|$)", pr["valeur"])
            if m2 and re.search(r"\d", m2.group(1)):
                ref, pg, line, how_ref = m2.group(1), pr["page"], pr["valeur"], "code repéré dans le libellé du produit de référence"
    F.append(_field("reference_commerciale", ref, pg, line, how_ref, "à vérifier" if ref else "manquante"))

    # ---- références couvertes
    covered, cov_page = [], None
    head = re.compile(r"(produits concernes|references couvertes|produits couverts|covered products|products concerned|"
                      r"references concernees|^references$|product references|gamme couverte|products covered)")
    code = re.compile(r"^[A-Z0-9][A-Z0-9\-\./ ]{2,24}$")
    for p in doc["pages"][:6]:
        lines = _lines(p)
        for i, line in enumerate(lines):
            if head.search(norm(line)):
                for nxt in lines[i + 1:i + 80]:
                    toks = [t.strip() for t in re.split(r"[,;]\s*|\s{2,}", nxt) if t.strip()]
                    good = [t for t in toks if code.match(t) and re.search(r"\d", t)]
                    if toks and len(good) >= 0.7 * len(toks) and len(good) >= 1:
                        covered.extend(good)
                        cov_page = cov_page or p["no"]
                    elif covered:
                        break
            if covered:
                break
        if covered:
            break
    if covered:
        uniq = list(dict.fromkeys(covered))
        F.append(_field("references_couvertes", ", ".join(uniq), cov_page, f"{len(uniq)} références listées",
                        "liste suivant « produits concernés / références »", "à vérifier"))
        F.append(_field("nombre_references_couvertes", str(len(uniq)), cov_page, "", "décompte de la liste", "à vérifier"))

    # ---- métadonnées de la déclaration
    def meta(champ, rx, group=1, flags=re.I, methode="expression repérée dans le texte"):
        m, pg, line = _search(doc, re.compile(rx, flags))
        F.append(_field(champ, m.group(group) if m else "", pg, line, methode))

    meta("date_edition", r"(?:Date d[’' ]?[ée]dition|Date of (?:issue|publication|edition)|Issue date|Publication date|Date de publication)"
                         r"\s*:?\s*([0-9]{1,2}[/\-. ][0-9]{1,2}[/\-. ][0-9]{2,4}|[0-9]{1,2}[/\-][0-9]{4}|[0-9]{4}[/\-][0-9]{1,2}|"
                         r"[A-Za-zéûÉ]+ [0-9]{4}|[0-9]{1,2} [A-Za-zéûÉ]+ [0-9]{4})")
    meta("duree_validite", r"(?:Dur[ée]e de validit[ée]|P[ée]riode de validit[ée]|Validity period|Period of validity|Valid(?:ity)? for)"
                           r"\s*:?\s*([0-9]+\s*(?:ans?|years?))")
    meta("regles_pcr", r"((?:PEP[\-– ]?)?PCR[\-– ]?ed\s?\d(?:\.\d)?[\-–A-Z]{0,4}[\-– ]?\d{4}[ \-]\d{2}[ \-]\d{2})")
    meta("regles_psr", r"(PSR[\-– ]?\d{4}[\-– ]?ed\s?\d(?:\.\d)?[\-–A-Z]{0,4}[\-– ]?\d{4}[ \-]\d{2}[ \-]\d{2})")
    meta("habilitation_verificateur", r"\b(VH\s?\d{2})\b", flags=0)
    meta("logiciel_base_de_donnees", r"((?:EIME|SimaPro|GaBi|OpenLCA|LCA for Experts)[^\n]{0,90})")
    norms = []
    for rx in (r"EN\s?15804\s?(?::\s?2012)?\s?\+\s?A[12](?:\s?:\s?20\d\d)?", r"EN\s?50693(?:\s?:\s?20\d\d)?", r"ISO\s?14025(?:\s?:\s?20\d\d)?",
               r"(?:NF|XP)\s?C\s?08-100-1(?:\s?:\s?20\d\d)?", r"ISO\s?14040", r"ISO\s?14044"):
        m = re.search(rx, full)
        if m:
            norms.append(re.sub(r"\s+", " ", m.group(0)))
    if norms:
        F.append(_field("normes_citees", " ; ".join(dict.fromkeys(norms)), None, "", "normes citées dans le texte"))
    val, pg, ex, src = "", None, "", ""
    lab_rx = re.compile(r"^(unite fonctionnelle|functional unit)\s*:?\s*")
    for it_i, it in enumerate(doc.get("items", [])):
        n = norm(it["text"])
        if lab_rx.match(n):
            rest = it["text"][lab_rx.match(n).end():].strip() if len(n) > 40 else ""
            if len(rest) < 15:
                nxt = [x for x in doc["items"][it_i + 1:it_i + 3] if x["page"] == it["page"] and len(x["text"]) >= 15]
                rest = nxt[0]["text"] if nxt else ""
            if rest:
                val, pg, ex, src = rest, it["page"], it["text"][:80] + " → " + rest, "paragraphe"
                break
    if not val:
        val, pg, ex, src = kv_lookup(collect_kv(doc), ["unite fonctionnelle", "functional unit"], min_len=15)
    F.append(_field("unite_fonctionnelle", val[:600], pg, ex, f"libellé « unité fonctionnelle » ({src})" if src else "",
                    "à vérifier" if val else "manquante"))
    return F


# ----------------------------------------------------------------------------- caractéristiques techniques

_NUM = r"(<?\s?\d+(?:[.,]\d+)?)"
CHAR_RULES = [
    ("poids / masse", re.compile(r"((?:masse|poids|mass|weight)\b[^\n]{0,70}?)" + _NUM + r"\s?(kg|g|mg|t|tonnes?)\b", re.I)),
    ("puissance", re.compile(r"((?:puissance|power|output)\b[^\n]{0,60}?)" + _NUM + r"\s?(kW|W|VA|kVA|MW|kWh)\b", re.I)),
    ("durée de vie", re.compile(r"((?:dur[ée]e de vie|reference (?:service )?life(?:time)?|lifetime|life span|service life|"
                                r"\bRLT\b|\bRSL\b|\bDVR\b|pendant|during|for a period of|sur une dur[ée]e de)\b[^\n]{0,60}?)"
                                + _NUM + r"\s?(ans|an|years|year|heures|hours)\b", re.I)),
    ("tension", re.compile(r"((?:tension|voltage)\b[^\n]{0,50}?)" + _NUM + r"\s?(kV|V)\b", re.I)),
    ("courant", re.compile(r"((?:courant|current|intensit[ée]|calibre)\b[^\n]{0,50}?)" + _NUM + r"\s?(kA|mA|A)\b", re.I)),
    ("recyclabilité / contenu recyclé", re.compile(r"((?:recyclabilit[ée]|recyclability|recycl[ée]s?|recycled|recyclage|recycling|"
                                                   r"valorisation|recovery)\b[^\n]{0,80}?)" + _NUM + r"\s?(%)", re.I)),
    ("performance", re.compile(r"((?:SCOP|COP|SEER|EER|ETAS|efficacit[ée]|efficiency|rendement|flux lumineux|luminous flux|"
                               r"capacit[ée]|capacity|volume|d[ée]bit|flow rate)\b[^\n]{0,50}?)" + _NUM
                               + r"\s?(lm/W|lm|lumens?|litres?|L|l|m3/h|m³/h|kWh/an|kWh|%|dB\(A\)|dB)?(?=[\s,.;)]|$)", re.I)),
    ("distance de transport", re.compile(r"((?:distance|transport[ée]?)\b[^\n]{0,70}?)" + _NUM + r"\s?(km)\b", re.I)),
]
DIM_RX = re.compile(r"(\d+(?:[.,]\d+)?\s?(?:mm|cm|m)?\s?[x×X]\s?\d+(?:[.,]\d+)?(?:\s?(?:mm|cm|m)?\s?[x×X]\s?\d+(?:[.,]\d+)?)?)\s?(mm|cm|m)\b")
DIM_LAB = re.compile(r"((?:dimensions?|encombrement|taille|size|longueur|length|largeur|width|hauteur|height|profondeur|depth|"
                     r"diam[èe]tre|diameter|section)\b[^\n]{0,40}?)" + _NUM + r"\s?(mm|cm|m|mm²|mm2)\b", re.I)
IP_RX = re.compile(r"\b(IP\s?\d{2}[A-Z]?|IK\s?\d{2})\b")
MAT_PAGE = re.compile(r"(materiaux|materials|matieres constitutives|constituent|composition|plastiques|plastics|metaux|metals)")
MAT_PAIR = re.compile(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9 /'’\.\-()&+]{1,48}?)\s*[-–:]?\s*(<?\s?\d+(?:[.,]\d+)?)\s?%")


def extract_characteristics(doc: dict) -> list[dict]:
    out, seen = [], set()

    def add(cat, label, val, unit, page, extrait, methode, fia="élevée"):
        label = re.sub(r"\s+", " ", label).strip(" :-–")
        key = (cat, norm(label), val.strip(), unit, page)
        if key in seen:
            return
        seen.add(key)
        p = parse_number(val)
        out.append({"categorie": cat, "intitule_original": label, "valeur_texte": val.strip(), "valeur_num": p["num"],
                    "unite": unit or "", "page": page, "extrait": re.sub(r"\s+", " ", extrait).strip()[:300],
                    "methode": methode, "fiabilite": fia})

    mass_lab = re.compile(r"^\s*((?:masse|poids|mass|weight)\b[^\d\n]{0,60})$", re.I)
    mass_val = re.compile(r"^[^\d\n]{0,40}?(\d+(?:[.,]\d+)?)\s?(kg|g)\b")
    for p in doc["pages"]:
        text = _page_text(p)
        tl = [x for x in text.split("\n") if x.strip()]
        for i, line in enumerate(tl):  # « Masse totale » sur une ligne, la valeur sur la suivante
            m1 = mass_lab.match(line)
            if m1:
                for nxt in tl[i + 1:i + 3]:
                    m2 = mass_val.match(nxt.strip())
                    if m2:
                        add("poids / masse", m1.group(1), m2.group(1), m2.group(2), p["no"], line.strip() + " ⏎ " + nxt.strip(),
                            "libellé puis valeur sur la ligne suivante", "à vérifier")
                        break
        for line in text.split("\n"):
            s = re.sub(r"\s{2,}", "  ", line.strip())
            if len(s) < 6 or len(s) > 600:
                continue
            for cat, rx in CHAR_RULES:
                for m in rx.finditer(s):
                    label, val, unit = m.group(1), m.group(2), (m.group(3) or "")
                    if cat == "performance" and not unit and not re.search(r"SCOP|COP|SEER|EER|ETAS", label, re.I):
                        continue
                    # fiabilité élevée seulement si le nombre suit de près son libellé
                    close = len(label) <= 45
                    add(cat, label, val, unit, p["no"], s, "expression repérée dans le texte", "élevée" if close else "à vérifier")
            for m in DIM_RX.finditer(s):
                add("dimensions", "dimensions", re.sub(r"\s+", " ", m.group(1)), m.group(2), p["no"], s,
                    "motif « L x l x h »", "à vérifier")
            for m in DIM_LAB.finditer(s):
                add("dimensions", m.group(1), m.group(2), m.group(3), p["no"], s, "expression repérée dans le texte",
                    "élevée" if len(m.group(1)) <= 40 else "à vérifier")
            for m in IP_RX.finditer(s):
                add("indice de protection", m.group(1)[:2], m.group(1), "", p["no"], s, "motif IP / IK")
        # composition : couples « matériau … x % » sur les pages qui parlent de matériaux
        if MAT_PAGE.search(norm(text)):
            for ln in build_lines(p["words"]):
                segs = ln.segs
                for i, sg in enumerate(segs):
                    t = sg.text.strip()
                    if sg.kind == "text":
                        mm = MAT_PAIR.fullmatch(t)
                        if mm and len(mm.group(1).strip()) >= 2 and mm.group(1).strip()[:1].isupper():
                            add("composition / matériaux", mm.group(1), mm.group(2), "%", p["no"], t,
                                "couple « matériau – pourcentage » sur une même ligne")
                        elif i + 1 < len(segs) and segs[i + 1].kind == "pct" and 2 <= len(t) <= 50 and t[:1].isupper() \
                                and re.search(r"[A-Za-zÀ-ÿ]{2}", t) and segs[i + 1].x0 - sg.x1 < 160:
                            val = segs[i + 1].text.strip().rstrip("%").strip()
                            add("composition / matériaux", t, val, "%", p["no"], t + " " + segs[i + 1].text.strip(),
                                "couple « matériau – pourcentage » sur une même ligne")
    return out
