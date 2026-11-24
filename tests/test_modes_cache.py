"""Le mode demandé est réellement exécuté, même si un résultat de l'autre mode est en cache.

Le cache de la lecture IA (Docling) est simulé par un fichier préparé à la main : aucun modèle n'est chargé.
Le PDF est créé à la volée (aucun PDF du corpus).
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pep_extractor import parsing  # noqa: E402


def make_pdf(path: Path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Changement climatique - total  kg CO2 eq.  1,23E+01  4,56E-01")
    doc.save(path)


def write_complete_cache(cache: Path, pdf: Path) -> Path:
    """Ce que laisse un traitement en mode complet : un cache Docling non marqué « fast »."""
    digest = parsing.sha256_file(pdf)
    f = cache / f"{digest}.v{parsing.PARSER_VERSION}.json"
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"file": pdf.name, "sha256": digest, "n_pages": 1, "parser_version": parsing.PARSER_VERSION,
                             "ocr_pages": [], "ocr_info": {}, "items": [{"page": 1, "order": 0, "label": "text",
                             "text": "élément de la lecture IA", "bbox": [0, 0, 1, 1], "ocr": False}],
                             "tables": [{"page": 1, "order": 0, "marqueur": "lecture IA"}]}), "utf-8")
    return f


class TestModeRapideApresComplet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.pdf, self.cache = d / "fiche.pdf", d / "cache"
        make_pdf(self.pdf)
        self.cache_file = write_complete_cache(self.cache, self.pdf)
        self.cache_before = self.cache_file.read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def test_rapide_ignore_le_cache_du_mode_complet(self):
        out = parsing.parse_pdf(self.pdf, self.cache, fast=True)
        self.assertEqual(out["mode"], "rapide (lecture géométrique seule)")
        self.assertEqual(out["tables"], [])   # aucune table de la lecture IA
        self.assertEqual(out["items"], [])
        self.assertEqual(self.cache_file.read_bytes(), self.cache_before)  # le cache du mode complet est préservé

    def test_complet_reutilise_son_cache(self):
        out = parsing.parse_pdf(self.pdf, self.cache, fast=False)
        self.assertEqual(out["mode"], "complet (double lecture)")
        self.assertEqual(out["tables"][0]["marqueur"], "lecture IA")


class TestApplication(unittest.TestCase):
    """Même scénario par l'API : fiche déjà traitée en mode complet, puis « Retraiter » en mode rapide."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        os.environ["PEP_DATA_DIR"] = str(d / "donnees")
        os.environ["PEP_EXPORT_DIR"] = str(d / "exports")
        import pep_extractor.server as server
        self.server = importlib.reload(server)
        from fastapi.testclient import TestClient
        self.client = TestClient(self.server.app)
        self.pdf = d / "fiche.pdf"
        make_pdf(self.pdf)
        write_complete_cache(self.server.store.cache, self.pdf)
        self.doc_id, _ = self.server.store.add(self.pdf, "dossier")

    def tearDown(self):
        self.server.store.db.close()
        os.environ.pop("PEP_DATA_DIR", None)
        os.environ.pop("PEP_EXPORT_DIR", None)
        self.tmp.cleanup()

    def test_retraiter_en_rapide_execute_le_mode_rapide(self):
        r = self.client.post("/api/traiter", json={"ids": [self.doc_id], "mode": "rapide"}).json()
        self.assertTrue(r["lance"])
        for _ in range(200):
            if not self.server.worker.state["actif"]:
                break
            time.sleep(0.05)
        res = self.server.store.load_result(self.doc_id)
        self.assertEqual(res["mode"], "rapide (lecture géométrique seule)")


if __name__ == "__main__":
    unittest.main()
