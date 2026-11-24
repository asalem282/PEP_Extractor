"""OCR utilisable sous Windows comme sous macOS, et composants système portables.

Les PDF sont créés à la volée (page image sans couche texte) : aucun PDF du corpus.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pep_extractor import parsing  # noqa: E402

TEXT = "Changement climatique total   1,23E+01   -4,56E-01"


def image_only_page(tmp: Path, rows: int = 0) -> pymupdf.Page:
    """Page dont le texte n'existe que sous forme d'image (comme une fiche scannée ou vectorisée)."""
    src = pymupdf.open()
    p = src.new_page(width=595, height=842)
    p.insert_text((60, 120), TEXT, fontsize=14)
    for i in range(rows):  # tableau de valeurs fictives
        p.insert_text((60, 170 + 28 * i), f"Indicateur {i + 1}   {i + 1},{i + 2}{i + 3}E+0{i % 3}   "
                                          f"{i + 4},{i + 5}0E-0{i % 4 + 1}   {i + 2},{i + 7}1E+01", fontsize=13)
    pix = p.get_pixmap(dpi=200)
    out = pymupdf.open()
    page = out.new_page(width=595, height=842)
    page.insert_image(page.rect, pixmap=pix)
    out.save(tmp / "scan.pdf")
    return pymupdf.open(tmp / "scan.pdf")[0]


class TestChoixDuMoteur(unittest.TestCase):
    def test_windows_utilise_rapidocr(self):
        with mock.patch.object(sys, "platform", "win32"), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PEP_OCR", None)
            self.assertEqual(parsing.ocr_engine(), "rapidocr")

    def test_linux_utilise_rapidocr(self):
        with mock.patch.object(sys, "platform", "linux"):
            os.environ.pop("PEP_OCR", None)
            self.assertEqual(parsing.ocr_engine(), "rapidocr")

    @unittest.skipUnless(sys.platform == "darwin", "Apple Vision : macOS uniquement")
    def test_mac_garde_apple_vision_par_defaut(self):
        os.environ.pop("PEP_OCR", None)
        self.assertEqual(parsing.ocr_engine(), "vision")

    def test_moteur_force_par_variable(self):
        with mock.patch.dict(os.environ, {"PEP_OCR": "rapidocr"}):
            self.assertEqual(parsing.ocr_engine(), "rapidocr")

    def test_vision_refuse_hors_macos(self):
        with mock.patch.object(sys, "platform", "win32"), mock.patch.dict(os.environ, {"PEP_OCR": "vision"}):
            self.assertEqual(parsing.ocr_engine(), "rapidocr")

    def test_fiche_ocr_acceptee_hors_macos(self):
        with mock.patch.object(sys, "platform", "win32"):
            os.environ.pop("PEP_OCR", None)
            parsing._require_ocr([2, 5])  # ne lève plus : RapidOCR est disponible

    def test_cache_distinct_par_moteur(self):
        self.assertEqual(parsing.cache_name("abc", "vision"), f"abc.v{parsing.PARSER_VERSION}.json")  # caches existants
        self.assertNotEqual(parsing.cache_name("abc", "rapidocr"), parsing.cache_name("abc", "vision"))


class TestRapidOcr(unittest.TestCase):
    def test_lit_une_page_sans_couche_texte(self):
        with tempfile.TemporaryDirectory() as td:
            page = image_only_page(Path(td))
            self.assertEqual(page.get_text().strip(), "")
            segs = parsing.ocr_segments(page, "rapidocr")
            joined = " ".join(s[4] for s in segs)
            self.assertIn("1,23E+01", joined.replace(" ", ""))
            for x0, y0, x1, y1, text, conf in segs:
                self.assertTrue(0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842, (x0, y0, x1, y1, text))
                self.assertTrue(0 <= conf <= 1)
            num = next(s for s in segs if "1,23" in s[4].replace(" ", ""))
            self.assertLess(abs(num[1] - 108), 25)  # ligne écrite à y≈120 (ligne de base), en points PDF


class TestDetectionDesPagesOcr(unittest.TestCase):
    """La détection des pages à lire par OCR doit utiliser le moteur choisi, jamais Apple Vision sous Windows."""

    def test_windows_detecte_la_page_sans_apple_vision(self):
        with tempfile.TemporaryDirectory() as td:
            page = image_only_page(Path(td), rows=8)
            doc = page.parent
            vision = mock.Mock(side_effect=ImportError("ocrmac indisponible sous Windows"))
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(parsing, "_vision_segments", vision):
                os.environ.pop("PEP_OCR", None)
                need, info = parsing.detect_ocr_pages(doc)
            vision.assert_not_called()
            self.assertEqual(need, [1])
            self.assertNotIn("error", info.get(1, {}))


def text_layer_table_page(tmp: Path, hidden_rows: int = 0) -> pymupdf.Document:
    """Page « suspecte » (beaucoup de filets) dont les chiffres sont dans la couche texte ; option : un bloc de
    chiffres fictifs présent seulement sous forme d'image (contenu caché à lire par OCR)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for i in range(14):
        y = 80 + 22 * i
        page.insert_text((60, y), f"Indicateur {i + 1}  {i + 1},{i + 2}0E+0{i % 3}  {i + 3},{i + 1}5E-0{i % 4 + 1}", fontsize=11)
        for x in range(60, 540, 40):  # filets du tableau
            page.draw_line((x, y - 14), (x + 40, y - 14))
    if hidden_rows:
        src = pymupdf.open()
        sp = src.new_page(width=595, height=300)
        for i in range(hidden_rows):
            sp.insert_text((40, 40 + 24 * i), f"Valeur cachée {i + 1}   {i + 2},{i + 4}1E+0{i % 3}   {i + 5},{i + 3}2E-0{i % 4 + 1}",
                           fontsize=13)
        page.insert_image(pymupdf.Rect(40, 480, 555, 780), pixmap=sp.get_pixmap(dpi=200))
    doc.save(tmp / "tableau.pdf")
    return pymupdf.open(tmp / "tableau.pdf")


class TestDetectionRapide(unittest.TestCase):
    """RapidOCR : seules les zones absentes de la couche texte sont lues pendant la détection."""

    def setUp(self):
        os.environ.pop("PEP_OCR", None)

    def test_page_avec_couche_texte_non_relue(self):
        with tempfile.TemporaryDirectory() as td:
            doc = text_layer_table_page(Path(td))
            self.assertGreater(len(doc[0].get_drawings()), 60)  # la page est bien « suspecte »
            full = mock.Mock(wraps=parsing._rapid_segments)
            zones = mock.Mock(wraps=parsing._rapid_read_zones)
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(parsing, "_rapid_segments", full), \
                 mock.patch.object(parsing, "_rapid_read_zones", zones):
                need, info = parsing.detect_ocr_pages(doc)
            self.assertEqual(need, [])
            self.assertNotIn("error", info.get(1, {}))
            full.assert_not_called()                 # pas de lecture complète de la page
            self.assertEqual(zones.call_count, 1)
            self.assertLessEqual(len(zones.call_args[0][1]), 2)  # zones absentes de la couche texte : quasi aucune

    def test_chiffres_caches_dans_une_image_detectes(self):
        with tempfile.TemporaryDirectory() as td:
            doc = text_layer_table_page(Path(td), hidden_rows=8)
            with mock.patch.object(sys, "platform", "win32"):
                need, _ = parsing.detect_ocr_pages(doc)
            self.assertEqual(need, [1])

    def test_page_sans_couche_texte_toujours_detectee(self):
        with tempfile.TemporaryDirectory() as td:
            doc = image_only_page(Path(td), rows=8).parent
            with mock.patch.object(sys, "platform", "win32"):
                need, _ = parsing.detect_ocr_pages(doc)
            self.assertEqual(need, [1])


class TestSelecteurDeDossier(unittest.TestCase):
    def test_windows_ouvre_un_selecteur_natif(self):
        import importlib
        with tempfile.TemporaryDirectory() as td:
            os.environ["PEP_DATA_DIR"] = str(Path(td) / "d")
            os.environ["PEP_EXPORT_DIR"] = str(Path(td) / "e")
            import pep_extractor.server as server
            server = importlib.reload(server)
            try:
                done = mock.Mock(returncode=0, stdout="C:/Fiches PEP\n")
                with mock.patch.object(sys, "platform", "win32"), mock.patch.object(server.subprocess, "run", return_value=done) as run:
                    self.assertEqual(server.pick_folder(), {"path": "C:/Fiches PEP"})
                cmd = run.call_args[0][0]
                self.assertEqual(cmd[0], sys.executable)
                self.assertIn("askdirectory", cmd[-1])
            finally:
                server.store.db.close()
                os.environ.pop("PEP_DATA_DIR", None)
                os.environ.pop("PEP_EXPORT_DIR", None)


if __name__ == "__main__":
    unittest.main()
