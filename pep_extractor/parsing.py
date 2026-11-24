"""Lecture des PDF : structure de page, tableaux et texte, avec position de chaque élément.

Chaîne retenue après comparaison sur de vraies fiches PEP (voir docs/CHOIX_TECHNIQUES.md) :
  * Docling (modèle de mise en page + TableFormer) pour reconnaître la structure des tableaux,
    y compris cellules fusionnées et en-têtes multi-lignes ;
  * PyMuPDF comme second lecteur indépendant de la couche texte (contrôle de chaque valeur) ;
  * OCR Apple Vision uniquement pour les pages dont les chiffres ne sont pas dans la couche
    texte (tableaux vectorisés ou images) ; toute donnée issue de l'OCR est marquée comme telle.

Le résultat est un dictionnaire JSON indépendant de Docling, mis en cache par empreinte du PDF.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

import pymupdf

PARSER_VERSION = "5"

NUM_TOKEN = re.compile(r"[-+−–]?\d+(?:[.,]\d+)?(?:\s?[eE][-+−–]?\d+)?")
SCI_TOKEN = re.compile(r"\d[.,]\d+\s?[eE][-+−–]?\d+")

_lock = threading.Lock()
_converters: dict[str, object] = {}


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _converter(kind: str):
    """kind: 'text' (couche texte + OCR des zones images) ou 'ocr' (OCR pleine page)."""
    with _lock:
        if kind in _converters:
            return _converters[kind]
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (
            OcrMacOptions, PdfPipelineOptions, RapidOcrOptions, TableFormerMode)
        from docling.document_converter import DocumentConverter, PdfFormatOption

        o = PdfPipelineOptions()
        o.do_table_structure = True
        o.table_structure_options.mode = TableFormerMode.ACCURATE
        o.table_structure_options.do_cell_matching = True
        if kind.startswith("ocr"):
            o.do_ocr = True
            o.ocr_options = (OcrMacOptions(force_full_page_ocr=True, lang=["fr-FR", "en-US"]) if kind == "ocr:vision"
                             else RapidOcrOptions(force_full_page_ocr=True))
        else:
            o.do_ocr = False
        conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=o)})
        _converters[kind] = conv
        return conv


OCR_ENGINES = ("vision", "rapidocr")


def ocr_engine() -> str:
    """Moteur OCR : Apple Vision sur macOS (moteur mesuré à l'étape 3), RapidOCR ailleurs (Windows, Linux).
    PEP_OCR=rapidocr force RapidOCR, y compris sur Mac ; Apple Vision n'est jamais choisi hors macOS."""
    want = os.environ.get("PEP_OCR", "").strip().lower()
    if sys.platform != "darwin":
        return "rapidocr"
    return want if want in OCR_ENGINES else "vision"


def cache_name(digest: str, engine: str) -> str:
    """Le cache de la lecture IA dépend du moteur OCR (pages OCR) ; le nom historique reste celui d'Apple Vision."""
    return f"{digest}.v{PARSER_VERSION}.json" if engine == "vision" else f"{digest}.v{PARSER_VERSION}.{engine}.json"


def ocr_segments(page: pymupdf.Page, engine: str | None = None, dpi: int = 220) -> list:
    """Fragments de texte vus par l'OCR : [x0, y0, x1, y1, texte, confiance] en points PDF (origine en haut à gauche)."""
    return (_vision_segments if (engine or ocr_engine()) == "vision" else _rapid_segments)(page, dpi=dpi)


_rapid = None
_rapid_lock = threading.RLock()


def _rapid_engine():
    """Moteur RapidOCR créé une seule fois et réutilisé (les appels sont sérialisés par _rapid_lock)."""
    global _rapid
    with _rapid_lock:
        if _rapid is None:
            from rapidocr import RapidOCR
            _rapid = RapidOCR(params={"Global.log_level": "warning"})
        return _rapid


def _page_image(page: pymupdf.Page, dpi: int):
    import numpy as np
    pix = page.get_pixmap(dpi=dpi)
    return np.ascontiguousarray(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3])


def _rapid_segments(page: pymupdf.Page, dpi: int = 220) -> list:
    """OCR RapidOCR (ONNX, modèles fournis avec le paquet : fonctionne hors ligne sous Windows, macOS et Linux)."""
    img = _page_image(page, dpi)
    with _rapid_lock:
        # options explicites : RapidOCR conserve celles de l'appel précédent (lecture ciblée sans détection)
        res = _rapid_engine()(img, use_det=True, use_cls=True, use_rec=True)
    k = 72.0 / dpi
    out = []
    if res.boxes is None:
        return out
    for box, text, conf in zip(res.boxes, res.txts, res.scores):
        xs, ys = [float(p[0]) * k for p in box], [float(p[1]) * k for p in box]
        out.append([round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1), text, round(float(conf), 2)])
    return out


def _rapid_read_zones(img, boxes: list) -> list[str]:
    """Lit seulement les zones données (boîtes en pixels), sans relancer la détection sur toute la page."""
    eng, out = _rapid_engine(), []
    h, w = img.shape[:2]
    for b in boxes:
        x0, y0 = max(0, int(min(p[0] for p in b))), max(0, int(min(p[1] for p in b)))
        x1, y1 = min(w, int(max(p[0] for p in b)) + 1), min(h, int(max(p[1] for p in b)) + 1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        with _rapid_lock:
            r = eng(img[y0:y1, x0:x1].copy(), use_det=False, use_cls=False, use_rec=True)
        out.extend(t for t in (r.txts or ()) if t)
    return out


def _covered(box: list, words: list) -> bool:
    """La zone (en points) est-elle déjà occupée par des mots de la couche texte ? (au moins la moitié de sa largeur)"""
    x0, y0, x1, y1 = box
    hgt = max(y1 - y0, 1e-6)
    spans = sorted((max(x0, w[0]), min(x1, w[2])) for w in words
                   if min(y1, w[3]) - max(y0, w[1]) >= 0.5 * min(hgt, w[3] - w[1]) and min(x1, w[2]) > max(x0, w[0]))
    covered, end = 0.0, x0
    for a, c in spans:
        a = max(a, end)
        if c > a:
            covered, end = covered + c - a, c
    return covered >= 0.5 * (x1 - x0)


def _rapid_hidden_text(page: pymupdf.Page, dpi: int = 150) -> str:
    """Détection rapide : repère les zones de texte visibles, puis ne lit que celles absentes de la couche texte.
    Une page sans couche texte est donc lue en entier ; une page dont le texte est déjà dans le PDF n'est pas relue."""
    img = _page_image(page, dpi)
    with _rapid_lock:
        det = _rapid_engine()(img, use_det=True, use_cls=False, use_rec=False)
    if det.boxes is None:
        return ""
    k = 72.0 / dpi
    words = page.get_text("words")
    hidden = [b for b in det.boxes
              if not _covered([min(p[0] for p in b) * k, min(p[1] for p in b) * k, max(p[0] for p in b) * k,
                               max(p[1] for p in b) * k], words)]
    return "\n".join(_rapid_read_zones(img, hidden))


def _vision_segments(page: pymupdf.Page, dpi: int = 220) -> list:
    """Fragments de texte vus par l'OCR Apple Vision : [x0, y0, x1, y1, texte, confiance] en points PDF."""
    from ocrmac import ocrmac
    from PIL import Image

    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    res = ocrmac.OCR(img, language_preference=["fr-FR", "en-US"]).recognize()
    W, H = page.rect.width, page.rect.height
    out = []
    for text, conf, (x, y, w, h) in res:
        out.append([round(x * W, 1), round((1 - y - h) * H, 1), round((x + w) * W, 1), round((1 - y) * H, 1),
                    text, round(float(conf), 2)])
    return out


_OCR_TOKEN = re.compile(r"[-+]?\d[\d.,]*[eE][-+]?\d+(?=[<>|])|[^|]+")


_OCR_NUM_LETTERS = re.compile(r"[-+−]?[\dOoIl][\dOoIl.,]*[eE][-+−][\dOoIl]{1,3}")


def _segments_to_words(segs: list, fixes: dict | None = None) -> list:
    """Découpe les fragments OCR en mots, la position de chaque mot étant interpolée dans le fragment."""
    words = []
    for x0, y0, x1, y1, text, _conf in segs:
        parts = text.split()
        if not parts:
            continue
        n = max(1, len(text))
        pos = 0
        for p in parts:
            i = text.find(p, pos)
            pos = i + len(p)
            # L'OCR lit les filets verticaux des tableaux comme des « | » collés aux nombres (« 1.04E-05| ») et colle
            # parfois un nombre au signe qui le suit (« 2.40E-06<1% ») : on sépare, sans toucher aux chiffres.
            for m in _OCR_TOKEN.finditer(p):
                a, b = i + m.start(), i + m.end()
                tok = m.group()
                # « 2,02E+O1 » : lettre O ou l lue à la place d'un chiffre dans une notation scientifique. La correction est
                # consignée (fixes) pour que la valeur soit signalée « chiffre corrigé après OCR ».
                if re.search(r"[OoIl]", tok) and _OCR_NUM_LETTERS.fullmatch(tok) and len(re.findall(r"\d", tok)) >= 2:
                    fixed = re.sub(r"[Oo]", "0", re.sub(r"[Il]", "1", tok))
                    if fixes is not None:
                        fixes[fixed] = tok
                    tok = fixed
                words.append([round(x0 + (x1 - x0) * a / n, 1), y0, round(x0 + (x1 - x0) * b / n, 1), y1, tok])
    return words


def _merge_collinear(raw: list, tol: float = 0.8, gap: float = 3.0) -> list:
    """Fusionne les morceaux de filets alignés et jointifs. raw = [position, début, fin]."""
    raw = sorted(raw)
    groups: list[list] = []
    for pos, a, b in raw:
        if groups and abs(groups[-1][0][0] - pos) <= tol:
            groups[-1].append([pos, a, b])
        else:
            groups.append([[pos, a, b]])
    out = []
    for g in groups:
        pos = sum(x[0] for x in g) / len(g)
        g.sort(key=lambda x: x[1])
        cur = [g[0][1], g[0][2]]
        for _p, a, b in g[1:]:
            if a <= cur[1] + gap:
                cur[1] = max(cur[1], b)
            else:
                out.append([round(pos, 1), round(cur[0], 1), round(cur[1], 1)])
                cur = [a, b]
        out.append([round(pos, 1), round(cur[0], 1), round(cur[1], 1)])
    return out


def _rulings(page: pymupdf.Page) -> tuple[list, list]:
    """Filets du tableau : horizontaux [y, x0, x1] et verticaux [x, y0, y1] (traits et bords de rectangles)."""
    hs, vs = [], []
    try:
        drawings = page.get_drawings()
    except Exception:
        return hs, vs
    PH = page.rect.height
    for d in drawings:
        for it in d.get("items", []):
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                if abs(p1.y - p2.y) < 1.0 and abs(p1.x - p2.x) > 8:
                    hs.append([(p1.y + p2.y) / 2, min(p1.x, p2.x), max(p1.x, p2.x)])
                elif abs(p1.x - p2.x) < 1.0 and abs(p1.y - p2.y) > 5:
                    vs.append([(p1.x + p2.x) / 2, min(p1.y, p2.y), max(p1.y, p2.y)])
            elif it[0] == "re":
                r = it[1]
                if r.height < 2.5 and r.width > 8:
                    hs.append([(r.y0 + r.y1) / 2, r.x0, r.x1])
                elif r.width < 2.5 and r.height > 5:
                    vs.append([(r.x0 + r.x1) / 2, r.y0, r.y1])
                elif r.width > 15 and 4 < r.height < 0.6 * PH:
                    hs.append([r.y0, r.x0, r.x1])
                    hs.append([r.y1, r.x0, r.x1])
    return _merge_collinear(hs), _merge_collinear(vs)


def _numeric_count(text: str) -> int:
    return len([m for m in NUM_TOKEN.findall(text) if re.search(r"\d[.,]\d|\d{2,}", m)])


def detect_ocr_pages(pdf: pymupdf.Document) -> tuple[list[int], dict[int, dict]]:
    """Pages (1-indexées) dont le contenu visible n'est pas dans la couche texte."""
    need, info = [], {}
    for i, page in enumerate(pdf):
        layer = page.get_text()
        n_layer = _numeric_count(layer)
        n_words = len(layer.split())
        images = [im for im in page.get_image_info()
                  if (im["bbox"][2] - im["bbox"][0]) * (im["bbox"][3] - im["bbox"][1])
                  > 0.08 * page.rect.width * page.rect.height]
        try:
            n_paths = len(page.get_drawings())
        except Exception:
            n_paths = 0
        # test peu coûteux d'abord : la page peut-elle cacher du contenu ?
        suspicious = n_words < 40 or images or n_paths > 60
        if not suspicious:
            continue
        try:
            if ocr_engine() == "rapidocr":
                # RapidOCR : le texte déjà présent dans la couche texte n'est pas relu ; on y ajoute le texte caché
                seen = layer + "\n" + _rapid_hidden_text(page, dpi=150)
            else:
                segs = ocr_segments(page, dpi=150)
                seen = "\n".join(x[4] for x in segs)
        except Exception as e:  # OCR indisponible : on le signale, sans bloquer
            info[i + 1] = {"error": f"OCR indisponible: {e}"}
            continue
        n_seen = _numeric_count(seen)
        sci_seen, sci_layer = len(SCI_TOKEN.findall(seen)), len(SCI_TOKEN.findall(layer))
        w_seen = len(seen.split())
        hidden_numbers = n_seen >= n_layer + 12 and n_seen >= 1.5 * max(n_layer, 1)
        hidden_sci = sci_seen >= sci_layer + 4
        hidden_text = w_seen >= 60 and n_words < 0.4 * w_seen
        if hidden_numbers or hidden_sci or hidden_text:
            need.append(i + 1)
            info[i + 1] = {"nombres_couche_texte": n_layer, "nombres_visibles": n_seen}
    return need, info


def _bbox_tl(bbox, page_h: float) -> list[float]:
    """BoundingBox Docling -> [x0, y0, x1, y1] origine en haut à gauche."""
    try:
        b = bbox.to_top_left_origin(page_h)
        return [round(b.l, 1), round(b.t, 1), round(b.r, 1), round(b.b, 1)]
    except Exception:
        return [round(bbox.l, 1), round(min(bbox.t, bbox.b), 1), round(bbox.r, 1), round(max(bbox.t, bbox.b), 1)]


def _collect(doc, page_map: dict[int, int] | None, from_ocr: bool) -> tuple[list[dict], list[dict]]:
    """Extrait les éléments d'un document Docling dans l'ordre de lecture."""
    from docling_core.types.doc import TableItem, TextItem

    items, tables = [], []
    order = 0
    for item, _lvl in doc.iterate_items():
        if not getattr(item, "prov", None):
            continue
        prov = item.prov[0]
        pno_local = prov.page_no
        pno = page_map[pno_local] if page_map else pno_local
        ph = doc.pages[pno_local].size.height
        order += 1
        if isinstance(item, TableItem):
            cells = []
            for c in item.data.table_cells:
                cells.append({
                    "r": c.start_row_offset_idx, "c": c.start_col_offset_idx,
                    "rs": c.end_row_offset_idx - c.start_row_offset_idx,
                    "cs": c.end_col_offset_idx - c.start_col_offset_idx,
                    "text": (c.text or "").strip(),
                    "col_header": bool(c.column_header), "row_header": bool(c.row_header),
                    "section": bool(getattr(c, "row_section", False)),
                    "bbox": _bbox_tl(c.bbox, ph) if c.bbox is not None else None,
                })
            tables.append({
                "order": order, "page": pno, "bbox": _bbox_tl(prov.bbox, ph),
                "n_rows": item.data.num_rows, "n_cols": item.data.num_cols,
                "cells": cells, "ocr": from_ocr,
            })
        elif isinstance(item, TextItem):
            txt = (item.text or "").strip()
            if txt:
                items.append({"order": order, "page": pno, "label": str(getattr(item.label, "value", item.label)),
                              "text": txt, "bbox": _bbox_tl(prov.bbox, ph), "ocr": from_ocr})
    return items, tables


def load_geometry(pdf: pymupdf.Document, ocr_pages: list[int]) -> list[dict]:
    """Mots positionnés et filets de chaque page (lecture rapide, non mise en cache)."""
    pages = []
    for i, page in enumerate(pdf):
        if page.rotation:
            page.remove_rotation()
        no = i + 1
        is_ocr = no in ocr_pages
        ocr_segs = []
        if is_ocr:
            try:
                ocr_segs = ocr_segments(page)
            except Exception:
                ocr_segs = []
        layer_words = [[round(w[0], 1), round(w[1], 1), round(w[2], 1), round(w[3], 1), w[4]]
                       for w in page.get_text("words")]
        hl, vl = _rulings(page)
        fixes: dict = {}
        pages.append({"no": no, "width": round(page.rect.width, 1), "height": round(page.rect.height, 1),
                      "ocr": is_ocr, "text": page.get_text("text", sort=True),
                      "words": _segments_to_words(ocr_segs, fixes) if is_ocr else layer_words, "ocr_fixes": fixes,
                      "layer_words": layer_words, "ocr_segments": ocr_segs, "hlines": hl, "vlines": vl})
    return pages


def _require_ocr(ocr_pages: list[int]) -> None:
    """Refuse la fiche plutôt que de perdre sans alerte des pages OCR si aucun moteur OCR n'est installé."""
    if not ocr_pages:
        return
    engine = ocr_engine()
    try:
        __import__("ocrmac" if engine == "vision" else "rapidocr")
    except ImportError:
        raise RuntimeError(f"OCR indisponible (moteur « {engine} » non installé) : {len(ocr_pages)} page(s) sans couche "
                           f"texte exploitable (p. {', '.join(map(str, ocr_pages))}) ; fiche non traitée") from None


def parse_pdf(path: str | Path, cache_dir: str | Path | None = None, progress=None, fast: bool = False) -> dict:
    """Analyse un PDF : lecture IA (Docling, mise en cache) + géométrie (recalculée)."""
    path = Path(path)
    digest = sha256_file(path)

    def say(msg):
        if progress:
            progress(msg)

    pdf = pymupdf.open(path)
    if pdf.needs_pass:
        raise ValueError("PDF protégé par mot de passe")
    n_pages = len(pdf)
    if n_pages == 0:
        raise ValueError("PDF vide")

    cached = None
    cache_file = None
    if cache_dir:
        cache_file = Path(cache_dir) / cache_name(digest, ocr_engine())
        # le cache ne contient que la lecture IA du mode complet : le mode rapide ne doit pas la reprendre,
        # sinon il n'est jamais réellement exécuté (le cache reste intact pour un prochain passage complet)
        if cache_file.exists() and not fast:
            try:
                cached = json.loads(cache_file.read_text("utf-8"))
            except Exception:
                cached = None
    if cached is None and fast:
        # mode rapide : pas de lecture IA ; la lecture géométrique travaille seule
        say("Analyse de la couche texte")
        ocr_pages, ocr_info = detect_ocr_pages(pdf)
        cached = {"ocr_pages": ocr_pages, "ocr_info": {str(k): v for k, v in ocr_info.items()}, "items": [], "tables": [],
                  "sha256": digest, "n_pages": n_pages, "fast": True}
    elif cached is None:
        say("Analyse de la couche texte")
        ocr_pages, ocr_info = detect_ocr_pages(pdf)
        say("Reconnaissance de la mise en page et des tableaux")
        res = _converter("text").convert(str(path))
        items, tables = _collect(res.document, None, False)
        if ocr_pages:
            _require_ocr(ocr_pages)
            say(f"OCR de {len(ocr_pages)} page(s) sans couche texte exploitable")
            sub = pymupdf.open()
            for p in ocr_pages:
                sub.insert_pdf(pdf, from_page=p - 1, to_page=p - 1)
            with tempfile.TemporaryDirectory() as td:
                subpath = os.path.join(td, "ocr_pages.pdf")
                sub.save(subpath)
                res2 = _converter("ocr:" + ocr_engine()).convert(subpath)
            pmap = {k + 1: p for k, p in enumerate(ocr_pages)}
            items2, tables2 = _collect(res2.document, pmap, True)
            keep = set(ocr_pages)
            items = [it for it in items if it["page"] not in keep] + items2
            tables = [t for t in tables if t["page"] not in keep] + tables2
        items.sort(key=lambda x: (x["page"], x["order"]))
        tables.sort(key=lambda x: (x["page"], x["order"]))
        cached = {"file": path.name, "sha256": digest, "n_pages": n_pages, "parser_version": PARSER_VERSION,
                  "ocr_pages": ocr_pages, "ocr_info": {str(k): v for k, v in ocr_info.items()},
                  "items": items, "tables": tables}
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(cached, ensure_ascii=False), "utf-8")

    _require_ocr(cached["ocr_pages"])
    say("Lecture géométrique")
    out ={k: cached[k] for k in ("sha256", "n_pages", "ocr_pages", "ocr_info", "items", "tables")}
    out["file"] = path.name
    out["moteur_ocr"] = ocr_engine() if cached["ocr_pages"] else ""
    out["mode"] = "rapide (lecture géométrique seule)" if cached.get("fast") else "complet (double lecture)"
    out["pages"] = load_geometry(pdf, cached["ocr_pages"])
    return out
