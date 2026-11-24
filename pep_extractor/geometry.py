"""Lecture géométrique des tableaux numériques.

Second moteur, indépendant de tout modèle d'IA : il reconstruit les tableaux de valeurs à
partir de la position exacte de chaque mot dans le PDF (ou de chaque fragment OCR).

  * une LIGNE de tableau = les valeurs posées sur une même ligne de base ;
  * une COLONNE = les valeurs dont les emprises horizontales se recouvrent ;
  * un EN-TÊTE = les mots situés au-dessus d'une colonne ;
  * un INTITULÉ = le texte à gauche des valeurs, sur la même ligne, complété par les lignes
    de texte voisines (délimitées par les filets du tableau quand ils existent).

Ce moteur ne « devine » rien : quand un rattachement est ambigu il le signale.
"""
from __future__ import annotations

import re
from statistics import median

from .semantics import classify_phase, looks_like_unit, norm, parse_number

SIGNS = {"-", "<", ">", "–", "−", "+", "≤", "≥", "~", "≈"}
FOOT = re.compile(r"^(\(?\*+\)?|\(\d\))$")
SECTION_RX = re.compile(r"^(indicateurs?|indicators?|flux|inventory|inventaire|autres?|others?|impacts?|mandatory|"
                        r"optional|optionnels?|obligatoires?|additional|additionnels?|environmental|categories?|"
                        r"resource use|waste|output flows|utilisation des ressources$|dechets$)\b")
NOTE_RX = re.compile(r"^(\*|\(\d\)|\(\*|note\b|nb\b|n\.b\.|source\b|pep ecopassport)")
GROUP_RX = re.compile(r"^(GWP|EP|ADP|PE|PENR|PER)$")
STRICT_UNIT = re.compile(r"^(kg|g|MJ|m3|m³|m2|mol|mole|kWh|CTU[eh]?|kBq|-)(\s|$|\.)")
UNIT_HEAD = re.compile(r"^(unite|unites|unit|units|unita)$")


def _is_num(t: str) -> bool:
    return parse_number(t)["kind"] == "number" and bool(re.search(r"\d", t))


def _is_pct(t: str) -> bool:
    return t.strip().endswith("%") and bool(re.search(r"\d", t))


class Seg:
    __slots__ = ("x0", "y0", "x1", "y1", "text", "words", "kind")

    def __init__(self, w):
        self.x0, self.y0, self.x1, self.y1, self.text = w[0], w[1], w[2], w[3], w[4]
        self.words = [w]
        self.kind = ""

    def add(self, w):
        self.x1 = max(self.x1, w[2])
        self.y0, self.y1 = min(self.y0, w[1]), max(self.y1, w[3])
        self.text += " " + w[4]
        self.words.append(w)

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def bbox(self):
        return [round(self.x0, 1), round(self.y0, 1), round(self.x1, 1), round(self.y1, 1)]


class Line:
    def __init__(self, w):
        self.y0, self.y1 = w[1], w[3]
        self.words = [w]
        self.segs: list[Seg] = []

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def h(self):
        return self.y1 - self.y0


def build_lines(words: list) -> list[Line]:
    """Regroupe les mots en lignes de texte (les indices/exposants rejoignent leur ligne)."""
    ws = [w for w in words if w[4].strip() and w[3] > w[1] and w[2] > w[0]]
    if not ws:
        return []
    hs = sorted(w[3] - w[1] for w in ws)
    hmed = hs[len(hs) // 2]
    # les mots de hauteur normale d'abord, pour que la bande de ligne soit fiable
    ws.sort(key=lambda w: (abs((w[3] - w[1]) - hmed) > 0.4 * hmed, w[1], w[0]))
    lines: list[Line] = []
    for w in ws:
        hw, cyw = w[3] - w[1], (w[1] + w[3]) / 2
        best, best_d = None, 1e9
        for ln in lines:
            ov = min(w[3], ln.y1) - max(w[1], ln.y0)
            if ov <= 0:
                continue
            d = abs(cyw - ln.cy)
            if hw >= 0.75 * ln.h:
                ok = d <= 0.3 * ln.h   # même ligne de base : deux lignes serrées restent distinctes
            else:
                ok = ov >= 0.6 * hw    # indice / exposant
            if ok and d < best_d:
                best, best_d = ln, d
        if best is not None:
            best.words.append(w)
        else:
            lines.append(Line(w))
    lines.sort(key=lambda l: l.cy)
    for ln in lines:
        ln.words.sort(key=lambda w: w[0])
        ln.segs = _segments(ln)
    return lines


def _segments(ln: Line) -> list[Seg]:
    thr = 0.45 * max(ln.h, 4.0)
    segs: list[Seg] = []
    for w in ln.words:
        t = w[4].strip()
        if segs:
            s = segs[-1]
            gap = w[0] - s.x1
            st = s.text.strip()
            s_num, w_num = _is_num(st) or _is_pct(st), _is_num(t) or _is_pct(t)
            join = gap < thr
            if join:
                if s_num and w_num:
                    join = False
                elif s_num and not w_num:
                    join = bool(FOOT.match(t)) or t == "%" or bool(re.match(r"^[.,]\d", t) and re.fullmatch(r"[-+]?\d+", st)) \
                        or bool(re.fullmatch(r"[eE][-+]?\d+", t))
                elif w_num and not s_num:
                    join = st in SIGNS or bool(re.fullmatch(r"[-+]?\d+[.,]?", st))
            # un nombre scindé (« 3 » + « .48E+01 ») se recolle même avec un écart un peu plus grand
            if not join and gap < 1.2 * thr and re.fullmatch(r"[-+]?\d+", st) and re.match(r"^[.,]\d", t):
                join = True
            # « kgCO2 » + « eq. » : une unité coupée par un espace un peu large (positions OCR) reste une seule unité
            if not join and gap < 3 * thr and re.fullmatch(r"[eé]q(uiv)?\.?", t, re.I) and not s_num \
                    and re.match(r"^(kg|g|mol|mole|m3|m³|CTU|kBq|MJ)", st) and len(st) <= 14:
                join = True
            if join:
                s.add(w)
                continue
        segs.append(Seg(w))
    for s in segs:
        t = s.text.strip()
        if _is_pct(t) or (t[:1] in "<>" and "%" in t):
            s.kind = "pct"
        elif _is_num(t):
            s.kind = "num"
        else:
            s.kind = "text"
    return segs


# ----------------------------------------------------------------------------- blocs numériques

def _hit(s, c) -> bool:
    """Le segment s appartient-il à la colonne c ? Un simple frôlement (colonnes serrées, positions OCR interpolées)
    ne compte pas : il faut un recouvrement d'au moins 20 % du plus étroit des deux."""
    ov = min(s.x1, c[1]) - max(s.x0, c[0])
    return ov > 0.2 * min(s.x1 - s.x0, c[1] - c[0])


class Block:
    def __init__(self):
        self.rows: list[Line] = []
        self.cols: list[list[float]] = []  # [x0, x1]

    def fit(self, nums: list[Seg]) -> float:
        if not self.cols:
            return 1.0
        ok = sum(1 for s in nums if any(_hit(s, c) for c in self.cols))
        return ok / len(nums)

    def add(self, ln: Line, nums: list[Seg]):
        self.rows.append(ln)
        for s in nums:
            hit = [c for c in self.cols if _hit(s, c)]
            if not hit:
                self.cols.append([s.x0, s.x1])
            else:
                h = max(hit, key=lambda c: min(s.x1, c[1]) - max(s.x0, c[0]))
                h[0], h[1] = min(h[0], s.x0), max(h[1], s.x1)
        self.cols.sort()


def _header_like(ln: Line) -> bool:
    n = sum(1 for s in ln.segs if s.kind == "text" and classify_phase(s.text))
    return n >= 2


def _prose_between(ln: Line, nums: list[Seg]) -> bool:
    """Des mots (hors unités et renvois) entre les nombres : c'est une phrase, pas une ligne de tableau."""
    x0, x1 = nums[0].x1, nums[-1].x0
    for s in ln.segs:
        if s.kind == "text" and s.x0 > x0 and s.x1 < x1:
            t = s.text.strip()
            if not looks_like_unit(t) and not FOOT.match(t) and parse_number(t)["kind"] != "na" and len(t) > 2:
                return True
    return False


def _is_prose(ln: Line) -> bool:
    segs = [s for s in ln.segs if s.kind == "text"]
    if not segs:
        return False
    widest = max(len(s.text.split()) for s in segs)
    last = segs[-1].text.strip()
    return widest >= 7 or (widest >= 4 and last.endswith((".", ":", ";")))


def find_blocks(lines: list[Line]) -> list[Block]:
    blocks: list[Block] = []
    cur: Block | None = None
    for ln in lines:
        nums = [s for s in ln.segs if s.kind == "num"]
        if len(nums) >= 2 and _prose_between(ln, nums):
            nums = []
        if len(nums) >= 2:
            if cur is not None:
                gap = ln.y0 - cur.rows[-1].y1
                bridging = any(sum(1 for c in cur.cols if _hit(s, c)) > 1 for s in nums)
                if cur.fit(nums) >= 0.6 and gap <= 7.0 * max(ln.h, cur.rows[-1].h) and not bridging:
                    cur.add(ln, nums)
                    continue
                blocks.append(cur)
            cur = Block()
            cur.add(ln, nums)
        elif cur is not None and _header_like(ln):
            blocks.append(cur)
            cur = None
    if cur is not None:
        blocks.append(cur)
    # seconde passe : lignes n'ayant qu'UNE valeur, situées à l'intérieur d'un bloc et alignées sur une colonne
    for b in blocks:
        if len(b.rows) < 2:
            continue
        ids = set(id(r) for r in b.rows)
        y0, y1 = b.rows[0].cy, b.rows[-1].cy
        add = []
        for ln in lines:
            if id(ln) in ids or not (y0 < ln.cy < y1):
                continue
            nums = [s for s in ln.segs if s.kind == "num"]
            if len(nums) == 1 and any(min(nums[0].x1, c[1]) - max(nums[0].x0, c[0]) > 0.6 * (nums[0].x1 - nums[0].x0) for c in b.cols):
                right_text = [s for s in ln.segs if s.kind == "text" and s.x0 > b.cols[0][0] and not looks_like_unit(s.text)
                              and parse_number(s.text)["kind"] != "na" and not FOOT.match(s.text.strip())]
                if not right_text:
                    add.append(ln)
        if add:
            b.rows = sorted(b.rows + add, key=lambda l: l.cy)
    out = []
    for b in blocks:
        # une colonne doit être portée par plusieurs lignes (sinon c'est un nombre isolé dans un intitulé)
        need = 1 if len(b.rows) < 3 else max(2, int(0.2 * len(b.rows)))
        keep = []
        for c in b.cols:
            sup = sum(1 for ln in b.rows if any(s.kind == "num" and _hit(s, c) for s in ln.segs))
            if sup >= need:
                keep.append(c)
        b.cols = keep
        if len(b.cols) >= 2 and len(b.rows) >= 2:
            out.append(b)
        elif len(b.cols) >= 3 and len(b.rows) == 1:
            out.append(b)  # tableau d'une seule ligne (un seul indicateur déclaré)
    return out


def _col_of(cols, s: Seg):
    best, best_ov = None, 0.0
    for i, c in enumerate(cols):
        ov = min(s.x1, c[1]) - max(s.x0, c[0])
        if ov > best_ov:
            best, best_ov = i, ov
    return best


# ----------------------------------------------------------------------------- tableau

def _rulings(hlines, x0, x1, y0, y1):
    """Filets horizontaux traversant la zone des intitulés/valeurs entre y0 et y1."""
    ys = sorted(h[0] for h in hlines if y0 - 2 <= h[0] <= y1 + 2 and min(h[2], x1) - max(h[1], x0) >= 0.5 * (x1 - x0))
    out = []
    for y in ys:
        if not out or y - out[-1] > 2.0:
            out.append(y)
    return out


def block_to_table(page: dict, lines: list[Line], b: Block, prev_bottom: float, next_top: float) -> dict | None:
    cols = b.cols
    ncol = len(cols)
    vx0, vx1 = cols[0][0], cols[-1][1]
    rows = b.rows
    hmed = median(r.h for r in rows)
    top, bottom = rows[0].y0, rows[-1].y1
    alerts_table: list[str] = []

    # ---- zones de colonnes : chaque colonne de valeurs possède une bande verticale (avec sa colonne de %)
    centers = [(c[0] + c[1]) / 2 for c in cols]
    pitch = min((b_ - a_) for a_, b_ in zip(centers, centers[1:])) if ncol > 1 else 50.0
    ext = [c[1] for c in cols]
    for ln in rows:
        for sg in ln.segs:
            if sg.kind == "pct":
                left_cols = [i for i, c in enumerate(cols) if c[1] <= sg.x0 + 1]
                if left_cols:
                    i = left_cols[-1]
                    if i == ncol - 1 or sg.x1 <= cols[i + 1][0] + 1:
                        ext[i] = max(ext[i], sg.x1)
    text_right = max([sg.x1 for ln in rows for sg in ln.segs if sg.kind == "text" and sg.x1 < cols[0][0]] + [0.0])
    span_y = max(bottom - top, hmed)
    vl = [v for v in page.get("vlines", []) if min(v[2], bottom) - max(v[1], top) > 0.5 * span_y]
    bounds = [[v for v in vl if ext[i] - 1.5 <= v[0] <= cols[i + 1][0] + 1.5] for i in range(ncol - 1)]
    vruled = ncol >= 2 and all(bounds)
    table_top = None
    if vruled:
        left = [v[0] for v in vl if text_right - 2 <= v[0] <= cols[0][0] + 1.5]
        right = [v[0] for v in vl if v[0] >= ext[-1] - 1.5]
        edges = [max(left) if left else cols[0][0] - 0.5 * pitch] + [b_[0][0] for b_ in bounds] + \
                [min(right) if right else ext[-1] + 0.5 * pitch]
        # sommet du cadre : on remonte le long des filets verticaux, même tracés en plusieurs morceaux
        tops = []
        for b_ in bounds:
            x, y = b_[0][0], min(v[1] for v in b_)
            changed = True
            while changed:
                changed = False
                for v in page.get("vlines", []):
                    if abs(v[0] - x) <= 1.5 and v[1] < y - 0.5 and v[2] >= y - 14:
                        y, changed = v[1], True
            tops.append(y)
        table_top = min(tops)
        bounds = [[v for v in page.get("vlines", []) if abs(v[0] - b_[0][0]) <= 1.5] for b_ in bounds]
    else:
        e0 = max(text_right + 1, cols[0][0] - 0.6 * pitch)
        edges = [min(e0, cols[0][0] - 0.5)] + [(ext[i] + cols[i + 1][0]) / 2 for i in range(ncol - 1)] + [ext[-1] + 0.6 * pitch]
    zc = [(edges[i] + edges[i + 1]) / 2 for i in range(ncol)]

    def sep_present(k: int, y: float) -> bool:  # le filet entre les colonnes k et k+1 existe-t-il à cette hauteur ?
        return any(v[1] - 1 <= y <= v[2] + 1 for v in bounds[k])

    def zone_of(x: float):
        for i in range(ncol):
            if edges[i] <= x < edges[i + 1]:
                return i
        return None

    # ---- en-tête : lignes sans valeurs au-dessus de la première ligne
    titles: list[str] = []
    cand: list[Line] = []
    y_ref = top
    row_ids = set(id(r) for r in rows)
    for ln in reversed([l for l in lines if l.cy < rows[0].cy and l.cy > prev_bottom and id(l) not in row_ids]):
        if y_ref - ln.y1 > 2.6 * max(hmed, ln.h) or len(cand) >= 18:
            break
        if sum(1 for sg in ln.segs if sg.kind == "num") >= 2:
            break
        if table_top is not None and ln.cy < table_top - 2:
            break  # au-dessus du cadre du tableau
        if _is_prose(ln) and any(sg.x1 > vx0 for sg in ln.segs):
            titles.append(" ".join(sg.text.strip() for sg in ln.segs))
            break
        cand.append(ln)
        y_ref = ln.y0
    # Lignes d'intitulé placées juste AU-DESSUS de la première ligne de valeurs (intitulé centré
    # verticalement ou valeurs alignées en bas) : elles appartiennent à cette ligne, pas à l'en-tête.
    first_above: list[Line] = []
    on_first = sorted((sg.x0, sg.text.strip()) for sg in rows[0].segs if sg.kind == "text" and sg.x1 < vx0
                      and not looks_like_unit(sg.text))
    need_start = (not on_first) or on_first[0][1][:1].islower()
    y_ref = top
    while need_start and cand and len(first_above) < 3:
        ln = cand[0]
        segs = [sg for sg in ln.segs if sg.kind != "pct"]
        label_only = segs and all(sg.x1 < vx0 - 1 for sg in segs)
        txt = " ".join(sg.text.strip() for sg in segs if not looks_like_unit(sg.text))
        if not label_only or not txt or y_ref - ln.y1 > 1.2 * max(hmed, ln.h) or SECTION_RX.match(norm(txt)) \
                or UNIT_HEAD.match(norm(txt)):
            break
        first_above.insert(0, cand.pop(0))
        y_ref = ln.y0
        if txt[:1].isupper():
            break

    col_head = [[] for _ in range(ncol)]
    head_boxes = [None] * ncol
    label_head, unit_head_box, sections_head = [], None, []
    ambiguous_cols: set[int] = set()
    group_row = False
    head_lines: list[Line] = []
    spill: list[tuple[int, list[int], str]] = []
    hy0 = None

    def grow(i: int, box):
        bb = head_boxes[i]
        head_boxes[i] = list(box) if bb is None else [min(bb[0], box[0]), min(bb[1], box[1]), max(bb[2], box[2]), max(bb[3], box[3])]

    for ln in cand:  # du bas vers le haut
        segs = [sg for sg in ln.segs if sg.kind != "pct"]
        over_cols = any(sg.x1 > edges[0] + 1 for sg in segs)
        if not over_cols and hy0 is not None and ln.cy < hy0 - 0.6 * max(hmed, ln.h):
            titles.append(" ".join(sg.text.strip() for sg in segs))  # titre du tableau, au-dessus des en-têtes
            break
        is_title_line = any(len(sg.text.split()) > 4 and sum(1 for c_ in zc if sg.x0 - 1 <= c_ <= sg.x1 + 1) >= 2 for sg in segs)
        line_put: dict[int, list] = {}
        line_labels, line_titles, line_unit, line_spill = [], [], None, []
        group_texts: list[str] = []
        for sg in segs:
            txt = sg.text.strip()
            if sg.x1 <= edges[0] + 1:
                t = norm(txt)
                if UNIT_HEAD.match(t):
                    line_unit = sg.bbox
                elif len(txt) > 2:
                    line_labels.append(txt)
                continue
            if is_title_line or (SECTION_RX.match(norm(txt)) and len(txt.split()) >= 2 and not classify_phase(txt)):
                line_titles.append(txt)
                continue
            if sg.x0 >= edges[-1]:
                continue
            spans = [i for i in range(ncol) if sg.x0 - 1 <= zc[i] <= sg.x1 + 1]
            ci = zone_of(sg.cx)
            if len(spans) <= 1:
                i = spans[0] if spans else ci
                if i is not None:
                    line_put.setdefault(i, []).append((sg.x0, txt, sg.bbox))
                continue
            if vruled and not any(sep_present(k, (sg.y0 + sg.y1) / 2) for k in range(spans[0], spans[-1])):
                if classify_phase(txt):  # cellule d'en-tête fusionnée couvrant plusieurs colonnes
                    for i in spans:
                        line_put.setdefault(i, []).append((sg.x0, txt, sg.bbox))
                    group_texts.append(txt)
                    group_row = True
                else:
                    line_titles.append(txt)
                continue
            if vruled or len(sg.words) == len(spans) or (page.get("ocr") and len(sg.words) > 1):
                for w in sg.words:  # en-têtes de colonnes voisines collés : répartition mot par mot
                    i = zone_of((w[0] + w[2]) / 2)
                    if i is not None:
                        line_put.setdefault(i, []).append((w[0], w[4], w[:4]))
                continue
            if ci is not None:  # en-tête plus large que sa colonne : rattaché à la colonne sous son centre
                line_put.setdefault(ci, []).append((sg.x0, txt, sg.bbox))
                line_spill.append((ci, [i for i in spans if i != ci], txt))
        # une ligne qui nomme une AUTRE phase que celle déjà lue en dessous n'appartient pas à cet en-tête
        conflict, adds_phase = False, False
        for i, parts in list(line_put.items()):
            below_txt = " ".join(col_head[i])
            here_txt = " ".join(t for _x, t, _b in sorted(parts))
            below, here = classify_phase(below_txt), classify_phase(here_txt)
            if here:
                adds_phase = True
            if below and here and below.get("etape") != here.get("etape"):
                both = classify_phase(here_txt + " " + below_txt)
                if both.get("etape") != here.get("etape"):
                    if len(parts) == 1 and parts[0][1] in [g for g in group_texts]:
                        del line_put[i]  # en-tête de groupe débordant sur une colonne d'une autre phase
                    else:
                        conflict = True
        if conflict:
            break
        complete = all(classify_phase(" ".join(h)) for h in col_head)
        in_frame = table_top is not None and ln.cy >= table_top - 2
        if complete and line_put and not adds_phase and hy0 is not None and not in_frame:
            hl_between = any(ln.cy < h[0] < hy0 + 1 and min(h[2], vx1) - max(h[1], edges[0]) >= 0.5 * (vx1 - edges[0])
                             for h in page.get("hlines", []))
            if hl_between or (hy0 - ln.y1) > 1.2 * max(hmed, ln.h):
                break  # en-tête déjà complet : cette ligne appartient à ce qui précède le tableau
        if over_cols:
            hy0 = ln.y0 if hy0 is None else min(hy0, ln.y0)
        for i, parts in line_put.items():
            parts.sort()
            col_head[i].insert(0, " ".join(t for _x, t, _b in parts))
            for _x, _t, bx in parts:
                grow(i, bx)
        label_head[0:0] = line_labels
        titles.extend(line_titles)
        spill.extend(line_spill)
        if line_unit:
            unit_head_box = line_unit
        head_lines.insert(0, ln)
    for ci, others, txt in spill:  # colonne voisine restée sans en-tête sous un en-tête large : en-tête de groupe
        for i in others:
            if not col_head[i] and classify_phase(txt):
                col_head[i].append(txt)
                ambiguous_cols.add(i)
                group_row = True

    # ---- colonne d'unités : fragments ressemblant à une unité, sur les lignes de valeurs
    unit_iv = None
    cand = [s for ln in rows for s in ln.segs if s.kind == "text" and s.x1 < vx0 and looks_like_unit(s.text)]
    if unit_head_box:
        unit_iv = [unit_head_box[0] - 4, unit_head_box[2] + 4]
        for s in cand:
            if min(s.x1, unit_iv[1]) - max(s.x0, unit_iv[0]) > 0:
                unit_iv = [min(unit_iv[0], s.x0), max(unit_iv[1], s.x1)]
    elif len(cand) >= max(1, 0.5 * len(rows)):
        # prendre l'amas le plus à droite (les unités sont collées aux valeurs)
        cand.sort(key=lambda s: -s.x0)
        unit_iv = [cand[0].x0, cand[0].x1]
        for s in cand[1:]:
            if min(s.x1, unit_iv[1]) - max(s.x0, unit_iv[0]) > -3:
                unit_iv = [min(unit_iv[0], s.x0), max(unit_iv[1], s.x1)]
        sup = sum(1 for ln in rows if any(s.kind == "text" and min(s.x1, unit_iv[1]) - max(s.x0, unit_iv[0]) > 0 for s in ln.segs))
        if sup < 0.5 * len(rows):
            unit_iv = None
    label_right = unit_iv[0] if unit_iv else vx0

    def in_unit(s: Seg) -> bool:
        if unit_iv is None:
            return False
        ov = min(s.x1, unit_iv[1]) - max(s.x0, unit_iv[0])
        return ov > 0.5 * (s.x1 - s.x0) or (ov > 0 and s.x0 >= unit_iv[0] - 2)

    # ---- lignes de texte intercalées (suite d'intitulé, titres de section)
    hl = page.get("hlines", [])
    area_x0 = min([s.x0 for ln in rows for s in ln.segs] + [vx0])
    rul = _rulings(hl, area_x0, vx1, top - 3 * hmed, min(bottom + 4 * hmed, next_top))
    row_set = set(id(r) for r in rows)
    lim_bottom = min(next_top, bottom + 3.2 * hmed)
    between = [l for l in lines if id(l) not in row_set and l.cy > rows[0].cy and l.cy <= lim_bottom + 0.5]
    extra_above = [l for l in head_lines if all(s.x1 < vx0 and s.kind != "pct" for s in l.segs)]  # peut appartenir à la 1re ligne

    recs = [{"line": r, "label": [], "unit": [], "above": [], "below": [], "amb": False} for r in rows]
    empty_rows: list[Line] = []
    ruled = len(rul) >= max(2, int(0.7 * (len(rows) - 1))) and len(rows) >= 2
    sections = []  # (y, texte)

    def band_of(y):
        k = 0
        for i, ry in enumerate(rul):
            if y >= ry:
                k = i + 1
        return k

    row_band = {}
    if ruled:
        for i, r in enumerate(rows):
            row_band.setdefault(band_of(r.cy), []).append(i)

    def text_only(l: Line):
        return [s for s in l.segs if s.kind in ("text", "num")]

    for l in between:
        segs = text_only(l)
        if not segs:
            continue
        if max(s.x1 for s in segs) > vx0 + 2 and not all(in_unit(s) or s.x1 <= vx0 + 2 for s in segs):
            # texte débordant sous les valeurs : note de bas de tableau, pas un intitulé
            if l.cy > bottom:
                lim_bottom = min(lim_bottom, l.y0)
            continue
        if l.y0 > lim_bottom:
            continue
        txt = " ".join(s.text.strip() for s in segs)
        tnorm = norm(txt)
        if NOTE_RX.match(tnorm):
            if l.cy > bottom:
                lim_bottom = min(lim_bottom, l.y0)
            continue
        lab_txt = " ".join(s.text.strip() for s in segs if not in_unit(s))
        has_unit = any(in_unit(s) and STRICT_UNIT.match(s.text.strip()) for s in segs)
        is_empty_row = False
        if lab_txt[:1].isupper() and has_unit and rows[0].cy < l.cy < rows[-1].cy:
            if ruled:
                is_empty_row = len(row_band.get(band_of(l.cy), [])) == 0
            else:
                def complete(r_: Line) -> bool:
                    return any(s.kind == "text" and not in_unit(s) and s.x1 <= label_right + 2 for s in r_.segs) \
                        and any(s.kind == "text" and in_unit(s) for s in r_.segs)
                up_ = [r_ for r_ in rows if r_.cy < l.cy][-1]
                dn_ = [r_ for r_ in rows if r_.cy > l.cy][0]
                is_empty_row = complete(up_) and complete(dn_)
        if is_empty_row:
            # ligne complète (intitulé + unité) sans aucune valeur : ligne de données vide dans le document
            empty_rows.append(l)
            continue
        target = None
        if ruled:
            ids = row_band.get(band_of(l.cy), [])
            if len(ids) == 1:
                target = ids[0]
            elif len(ids) == 0:
                if l.cy < bottom:
                    sections.append((l.cy, txt))
                continue
        if target is None:
            ups = [i for i, r in enumerate(rows) if r.cy < l.cy]
            dns = [i for i, r in enumerate(rows) if r.cy > l.cy]
            up, dn = (ups[-1] if ups else None), (dns[0] if dns else None)
            d_up = l.y0 - rows[up].y1 if up is not None else 1e9
            d_dn = rows[dn].y0 - l.y1 if dn is not None else 1e9
            # nombre de lignes de texte déjà empilées entre les deux lignes de valeurs
            if SECTION_RX.match(tnorm) and up is not None and dn is not None and not any(ch.isdigit() for ch in txt) \
                    and all(in_unit(s) is False for s in segs):
                sections.append((l.cy, txt))
                continue
            if up is None and dn is None:
                continue
            near = 1.9 * max(hmed, l.h)
            if d_up > near * 1.6 and d_dn > near * 1.6:
                if up is not None and dn is not None:
                    sections.append((l.cy, txt))
                continue
            if up is None:
                target = dn
            elif dn is None:
                target = up
            else:
                up_has = any(s.kind == "text" and s.x1 <= label_right + 2 for s in rows[up].segs)
                dn_has = any(s.kind == "text" and s.x1 <= label_right + 2 for s in rows[dn].segs)
                if abs(d_up - d_dn) <= 0.25 * max(hmed, 1):
                    # à égale distance des deux lignes de valeurs
                    if up_has and dn_has:
                        target = up            # suite d'un intitulé commencé sur la ligne du dessus
                    elif up_has and not dn_has:
                        target = dn            # la ligne du dessous n'a pas d'intitulé propre
                    elif dn_has and not up_has:
                        target = up
                    else:
                        target = up
                        recs[up]["amb"] = recs[dn]["amb"] = True
                else:
                    target = up if d_up < d_dn else dn
        rec = recs[target]
        where = "above" if l.cy < rows[target].cy else "below"
        for s in segs:
            (rec["unit"] if in_unit(s) else rec[where]).append((l.cy, s.x0, s.text.strip(), in_unit(s)))

    # la ou les lignes d'en-tête purement « intitulé » situées dans la bande de la 1re ligne (valeurs centrées)
    if ruled and extra_above:
        b0 = band_of(rows[0].cy)
        for l in extra_above:
            if band_of(l.cy) == b0:
                for s in l.segs:
                    if not in_unit(s) and not UNIT_HEAD.match(norm(s.text)):
                        recs[0]["above"].append((l.cy, s.x0, s.text.strip(), False))
                        if s.text.strip() in label_head:
                            label_head.remove(s.text.strip())

    for l in first_above:
        for s in l.segs:
            if s.kind != "pct":
                (recs[0]["unit"] if in_unit(s) else recs[0]["above"]).append((l.cy, s.x0, s.text.strip(), in_unit(s)))

    # ---- intitulés de groupe (« GWP » devant les lignes Total / Fossil / Biogenic / Luluc)
    group_of: dict[int, str] = {}
    cand_g = []
    for l in lines:
        if rows[0].cy - 2 * hmed <= l.cy <= rows[-1].cy + 2 * hmed:
            for sg in l.segs:
                if sg.kind == "text" and sg.x1 <= label_right and GROUP_RX.match(sg.text.strip()):
                    cand_g.append(sg)

    def lab_x0(r_: Line, skip):
        xs = [sg.x0 for sg in r_.segs if sg.kind == "text" and sg.x1 <= label_right + 1 and sg is not skip and not in_unit(sg)]
        return min(xs) if xs else None

    for g in cand_g:
        gy = (g.y0 + g.y1) / 2
        order = sorted(range(len(rows)), key=lambda i: abs(rows[i].cy - gy))
        if not order:
            continue
        k0 = order[0]
        x0_ = lab_x0(rows[k0], g)
        if x0_ is None or x0_ <= g.x1 + 1 or abs(rows[k0].cy - gy) > 2.5 * hmed:
            continue
        run = [k0]
        for step in (-1, 1):
            k = k0 + step
            while 0 <= k < len(rows):
                xk = lab_x0(rows[k], g)
                other = any(o is not g and min(rows[k].cy, gy) - 1 < (o.y0 + o.y1) / 2 < max(rows[k].cy, gy) + 1
                            and abs(((o.y0 + o.y1) / 2) - rows[k].cy) < abs(gy - rows[k].cy) for o in cand_g)
                if xk is None or xk <= g.x1 + 1 or other or abs(rows[k].cy - rows[k - step].cy) > 3.5 * hmed:
                    break
                run.append(k)
                k += step
        if len(run) >= 2:
            for k in run:
                group_of[k] = g.text.strip()

    # ---- assemblage
    if empty_rows:
        recs = sorted(recs + [{"line": l, "label": [], "unit": [], "above": [], "below": [], "amb": False, "empty": True}
                              for l in empty_rows], key=lambda rec: rec["line"].cy)
        rows = [rec["line"] for rec in recs]
    R = 1 + len(rows)
    C = 2 + ncol
    row_index = {id(r_): i for i, r_ in enumerate(b.rows)}
    cells = []
    for i in range(ncol):
        txt = " ".join(col_head[i])
        cells.append({"r": 0, "c": 2 + i, "rs": 1, "cs": 1, "text": txt, "col_header": True, "row_header": False,
                      "section": False, "bbox": head_boxes[i]})
    cells.append({"r": 0, "c": 0, "rs": 1, "cs": 1, "text": " ".join(label_head), "col_header": True,
                  "row_header": False, "section": False, "bbox": None})
    row_meta = []
    sections.sort()
    for ri, rec in enumerate(recs):
        ln = rec["line"]
        lab_on = [(s.x0, s.text.strip()) for s in ln.segs if s.kind in ("text", "num") and s.x1 <= vx0 + 1
                  and not in_unit(s) and _col_of(cols, s) is None]
        unit_on = [(ln.cy, s.x0, s.text.strip()) for s in ln.segs if s.kind == "text" and in_unit(s)]
        # unité placée entre les colonnes de valeurs (présentation « total  unité  détail »)
        unit_mid = [(ln.cy, s.x0, s.text.strip()) for s in ln.segs if s.kind == "text" and s.x0 > vx0 and looks_like_unit(s.text)]
        stray = [s.text.strip() for s in ln.segs if s.kind == "text" and s.x0 > vx0 and not looks_like_unit(s.text)
                 and not FOOT.match(s.text.strip())]
        above = sorted(x for x in rec["above"])
        below = sorted(x for x in rec["below"])
        label = " ".join([t for _y, _x, t, _u in above] + [t for _x, t in sorted(lab_on)] + [t for _y, _x, t, _u in below])
        gname = group_of.get(row_index.get(id(ln), -1))
        if gname:
            rest = " ".join(w for w in label.split() if w != gname)
            label = f"{gname} {rest}".strip()
        unit = " ".join(t for _y, _x, t in sorted(unit_on + [(y, x, t) for (y, x, t, _u) in rec["unit"]] + unit_mid))
        multi = bool(above or below)
        r = 1 + ri
        lab_box = None
        lab_segs = [s for s in ln.segs if s.kind in ("text", "num") and s.x1 <= vx0 + 1 and not in_unit(s)]
        if lab_segs:
            lab_box = [round(min(s.x0 for s in lab_segs), 1), round(ln.y0, 1), round(max(s.x1 for s in lab_segs), 1), round(ln.y1, 1)]
        cells.append({"r": r, "c": 0, "rs": 1, "cs": 1, "text": label, "col_header": False, "row_header": True,
                      "section": False, "bbox": lab_box})
        cells.append({"r": r, "c": 1, "rs": 1, "cs": 1, "text": unit, "col_header": False, "row_header": False,
                      "section": False, "bbox": None})
        used = set()
        for s in ln.segs:
            if s.kind != "num":
                continue
            i = _col_of(cols, s)
            if i is None or i in used:
                if i is not None:
                    alerts_table.append(f"ligne {r}: deux valeurs dans la même colonne")
                continue
            used.add(i)
            cells.append({"r": r, "c": 2 + i, "rs": 1, "cs": 1, "text": s.text.strip(), "col_header": False,
                          "row_header": False, "section": False, "bbox": s.bbox})
        # tirets / « N/A » dans les colonnes de valeurs
        for s in ln.segs:
            if s.kind == "text" and parse_number(s.text)["kind"] == "na":
                i = _col_of(cols, s)
                if i is not None and i not in used:
                    used.add(i)
                    cells.append({"r": r, "c": 2 + i, "rs": 1, "cs": 1, "text": s.text.strip(), "col_header": False,
                                  "row_header": False, "section": False, "bbox": s.bbox})
        sec = next((t for t in reversed(label_head) if SECTION_RX.match(norm(t))), "")
        for y, t in sections:
            if y < ln.cy:
                sec = t
        row_meta.append({"r": r, "multi": multi, "ruled": ruled, "ambiguous": rec["amb"] and not ruled,
                         "empty": bool(rec.get("empty")),
                         "section": sec, "stray": stray, "y": [round(ln.y0, 1), round(ln.y1, 1)]})

    y_top = min([l.y0 for l in head_lines] + [top])
    return {
        "engine": "geo", "page": page["no"], "order": 0, "ocr": bool(page.get("ocr")),
        "bbox": [round(area_x0, 1), round(y_top, 1), round(vx1, 1), round(max(bottom, 0), 1)],
        "n_rows": R, "n_cols": C, "cells": cells,
        "roles": ["text", "unit"] + ["value"] * ncol, "header_rows": 1,
        "row_meta": row_meta, "titles": titles, "label_head": label_head, "ruled": ruled,
        "group_header": group_row, "alerts": alerts_table, "vruled": vruled,
        "ambiguous_cols": sorted(2 + i for i in ambiguous_cols),
        "sections_head": [t for t in label_head if SECTION_RX.match(norm(t))],
    }


def furniture(pages: list[dict]) -> set:
    """Lignes répétées à l'identique sur la plupart des pages (en-têtes et pieds de page)."""
    if len(pages) < 3:
        return set()
    count: dict = {}
    for p in pages:
        seen = set()
        for ln in build_lines(p["words"]):
            key = (round(ln.cy / 4), re.sub(r"\d+", "#", norm(" ".join(w[4] for w in ln.words)))[:60])
            if len(key[1]) >= 6 and key not in seen:
                seen.add(key)
                count[key] = count.get(key, 0) + 1
    return {k for k, n in count.items() if n >= max(3, 0.6 * len(pages))}


def geo_tables(page: dict, skip: set | None = None) -> list[dict]:
    lines = build_lines(page["words"])
    if skip:
        lines = [ln for ln in lines if (round(ln.cy / 4), re.sub(r"\d+", "#", norm(" ".join(w[4] for w in ln.words)))[:60]) not in skip]
    blocks = find_blocks(lines)
    out = []
    for k, b in enumerate(blocks):
        prev_bottom = blocks[k - 1].rows[-1].y1 if k else 0.0
        next_top = blocks[k + 1].rows[0].y0 if k + 1 < len(blocks) else page["height"]
        # la zone d'en-tête du bloc suivant ne doit pas servir de suite d'intitulé à ce bloc
        if k + 1 < len(blocks):
            nb = blocks[k + 1]
            heads = [l for l in lines if l.y1 <= nb.rows[0].y0 and l.y0 >= b.rows[-1].y1 and _header_like(l)]
            if heads:
                next_top = min(l.y0 for l in heads)
        t = block_to_table(page, lines, b, prev_bottom, next_top)
        if t:
            out.append(t)
    return out
