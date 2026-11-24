"""Interprétation des tableaux : indicateurs environnementaux, coefficients, tableaux divers.

Deux lectures indépendantes de chaque page sont confrontées :
  * lecture GÉOMÉTRIQUE (geometry.py) : position exacte des mots, filets du tableau ;
  * lecture IA (Docling / TableFormer) : structure reconnue par un modèle de vision.

Principes :
  * la valeur exportée est le texte lu dans le PDF, tel quel ; le nombre interprété est à côté ;
  * aucune valeur n'est calculée, complétée ou répartie ;
  * chaque valeur porte sa page, son cadre (bbox), le résultat de la double lecture et la
    liste des contrôles qui ont échoué. Une valeur douteuse est marquée « à vérifier ».
"""
from __future__ import annotations

import re
from statistics import median

from .geometry import furniture, geo_tables
from .semantics import (INDICATORS, NUM_IN_TEXT, classify_indicator, classify_phase, clean_unit, detect_scope, scope_is_mixed,
                        is_coef_context, looks_like_unit, norm, parse_number, squash)

UNIT_HEAD = re.compile(r"^(unite|unites|unit|units|unita|u\.?)$")
_NUMTOK = re.compile(r"\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")
_TRAIL_UNIT = re.compile(r"\s+((?:kg|g|MJ|m3|m³|mol|mole|kBq|CTU[eh]|kWh)\b[^|]{0,28})$")

SECTION_LABEL = re.compile(r"^(indicateurs?|indicators?|flux|inventory|inventaire|autres indicateurs|other indicators|"
                           r"impacts? environnementaux|environmental impacts?)\b")

# alertes qui ne remettent pas en cause la valeur elle-même
INFO_PREFIXES = ("en-têtes repris", "intitulé sur plusieurs lignes", "double lecture : pas d'équivalent",
                 "indicateur non reconnu", "double lecture : intitulé lu différemment")


# ----------------------------------------------------------------------------- grille

class Grid:
    def __init__(self, table: dict):
        self.t = table
        self.R, self.C = table["n_rows"], table["n_cols"]
        self.g = [[None] * self.C for _ in range(self.R)]
        for cell in table["cells"]:
            for r in range(cell["r"], min(self.R, cell["r"] + max(1, cell["rs"]))):
                for c in range(cell["c"], min(self.C, cell["c"] + max(1, cell["cs"]))):
                    if self.g[r][c] is None:
                        self.g[r][c] = cell

    def cell(self, r, c):
        return self.g[r][c]

    def text(self, r, c) -> str:
        cell = self.g[r][c]
        return cell["text"] if cell else ""

    def row_cells(self, r):
        seen, out = set(), []
        for c in range(self.C):
            cell = self.g[r][c]
            if cell is not None and id(cell) not in seen:
                seen.add(id(cell))
                out.append((c, cell))
        return out

    def to_rows(self) -> list[list[str]]:
        return [[self.text(r, c).replace("\n", " ") for c in range(self.C)] for r in range(self.R)]


def _kind(text: str) -> str:
    return parse_number(text)["kind"]


def _mixed_number(text: str):
    """Cellule « mots + un seul nombre » -> le nombre seul, sinon None."""
    toks = [m.group(0).strip() for m in NUM_IN_TEXT.finditer(text) if re.search(r"\d[.,]\d|[eE]", m.group(0))]
    if len(toks) == 1 and parse_number(toks[0])["kind"] == "number":
        return toks[0]
    return None


def _multi_numbers(text: str):
    parts = text.split()
    if len(parts) >= 2 and all(parse_number(p)["kind"] == "number" for p in parts):
        return parts
    return None


# ----------------------------------------------------------------------------- structure

def analyse_structure(grid: Grid) -> dict:
    R, C = grid.R, grid.C
    t = grid.t
    nnum = []
    for r in range(R):
        n = 0
        for _c, cell in grid.row_cells(r):
            k = _kind(cell["text"])
            if k == "number" or (k == "text" and _multi_numbers(cell["text"])):
                n += 1
        nnum.append(n)
    if t.get("engine") == "geo":
        body_start = t["header_rows"]
    else:
        body_start = next((r for r in range(R) if nnum[r] >= 1), R)
    header_rows = list(range(body_start))
    wide = max(2, int(0.6 * C + 0.5))
    col_head, sections_before = [], []
    for c in range(C):
        parts, last = [], None
        for r in header_rows:
            cell = grid.cell(r, c)
            if cell is None or not cell["text"].strip():
                continue
            if C > 3 and cell["cs"] >= wide:
                continue  # titre couvrant tout le tableau, pas un en-tête de colonne
            if cell is last:
                continue
            last = cell
            parts.append(cell["text"].replace("\n", " ").strip())
        col_head.append(" ".join(parts))
    for r in header_rows:
        for _c, cell in grid.row_cells(r):
            if C > 3 and cell["cs"] >= wide and cell["text"].strip():
                sections_before.append(cell["text"].strip())

    if t.get("roles"):
        roles = list(t["roles"])
    else:
        roles = []
        for c in range(C):
            kinds = {"number": 0, "percent": 0, "unit": 0, "text": 0, "na": 0, "empty": 0}
            for r in range(body_start, R):
                cell = grid.cell(r, c)
                txt = cell["text"] if cell is not None and cell["c"] == c else ""
                k = _kind(txt)
                if k == "text":
                    if _multi_numbers(txt) or (_mixed_number(txt) and len(txt) < 40):
                        k = "number"
                    elif looks_like_unit(txt):
                        k = "unit"
                elif k == "inequality":
                    k = "percent" if "%" in txt else "text"
                kinds[k] = kinds.get(k, 0) + 1
            filled = sum(v for k, v in kinds.items() if k != "empty")
            h = norm(col_head[c])
            if filled == 0:
                role = "empty"
            elif UNIT_HEAD.match(h) and kinds["number"] <= 0.3 * filled:
                role = "unit"
            elif kinds["number"] + kinds["na"] >= 0.5 * filled and kinds["number"] >= 1:
                role = "value"
            elif kinds["percent"] >= 0.5 * filled:
                role = "percent"
            elif kinds["unit"] >= 0.5 * filled:
                role = "unit"
            else:
                role = "text"
            roles.append(role)
    return {"body_start": body_start, "header_rows": header_rows, "col_head": col_head, "roles": roles,
            "nnum": nnum, "sections_before": sections_before}


def _row_label(grid: Grid, r: int, st: dict, first_val: int):
    label_parts, unit = [], ""
    for c in range(grid.C):
        role = st["roles"][c]
        cell = grid.cell(r, c)
        if cell is None or not cell["text"].strip() or cell["c"] != c:
            continue
        txt = cell["text"].replace("\n", " ").strip()
        if role == "unit":
            unit = unit or txt
        elif role == "text" and c < first_val:
            label_parts.append(txt)
        elif role == "text" and c > first_val and looks_like_unit(txt) and not unit:
            unit = txt
    return " ".join(label_parts).strip(), clean_unit(unit)


def interpret(table: dict) -> dict:
    """Structure + sémantique d'un tableau (sans encore produire de valeurs)."""
    grid = Grid(table)
    st = analyse_structure(grid)
    for c in range(grid.C):
        if st["roles"][c] == "value" and re.fullmatch(r"[%\s]+|pourcentage|percentage|part|share", norm(st["col_head"][c]) or "x"):
            st["roles"][c] = "percent"  # colonne de pourcentages dont les cellules n'ont pas le signe %
    value_cols = [c for c in range(grid.C) if st["roles"][c] == "value"]
    first_val = value_cols[0] if value_cols else grid.C
    meta = {m["r"]: m for m in table.get("row_meta", [])}
    body = []
    section = st["sections_before"][-1] if st["sections_before"] else ""
    for r in range(st["body_start"], grid.R):
        cells = grid.row_cells(r)
        if not any(cell["text"].strip() for _c, cell in cells):
            continue
        if st["nnum"][r] == 0 and table.get("engine") != "geo":
            texts = [cell["text"].strip() for _c, cell in cells if cell["text"].strip()]
            if len(set(texts)) == 1 and not any(_kind(grid.text(r, c)) == "na" for c in value_cols):
                section = texts[0]
                body.append({"r": r, "section_row": True, "label": texts[0]})
                continue
        label, unit = _row_label(grid, r, st, first_val)
        if not unit:
            mu = _TRAIL_UNIT.search(label)
            if mu and looks_like_unit(mu.group(1)):
                unit, label = clean_unit(mu.group(1)), label[: mu.start()].strip()
                meta.setdefault(r, {})["unit_split"] = True
        body.append({"r": r, "label": label, "unit": unit,
                     "section": meta.get(r, {}).get("section", "") or section, "meta": meta.get(r, {})})
    rows = [b for b in body if not b.get("section_row")]
    for b in rows:
        b["code"], b["method"] = classify_indicator(b["label"])
    phases = {c: classify_phase(st["col_head"][c]) for c in value_cols}
    col_ind = {c: classify_indicator(st["col_head"][c])[0] for c in value_cols}
    return {"grid": grid, "st": st, "value_cols": value_cols, "first_val": first_val, "body": body, "rows": rows,
            "phases": phases, "col_ind": col_ind,
            "n_ind_rows": sum(1 for b in rows if b["code"]),
            "n_phase_cols": sum(1 for c in value_cols if phases[c]),
            "n_ind_cols": sum(1 for c in value_cols if col_ind[c]),
            "has_units": sum(1 for b in rows if b.get("unit"))}


# ----------------------------------------------------------------------------- contexte

def table_context(doc: dict, table: dict) -> dict:
    """Texte situé juste avant le tableau (titre, phrase d'introduction)."""
    top = table["bbox"][1]
    before = [it for it in doc["items"] if it["page"] == table["page"] and it["bbox"][3] <= top + 8
              and it["label"] not in ("page_header", "page_footer", "footnote") and len(it["text"]) >= 8
              and parse_number(it["text"])["kind"] != "number"]
    before.sort(key=lambda it: (it["bbox"][3], it["bbox"][0]))
    near = [it["text"] for it in before[-3:]]
    extra = list(table.get("titles", [])) + list(table.get("label_head", []))
    texts = near + [t for t in extra if t not in near]
    title = ""
    for t in list(table.get("titles", []))[::-1] + near[::-1]:
        if 8 <= len(t) <= 200:
            title = t
            break
    # un texte qui ne cite qu'un seul périmètre (souvent le titre) l'emporte sur une phrase qui cite les deux
    # (« … à l'échelle de l'équipement … impacts de l'unité fonctionnelle multipliés par … »)
    found = [(s, scope_is_mixed(t)) for t in reversed(texts) for s in [detect_scope(t)] if s]
    scope = next((s for s, mixed in found if not mixed), found[0][0] if found else "")
    return {"title": title, "context": " ⏎ ".join(texts)[-700:], "scope": scope}


# ----------------------------------------------------------------------------- contrôles

def _words_in(words, box, pad=1.5):
    x0, y0, x1, y1 = box
    out = [w for w in words if x0 - pad <= (w[0] + w[2]) / 2 <= x1 + pad and y0 - pad <= (w[1] + w[3]) / 2 <= y1 + pad]
    out.sort(key=lambda w: (round(w[1] / 3), w[0]))
    return out


def ground_cell(page: dict, cell: dict) -> bool | None:
    """Le texte de la cellule est-il bien, à cet endroit, dans la couche texte du PDF ?"""
    if not cell.get("bbox"):
        return None
    want = squash(cell["text"])
    if not want:
        return None
    words = page["layer_words"]
    got = squash("".join(w[4] for w in _words_in(words, cell["bbox"])))
    if want == got or (want in got and len(got) <= len(want) + 6):
        return True
    w2, g2 = re.sub(r"[^0-9eE.,+\-]", "", want), re.sub(r"[^0-9eE.,+\-]", "", got)
    if w2 and w2 == g2:
        return True
    return want in squash("".join(w[4] for w in _words_in(words, cell["bbox"], pad=4)))


def row_sequence_ok(page: dict, cells: list[dict], table_bbox) -> bool | None:
    """Les nombres d'une ligne, lus de gauche à droite dans le PDF, sont-ils ceux des cellules ?"""
    boxes = [c["bbox"] for c in cells if c.get("bbox")]
    if len(boxes) < 2:
        return None
    y0, y1 = min(b[1] for b in boxes), max(b[3] for b in boxes)
    x0, x1 = min(b[0] for b in boxes), max(table_bbox[2], max(b[2] for b in boxes))
    words = [w for w in page["layer_words"]
             if y0 - 1 <= (w[1] + w[3]) / 2 <= y1 + 1 and x0 - 2 <= (w[0] + w[2]) / 2 <= x1 + 2]
    words.sort(key=lambda w: w[0])
    a = _NUMTOK.findall(" ".join(w[4] for w in words))
    b = _NUMTOK.findall(" ".join(c["text"] for c in sorted(cells, key=lambda c: c["bbox"][0])))
    if not a or not b:
        return None
    return squash("".join(a)) == squash("".join(b))


def _module_set(code: str) -> set[str]:
    out = set()
    for part in re.split(r"[,+&]", code or ""):
        m = re.fullmatch(r"([ABC])(\d)(?:-([ABC])?(\d))?", part.strip())
        if m:
            l, a, _l2, b = m.groups()
            for i in range(int(a), int(b or a) + 1):
                out.add(f"{l}{i}")
        elif part.strip() == "D":
            out.add("D")
    return out


def check_total(vals: list[dict]) -> str | None:
    """Total annoncé vs somme des phases présentes. Sert uniquement d'alerte, jamais de correction."""
    total = [v for v in vals if v["etape"] == "Total" and v["valeur_num"] is not None]
    if len(total) != 1:
        return None
    parts = []
    for v in vals:
        if v["etape"] in ("Total", ""):
            continue
        if v["valeur_num"] is None:
            return None
        ms = _module_set(v["module"] or v["module_deduit"])
        if ms:
            parts.append((ms, v))
    if not parts:
        return None
    top = [(ms, v) for ms, v in parts if not any(ms < other for other, _ in parts)]
    seen, uniq = [], []
    for ms, v in top:
        if ms not in seen:
            seen.append(ms)
            uniq.append((ms, v))
    covered = set().union(*[ms for ms, _ in uniq])
    if not ({"A1", "A2", "A3"} <= covered and any(m.startswith("C") for m in covered)):
        return None
    tot = total[0]["valeur_num"]
    s_no_d = sum(v["valeur_num"] for ms, v in uniq if ms != {"D"})
    s_d = sum(v["valeur_num"] for ms, v in uniq)
    scale = max(abs(tot), max(abs(v["valeur_num"]) for _, v in uniq), 1e-300)
    gap = min(abs(s_no_d - tot), abs(s_d - tot)) / scale
    if gap > 0.03:
        return f"total ≠ somme des phases présentes (écart {gap * 100:.0f} %)"
    return None


# ----------------------------------------------------------------------------- double lecture

def _inside(box, x, y, pad=1.0):
    return box[0] - pad <= x <= box[2] + pad and box[1] - pad <= y <= box[3] + pad


def build_second_reading(interps: list[dict]) -> dict:
    """Index des cellules de valeurs vues par la lecture IA : page -> [cellule interprétée]."""
    idx: dict[int, list] = {}
    for it in interps:
        t, grid, st = it["table"], it["grid"], it["st"]
        lab = {b["r"]: b for b in it["rows"]}
        for r, b in lab.items():
            for c in it["value_cols"]:
                cell = grid.cell(r, c)
                if cell is None or not cell.get("bbox") or not cell["text"].strip():
                    continue
                idx.setdefault(t["page"], []).append({
                    "bbox": cell["bbox"], "text": cell["text"], "label": b["label"], "code": b["code"],
                    "phase": it["phases"].get(c) or {}, "head": st["col_head"][c]})
    return idx


def compare_readings(second: dict, page: int, bbox, text: str, code: str, label: str, phase: dict) -> str:
    if not bbox:
        return ""
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    cands = [c for c in second.get(page, []) if _inside(c["bbox"], cx, cy)]
    if not cands:
        return "pas d'équivalent"
    c = min(cands, key=lambda c: (c["bbox"][2] - c["bbox"][0]) * (c["bbox"][3] - c["bbox"][1]))
    if squash(text) not in squash(c["text"]):
        return f"valeur lue différemment (« {c['text'][:24]} »)"
    if squash(c["text"]) != squash(text) and len(squash(c["text"])) > len(squash(text)) + 4:
        return "cellule découpée différemment"
    p2 = c["phase"]
    if p2 and phase and (p2.get("etape", ""), p2.get("module", "")) != (phase.get("etape", ""), phase.get("module", "")):
        return f"phase lue différemment (« {c['head'][:30]} »)"
    if c["code"] != code:
        return f"indicateur lu différemment (« {c['label'][:40]} »)"
    if squash(norm(c["label"])) != squash(norm(label)):
        return "intitulé lu différemment"
    return "concordante"


# ----------------------------------------------------------------------------- extraction

def _covered(dt: dict, geos: list[dict]) -> bool:
    """Un tableau lu par l'IA est-il déjà couvert par un tableau de la lecture géométrique ?"""
    cells = [c for c in dt["cells"] if c.get("bbox") and _kind(c["text"]) == "number"]
    if not cells:
        return False
    hit = 0
    for c in cells:
        cx, cy = (c["bbox"][0] + c["bbox"][2]) / 2, (c["bbox"][1] + c["bbox"][3]) / 2
        if any(g["page"] == dt["page"] and _inside(g["bbox"], cx, cy, pad=3) for g in geos):
            hit += 1
    return hit >= 0.5 * len(cells)


_ADMIN_RX = re.compile(r"regles? de redaction|drafting rules|complete par|supplemented by|\bp[cs]r\b|enregistrement|registration|"
                       r"habilitation|accreditation|date d.edition|date of issue|duree de validite|validity period")


def _classify(it: dict, ctx: dict, prev_env) -> tuple[str, bool]:
    st, value_cols = it["st"], it["value_cols"]
    ctx_all = " ".join([ctx["context"], " ".join(st["col_head"])])
    coef_ctx = is_coef_context(ctx_all)
    unit_ok = it["has_units"] >= max(1, it["n_ind_rows"] // 2)
    if not value_cols:
        return "autre", False
    # le cartouche administratif de la fiche (règles PCR/PSR, enregistrement, dates) n'est pas un tableau de données
    labels = [norm(str(b_.get("label") or "")) for b_ in it["rows"]]
    if labels and sum(1 for l in labels if _ADMIN_RX.search(l)) >= 0.5 * len(labels):
        return "autre", False
    # sans unités, des valeurs « simples » (1,1 ; 0.74) sont des ratios, pas des impacts
    grid = it["grid"]
    vals = [grid.text(b["r"], c) for b in it["rows"] for c in value_cols if grid.text(b["r"], c).strip()]
    sci = sum(1 for v in vals if re.search(r"[eE][-+]?\d", v))
    looks_impacts = unit_ok or (bool(vals) and sci >= 0.5 * len(vals))
    if it["n_ind_rows"] >= 2 and it["n_phase_cols"] >= 1 and looks_impacts and (unit_ok or not coef_ctx):
        return "environnement", False
    if it["n_ind_rows"] >= 1 and it["n_phase_cols"] >= 2 and unit_ok and len(it["rows"]) <= 2:
        return "environnement", False  # tableau ne déclarant qu'un ou deux indicateurs
    no_head = not any(h.strip() for h in (st["col_head"][c] for c in value_cols))
    same_page = prev_env is not None and it["table"]["page"] == prev_env["page"]
    if it["n_ind_rows"] >= (1 if same_page else 2) and it["n_phase_cols"] == 0 and prev_env and not coef_ctx and no_head \
            and looks_impacts and len(value_cols) == len(prev_env["value_cols"]) \
            and it["table"]["page"] - prev_env["page"] in (0, 1):
        return "environnement", True
    if it["n_ind_rows"] >= 2 and it["n_phase_cols"] >= 1 and not looks_impacts:
        return "coefficients", False
    if coef_ctx or it["n_ind_cols"] >= 3:
        return "coefficients", False
    return "autre", False


def extract_tables(doc: dict) -> dict:
    pages = {p["no"]: p for p in doc["pages"]}
    geos = []
    skip = furniture(doc["pages"])
    for p in doc["pages"]:
        try:
            geos.extend(geo_tables(p, skip))
        except Exception as e:  # la lecture géométrique ne doit jamais bloquer un document
            doc.setdefault("_errors", []).append(f"lecture géométrique page {p['no']}: {e}")
    d_interps = []
    for t in doc["tables"]:
        if t["n_rows"] and t["n_cols"]:
            it = interpret(t)
            it["table"] = t
            d_interps.append(it)
    second = build_second_reading(d_interps)
    geo_values = {}
    for g in geos:
        for c in g["cells"]:
            if c["r"] >= g["header_rows"] and c["c"] >= 2 and c.get("bbox"):
                geo_values.setdefault(g["page"], []).append(c)

    g_interps = []
    for g in geos:
        it = interpret(g)
        it["table"] = g
        g_interps.append(it)

    # ---- choix du lecteur principal de chaque tableau
    chosen = []
    prev_env = None
    all_its = sorted(g_interps + d_interps, key=lambda it: (it["table"]["page"], it["table"]["bbox"][1],
                                                           0 if it["table"].get("engine") == "geo" else 1))
    kinds = {}
    for it in all_its:
        ctx = table_context(doc, it["table"])
        kind, inherited = _classify(it, ctx, prev_env if it["table"].get("engine") == "geo" else None)
        it["ctx"], it["kind"], it["inherited"] = ctx, kind, inherited
        if it["table"].get("engine") == "geo" and kind == "environnement":
            if not inherited:
                prev_env = {"value_cols": it["value_cols"], "phases": dict(it["phases"]),
                            "col_head": list(it["st"]["col_head"]), "page": it["table"]["page"],
                            "scope": ctx["scope"], "title": ctx["title"]}
            else:
                for c_new, c_old in zip(it["value_cols"], prev_env["value_cols"]):
                    it["phases"][c_new] = prev_env["phases"][c_old]
                    it["st"]["col_head"][c_new] = prev_env["col_head"][c_old]
                ctx["scope"] = ctx["scope"] or prev_env["scope"]
                ctx["title"] = prev_env["title"]
                prev_env["page"] = it["table"]["page"]
    geo_env = [it for it in g_interps if it["kind"] == "environnement"]
    for it in g_interps:
        if it["kind"] == "environnement":
            chosen.append(it)
    for it in d_interps:
        t = it["table"]
        if _covered(t, [g["table"] for g in geo_env]):
            continue
        if it["kind"] == "environnement" and _covered(t, [g["table"] for g in g_interps]):
            continue  # déjà lu par la géométrie (éventuellement en plusieurs blocs)
        chosen.append(it)
    for it in g_interps:
        if it["kind"] != "environnement":
            # tableau numérique non environnemental : la lecture IA gère mieux les cellules fusionnées ;
            # la lecture géométrique n'est gardée que si l'IA n'a rien vu à cet endroit
            t = it["table"]
            if not any(d["table"]["page"] == t["page"] and _covered(d["table"], [t]) for d in d_interps):
                chosen.append(it)
    chosen.sort(key=lambda it: (it["table"]["page"], it["table"]["bbox"][1], it["table"]["bbox"][0]))

    env_rows, coef_rows, raw_tables, warnings = [], [], [], []
    prev_d_env = None
    for ti, it in enumerate(chosen):
        table, grid, st, ctx = it["table"], it["grid"], it["st"], it["ctx"]
        engine = "géométrique" if table.get("engine") == "geo" else "IA (TableFormer)"
        page = pages[table["page"]]
        tid = f"T{ti + 1:02d}"
        value_cols, phases, kind, inherited = it["value_cols"], it["phases"], it["kind"], it["inherited"]
        if table.get("engine") != "geo" and kind != "environnement" and prev_d_env:
            k2, inh2 = _classify(it, ctx, prev_d_env)
            if inh2:
                kind, inherited = k2, True
                for c_new, c_old in zip(value_cols, prev_d_env["value_cols"]):
                    phases[c_new] = prev_d_env["phases"][c_old]
                    st["col_head"][c_new] = prev_d_env["col_head"][c_old]
                ctx["scope"] = ctx["scope"] or prev_d_env["scope"]
        if kind == "environnement" and table.get("engine") != "geo" and not inherited:
            prev_d_env = {"value_cols": value_cols, "phases": dict(phases), "col_head": list(st["col_head"]),
                          "page": table["page"], "scope": ctx["scope"], "title": ctx["title"]}
        for a in table.get("alerts", []):
            warnings.append({"page": table["page"], "table_id": tid, "message": a})
        raw_tables.append({"table_id": tid, "page": table["page"], "type": kind, "lecteur": engine,
                           "titre": ctx["title"], "contexte": ctx["context"], "ocr": table["ocr"],
                           "bbox": table["bbox"], "n_lignes": grid.R, "n_colonnes": grid.C,
                           "cellules": grid.to_rows(), "entetes": st["col_head"], "roles": st["roles"],
                           "debut_donnees": st["body_start"]})

        if kind == "environnement":
            col_x = {}
            for c in value_cols:
                xs = [(grid.cell(b["r"], c)["bbox"][0] + grid.cell(b["r"], c)["bbox"][2]) / 2 for b in it["rows"]
                      if grid.cell(b["r"], c) is not None and grid.cell(b["r"], c).get("bbox")
                      and grid.cell(b["r"], c)["c"] == c and grid.cell(b["r"], c)["cs"] == 1]
                if len(xs) >= 3:
                    col_x[c] = median(xs)
            col_gap = None
            if len(col_x) >= 2:
                xs = sorted(col_x.values())
                col_gap = min(b_ - a_ for a_, b_ in zip(xs, xs[1:]))
            amb_cols = set(table.get("ambiguous_cols", []))

            for b in it["rows"]:
                r = b["r"]
                code, method, label, unit = b["code"], b["method"], b["label"], b["unit"]
                meta = b.get("meta", {})
                row_alerts = []
                if table["ocr"] and unit:
                    fixed = re.sub(r"C[Oo0][,zZ₂2]?(?=\s|$)", "CO2", unit) if re.search(r"\bkg\s?C[Oo0]", unit) else unit
                    if fixed != unit:
                        row_alerts.append(f"unité corrigée après OCR (lu : « {unit} »)")
                        unit = fixed
                if meta.get("unit_split"):
                    row_alerts.append("unité séparée de l'intitulé")
                if not label:
                    row_alerts.append("intitulé de ligne absent")
                elif not code:
                    row_alerts.append("indicateur non reconnu (intitulé conservé tel quel)")
                if not unit:
                    row_alerts.append("unité absente")
                if label and SECTION_LABEL.match(norm(label)) and not code:
                    row_alerts.append("valeurs portées par une ligne de titre de section : présentation anormale, rattachement à vérifier")
                if meta.get("empty"):
                    row_alerts.append("ligne sans aucune valeur dans le document")
                if meta.get("ambiguous"):
                    row_alerts.append("rattachement de l'intitulé à la ligne incertain")
                elif meta.get("multi") and not meta.get("ruled"):
                    row_alerts.append("intitulé sur plusieurs lignes reconstitué sans filets")
                if meta.get("stray"):
                    row_alerts.append("texte non interprété dans la ligne : « %s »" % " ".join(meta["stray"])[:60])
                vals, seq_cells = [], []
                pending_split = None
                for c in value_cols:
                    cell = grid.cell(r, c)
                    ph = phases.get(c) or {}
                    head = st["col_head"][c]
                    alerts = list(row_alerts)
                    txt = cell["text"].strip() if cell is not None and cell["c"] == c else ""
                    bbox = cell.get("bbox") if cell is not None else None
                    split_here = False
                    if pending_split is not None and not txt:
                        txt, split_here = pending_split, True
                    elif cell is not None and cell["c"] != c:
                        pending_split = None
                        continue  # cellule fusionnée déjà traitée
                    pending_split = None
                    multi = _multi_numbers(txt) if txt else None
                    if multi and len(multi) == 2 and not split_here:
                        k = value_cols.index(c)
                        nxt = value_cols[k + 1] if k + 1 < len(value_cols) else None
                        if nxt is not None and not grid.text(r, nxt).strip():
                            txt, pending_split, split_here = multi[0], multi[1], True
                    if split_here:
                        alerts.append("deux valeurs lues dans une même cellule : répartition sur les colonnes à vérifier")
                    p = parse_number(txt)
                    value_text = txt
                    if p["kind"] == "text" and txt:
                        mixed = _mixed_number(txt)
                        if mixed:
                            p, value_text = parse_number(mixed), mixed
                            alerts.append(f"cellule mêlant texte et valeur (« {txt[:40]} »)")
                        else:
                            alerts.append("valeur non numérique")
                    elif p["kind"] in ("percent", "inequality") and txt:
                        alerts.append("valeur non numérique")
                    if cell is not None and cell["cs"] > 1 and txt:
                        alerts.append("cellule couvrant plusieurs colonnes")
                    if not ph:
                        alerts.append("phase non identifiée (en-tête : « %s »)" % head[:50] if head else "colonne sans en-tête")
                    if c in amb_cols:
                        alerts.append("en-tête de colonne ambigu (couvre plusieurs colonnes)")
                    status = "ok"
                    if not txt:
                        status = "manquante"
                        alerts.append("cellule vide")
                    elif p["kind"] == "na":
                        status = "non déclarée"
                    dl = ""
                    if txt and table["ocr"]:
                        alerts.append("valeur lue par OCR (pas de couche texte)")
                        orig = (page.get("ocr_fixes") or {}).get(txt.strip())
                        if orig:
                            alerts.append(f"chiffre corrigé après OCR (lu : « {orig} ») — à contrôler sur le PDF")
                    if txt and not split_here and cell is not None:
                        if not table["ocr"] and ground_cell(page, cell) is False:
                            alerts.append("non confirmée dans la couche texte du PDF")
                        if table.get("engine") == "geo":
                            dl = compare_readings(second, table["page"], bbox, value_text, code, label, ph)
                            if dl.startswith(("valeur lue", "phase lue")):
                                alerts.append("double lecture : " + dl)
                            elif dl.startswith("indicateur lu"):
                                # la lecture géométrique fait foi quand l'intitulé est sur la ligne des valeurs
                                if meta.get("multi") and not meta.get("ruled"):
                                    alerts.append("double lecture : " + dl)
                        else:
                            dl = "lecture IA seule"
                            alerts.append("tableau lu par un seul lecteur (IA), non recoupé par la géométrie")
                    if c in col_x and bbox and col_gap and cell is not None and cell["cs"] == 1 and txt and not split_here:
                        cx = (bbox[0] + bbox[2]) / 2
                        if abs(cx - col_x[c]) > max(0.45 * col_gap, 8):
                            alerts.append("position horizontale inhabituelle : décalage de colonne possible")
                    if inherited:
                        alerts.append("en-têtes repris du tableau précédent (suite de tableau)")
                    v = {
                        "table_id": tid, "page": table["page"], "ligne": r + 1, "colonne": c + 1,
                        "section": b.get("section", ""), "indicateur_original": label, "indicateur_code": code,
                        "indicateur_normalise": INDICATORS[code][0] if code else "", "reconnaissance": method,
                        "unite": unit, "phase_originale": head, "module": ph.get("module", ""),
                        "module_deduit": ph.get("module_deduit", ""), "etape": ph.get("etape", ""),
                        "valeur_texte": value_text, "valeur_num": p["num"], "notes": "; ".join(p["notes"]),
                        "perimetre": ctx["scope"], "titre_tableau": ctx["title"], "contexte": ctx["context"],
                        "source": "OCR" if table["ocr"] else "texte", "lecteur": engine, "double_lecture": dl,
                        "statut": status, "alertes": alerts, "bbox": bbox,
                    }
                    vals.append(v)
                    if cell is not None and txt and not split_here:
                        seq_cells.append(cell)
                if not table["ocr"] and table.get("engine") != "geo" and seq_cells:
                    all_cells = [cell for _c, cell in grid.row_cells(r) if cell.get("bbox") and cell["c"] >= it["first_val"]
                                 and cell["rs"] == 1]
                    if row_sequence_ok(page, all_cells, table["bbox"]) is False:
                        for v in vals:
                            if v["valeur_texte"]:
                                v["alertes"].append("ordre des valeurs de la ligne non confirmé dans la couche texte")
                msg = check_total(vals)
                if msg:
                    for v in vals:
                        if v["valeur_texte"]:
                            v["alertes"].append(msg)
                env_rows.extend(vals)

        elif kind == "coefficients":
            gv = geo_values.get(table["page"], [])
            for b in it["rows"]:
                r = b["r"]
                keys, last_keys, prev_was_value = {}, {}, True
                for c in range(grid.C):
                    cell = grid.cell(r, c)
                    role = st["roles"][c]
                    txt = cell["text"].strip() if cell is not None else ""
                    if role != "value":
                        if role in ("text", "unit") and txt:
                            if prev_was_value:
                                keys = {}
                            keys[st["col_head"][c] or f"colonne {c + 1}"] = txt.replace("\n", " ")
                            prev_was_value = False
                        continue
                    prev_was_value = True
                    if cell is None or cell["c"] != c or not txt:
                        continue
                    use = keys or last_keys
                    last_keys = use
                    p = parse_number(txt)
                    alerts = []
                    if p["kind"] not in ("number", "na"):
                        alerts.append("valeur non numérique")
                    if table["ocr"]:
                        alerts.append("valeur lue par OCR (pas de couche texte)")
                    elif ground_cell(page, cell) is False:
                        alerts.append("non confirmée dans la couche texte du PDF")
                    if not use:
                        alerts.append("clé de ligne absente (cellule fusionnée possible)")
                    dl = ""
                    if table.get("engine") != "geo" and cell.get("bbox"):
                        bb = cell["bbox"]
                        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
                        same = [g for g in gv if _inside(g["bbox"], cx, cy, pad=2) or _inside(bb, (g["bbox"][0] + g["bbox"][2]) / 2,
                                                                                               (g["bbox"][1] + g["bbox"][3]) / 2, pad=2)]
                        if not same:
                            dl = "pas d'équivalent"
                        elif any(squash(g["text"]) == squash(txt) for g in same):
                            dl = "concordante"
                        else:
                            dl = "valeur lue différemment (« %s »)" % same[0]["text"][:20]
                            alerts.append("double lecture : " + dl)
                    head = st["col_head"][c]
                    ph_col = classify_phase(head)
                    ph_row_txt = next((v for v in use.values() if classify_phase(v)), "")
                    ph = ph_col or (classify_phase(ph_row_txt) if ph_row_txt else {})
                    icode = it["col_ind"].get(c) or next(
                        (classify_indicator(v)[0] for v in use.values() if classify_indicator(v)[0]), "")
                    coef_rows.append({
                        "table_id": tid, "page": table["page"], "ligne": r + 1, "colonne": c + 1,
                        "titre_tableau": ctx["title"], "contexte": ctx["context"],
                        "cles_ligne": "; ".join(f"{k} = {v}" for k, v in use.items()), "cles": dict(use),
                        "entete_colonne": head, "indicateur_code": icode,
                        "phase_originale": ph_row_txt or (head if ph_col else ""),
                        "module": ph.get("module", ""), "module_deduit": ph.get("module_deduit", ""),
                        "etape": ph.get("etape", ""), "valeur_texte": txt, "valeur_num": p["num"],
                        "notes": "; ".join(p["notes"]), "source": "OCR" if table["ocr"] else "texte",
                        "lecteur": engine, "double_lecture": dl, "alertes": alerts, "bbox": cell.get("bbox"),
                    })

    for v in env_rows:
        v["fiabilite"] = reliability(v)
    for v in coef_rows:
        v["fiabilite"] = reliability(v)
    return {"indicateurs": env_rows, "coefficients": coef_rows, "tableaux": raw_tables, "avertissements": warnings}


def reliability(v: dict) -> str:
    """« élevée » si aucun contrôle n'a échoué ; sinon « à vérifier » (ou « manquante »)."""
    if v.get("statut") == "manquante":
        return "manquante"
    blocking = [a for a in v["alertes"] if not a.startswith(INFO_PREFIXES)]
    return "à vérifier" if blocking else "élevée"
