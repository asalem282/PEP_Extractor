"""Contrôle humain des valeurs GWP-total : liste « À vérifier », validation, correction, provenance.

Lancer : .venv/bin/python -m unittest discover -s tests -v
Les tests n'utilisent ni PDF ni données locales : tout est créé dans un dossier temporaire.
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pep_extractor.semantics import classify_indicator  # noqa: E402
from pep_extractor.store import Store, value_key  # noqa: E402


def val(**kw) -> dict:
    """Valeur d'indicateur au format produit par le moteur (tables.py)."""
    v = {"table_id": "T05", "page": 3, "ligne": 2, "colonne": 1, "section": "Indicateurs d'impact",
         "indicateur_original": "Changement climatique - total", "indicateur_code": "GWP-total",
         "indicateur_normalise": "Changement climatique – total", "reconnaissance": "intitulé", "unite": "kg CO2 eq.",
         "phase_originale": "Fabrication", "module": "A1-A3", "module_deduit": "", "etape": "Fabrication",
         "valeur_texte": "1,23E+01", "valeur_num": 12.3, "notes": "", "perimetre": "unité fonctionnelle",
         "titre_tableau": "Impacts environnementaux", "contexte": "", "source": "texte", "lecteur": "géométrique",
         "double_lecture": "identique", "statut": "ok", "alertes": [], "bbox": [100.0, 200.0, 130.0, 208.0],
         "fiabilite": "élevée"}
    v.update(kw)
    return v


def result(values: list[dict]) -> dict:
    return {"fichier": "fiche.pdf", "sha256": "abc123", "statut": "à vérifier", "n_pages": 4, "identite": [],
            "indicateurs": values, "coefficients": [], "caracteristiques": [], "tableaux": [], "avertissements": [],
            "stats": {}}


SURE = val()
DOUBTFUL = val(colonne=2, phase_originale="Distribution", module="A4", valeur_texte="7.77E-03", valeur_num=0.00777,
               bbox=[150.0, 200.0, 170.0, 208.0], fiabilite="à vérifier",
               alertes=["double lecture : valeur lue différemment (« 7.71E-03 »)"])
GROUPED = val(colonne=3, phase_originale="Fin de vie", module="C1-C4", valeur_texte="2,0E-01", valeur_num=0.2,
              bbox=[190.0, 200.0, 210.0, 208.0])
DEDUCED = val(colonne=4, phase_originale="Phase d'usage", module="", module_deduit="B1-B7", etape="Utilisation",
              valeur_texte="3,1", valeur_num=3.1, bbox=[230.0, 200.0, 245.0, 208.0])
NO_SCOPE = val(table_id="T07", page=4, ligne=1, colonne=1, perimetre="", valeur_texte="9,9", valeur_num=9.9,
               bbox=[100.0, 300.0, 120.0, 308.0])
OLD_GWP = val(table_id="T08", page=4, ligne=3, colonne=1, indicateur_original="Contribution au réchauffement climatique",
              indicateur_code="GWP", indicateur_normalise="Réchauffement climatique (référentiel antérieur à EN 15804+A2)",
              valeur_texte="4,4", valeur_num=4.4, bbox=[100.0, 400.0, 120.0, 408.0])
FOSSIL = val(ligne=3, indicateur_original="Changement climatique - fossile", indicateur_code="GWP-fossil",
             valeur_texte="1,20E+01", bbox=[100.0, 212.0, 130.0, 220.0])


class TempStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = Store(self.dir)
        self.doc_id, _ = self.store.add(self.dir / "fiche.pdf", "import")
        self.res = result([copy.deepcopy(v) for v in (SURE, DOUBTFUL, GROUPED, DEDUCED, NO_SCOPE, OLD_GWP, FOSSIL)])
        self.store.save_result(self.doc_id, self.res)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def rows(self):
        from pep_extractor.review import review_rows
        return {r["cle"]: r for r in review_rows(self.store.load_result(self.doc_id),
                                                 self.store.load_validations(self.doc_id), self.store.get(self.doc_id))}


# --------------------------------------------------------------------------- GWP / GWP-total restent distincts
class TestIndicateursDistincts(unittest.TestCase):
    def test_ancien_libelle_sans_total_reste_gwp(self):
        for label in ("Contribution au réchauffement climatique", "Réchauffement climatique", "Global Warming",
                      "Contribution au changement climatique", "Participation à l'effet de serre",
                      "Contribution to global warming"):
            with self.subTest(label=label):
                self.assertEqual(classify_indicator(label)[0], "GWP")

    def test_libelle_total_reste_gwp_total(self):
        for label in ("Changement climatique - total", "Climate change – total (GWP)", "GWP-total", "GWP Total",
                      "Changement Climatique - Total", "Réchauffement climatique (PEF-GWP)",
                      "Potentiel de réchauffement global - total (PRG-total)",
                      "Global Warming Potential - total (GWP- total)"):
            with self.subTest(label=label):
                self.assertEqual(classify_indicator(label)[0], "GWP-total")

    def test_sous_indicateurs_inchanges(self):
        self.assertEqual(classify_indicator("Changement climatique - fossile")[0], "GWP-fossil")
        self.assertEqual(classify_indicator("Climate change - biogenic")[0], "GWP-biogenic")
        self.assertEqual(classify_indicator("Climate change - land use and land use change")[0], "GWP-luluc")


# --------------------------------------------------------------------------- liste « À vérifier »
class TestListeAVerifier(TempStore):
    def test_valeur_incertaine_dans_a_verifier(self):
        r = self.rows()[value_key(DOUBTFUL)]
        self.assertTrue(r["a_verifier"])
        self.assertEqual(r["etat"], "à vérifier")
        self.assertIn("double lecture", " ".join(r["raisons"]))

    def test_valeur_fiable_avec_perimetre_hors_liste(self):
        r = self.rows()[value_key(SURE)]
        self.assertFalse(r["a_verifier"])
        self.assertEqual(r["etat"], "non contrôlée")

    def test_ligne_porte_les_informations_de_controle(self):
        r = self.rows()[value_key(DOUBTFUL)]
        self.assertEqual(r["valeur_extraite"], "7.77E-03")
        self.assertEqual(r["unite"], "kg CO2 eq.")
        self.assertEqual(r["page"], 3)
        self.assertEqual(r["bbox"], DOUBTFUL["bbox"])
        self.assertEqual(r["perimetre"], "unité fonctionnelle")
        self.assertEqual(r["doc_id"], self.doc_id)

    def test_seuls_gwp_et_gwp_total_sont_listes(self):
        codes = {r["indicateur_code"] for r in self.rows().values()}
        self.assertEqual(codes, {"GWP-total", "GWP"})


class TestPerimetre(TempStore):
    def test_perimetre_absent_reste_inconnu_et_a_verifier(self):
        r = self.rows()[value_key(NO_SCOPE)]
        self.assertEqual(r["perimetre"], "Inconnu")
        self.assertFalse(r["perimetre_extrait"])
        self.assertTrue(r["a_verifier"])
        self.assertIn("périmètre non extrait", r["raisons"])

    def test_perimetre_non_deduit_d_une_autre_ligne(self):
        # même fiche, autre tableau avec un périmètre : il ne doit pas être recopié
        r = self.rows()[value_key(NO_SCOPE)]
        self.assertNotEqual(r["perimetre"], "unité fonctionnelle")
        self.assertEqual(self.store.load_result(self.doc_id)["indicateurs"][4]["perimetre"], "")


class TestPhases(TempStore):
    def test_regroupement_conserve(self):
        r = self.rows()[value_key(GROUPED)]
        self.assertEqual(r["module"], "C1-C4")
        self.assertEqual(r["phase_originale"], "Fin de vie")
        self.assertEqual(r["phase"], "C1-C4")
        self.assertFalse(r["module_est_deduit"])

    def test_module_deduit_signale(self):
        r = self.rows()[value_key(DEDUCED)]
        self.assertEqual(r["module"], "")
        self.assertEqual(r["phase"], "B1-B7")
        self.assertTrue(r["module_est_deduit"])
        self.assertEqual(r["phase_originale"], "Phase d'usage")

    def test_chaque_valeur_garde_sa_phase(self):
        rows = self.rows()
        for v in (SURE, DOUBTFUL, GROUPED, DEDUCED):
            with self.subTest(phase=v["phase_originale"]):
                self.assertEqual(rows[value_key(v)]["phase_originale"], v["phase_originale"])
                self.assertEqual(rows[value_key(v)]["valeur_extraite"], v["valeur_texte"])


class TestAncienGwpSepare(TempStore):
    def test_ancien_gwp_garde_son_code_et_son_libelle(self):
        r = self.rows()[value_key(OLD_GWP)]
        self.assertEqual(r["indicateur_code"], "GWP")
        self.assertEqual(r["indicateur_original"], "Contribution au réchauffement climatique")
        self.assertEqual(self.rows()[value_key(SURE)]["indicateur_code"], "GWP-total")


# --------------------------------------------------------------------------- décisions humaines
class TestValidation(TempStore):
    def test_validation_conserve_la_valeur_extraite(self):
        before = json.dumps(self.store.load_result(self.doc_id), sort_keys=True)
        self.store.set_validations(self.doc_id, [{"cle": value_key(DOUBTFUL), "etat": "validée"}])
        self.assertEqual(json.dumps(self.store.load_result(self.doc_id), sort_keys=True), before)
        rec = self.store.load_validations(self.doc_id)[value_key(DOUBTFUL)]
        self.assertEqual(rec["etat"], "validée")
        self.assertEqual(rec["valeur_extraite"], "7.77E-03")
        r = self.rows()[value_key(DOUBTFUL)]
        self.assertEqual(r["etat"], "validée")
        self.assertEqual(r["valeur_retenue"], "7.77E-03")
        self.assertEqual(r["origine"], "extraite")
        self.assertFalse(r["a_verifier"])

    def test_retrait_de_la_decision_remet_dans_la_liste(self):
        k = value_key(DOUBTFUL)
        self.store.set_validations(self.doc_id, [{"cle": k, "etat": "validée"}])
        self.store.set_validations(self.doc_id, [{"cle": k, "etat": ""}])
        self.assertTrue(self.rows()[k]["a_verifier"])


class TestCorrection(TempStore):
    def test_correction_garde_original_correction_et_source(self):
        k = value_key(DOUBTFUL)
        before = json.dumps(self.store.load_result(self.doc_id), sort_keys=True)
        self.store.set_validations(self.doc_id, [{"cle": k, "etat": "erronée", "correction": " 7.71E-03 "}])
        self.assertEqual(json.dumps(self.store.load_result(self.doc_id), sort_keys=True), before)
        rec = self.store.load_validations(self.doc_id)[k]
        self.assertEqual(rec["etat"], "erronée")
        self.assertEqual(rec["correction"], "7.71E-03")
        self.assertEqual(rec["valeur_extraite"], "7.77E-03")
        src = rec["source"]
        self.assertEqual((src["page"], src["table_id"], src["ligne"], src["colonne"]), (3, "T05", 2, 2))
        self.assertEqual(src["bbox"], DOUBTFUL["bbox"])
        self.assertEqual(src["sha256"], "abc123")
        self.assertEqual(src["indicateur_code"], "GWP-total")
        self.assertEqual(src["phase_originale"], "Distribution")
        self.assertEqual(src["unite"], "kg CO2 eq.")
        r = self.rows()[k]
        self.assertEqual(r["etat"], "corrigée")
        self.assertEqual(r["valeur_extraite"], "7.77E-03")
        self.assertEqual(r["correction"], "7.71E-03")
        self.assertEqual(r["valeur_retenue"], "7.71E-03")
        self.assertEqual(r["origine"], "corrigée manuellement")
        self.assertFalse(r["a_verifier"])

    def test_erronee_sans_correction_reste_a_verifier(self):
        k = value_key(SURE)
        self.store.set_validations(self.doc_id, [{"cle": k, "etat": "erronée", "correction": ""}])
        r = self.rows()[k]
        self.assertEqual(r["etat"], "erronée sans correction")
        self.assertIsNone(r["valeur_retenue"])
        self.assertEqual(r["origine"], "aucune")
        self.assertTrue(r["a_verifier"])
        self.assertEqual(r["valeur_extraite"], "1,23E+01")


# --------------------------------------------------------------------------- données existantes
class TestDonneesExistantes(unittest.TestCase):
    def test_ancien_format_de_validation_et_base_restent_lisibles(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # base créée avant l'ajout des colonnes n_valides / n_errones, validations au format d'origine
            db = sqlite3.connect(d / "pep.sqlite")
            db.executescript("""CREATE TABLE documents (id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL,
              path TEXT NOT NULL UNIQUE, source TEXT, sha256 TEXT, status TEXT NOT NULL DEFAULT 'en attente',
              message TEXT DEFAULT '', added_at REAL, processed_at REAL, duration REAL, pep_id TEXT DEFAULT '',
              fabricant TEXT DEFAULT '', produit TEXT DEFAULT '', n_pages INTEGER, stats TEXT DEFAULT '{}');
              INSERT INTO documents(filename, path, source, status) VALUES ('fiche.pdf', '/x/fiche.pdf', 'import', 'à vérifier');""")
            db.commit(); db.close()
            (d / "resultats").mkdir()
            (d / "validations").mkdir()
            res = result([copy.deepcopy(SURE), copy.deepcopy(DOUBTFUL)])
            (d / "resultats" / "1.json").write_text(json.dumps(res), "utf-8")
            old = {value_key(DOUBTFUL): {"etat": "erronée", "correction": "7.71E-03", "date": "2026-11-10 19:00"},
                   "1|9,9|orpheline": {"etat": "validée", "correction": "", "date": "2026-11-10 19:00"}}
            (d / "validations" / "1.json").write_text(json.dumps(old), "utf-8")

            st = Store(d)
            try:
                self.assertEqual(st.get(1)["filename"], "fiche.pdf")
                from pep_extractor.review import orphan_validations, review_rows
                rows = {r["cle"]: r for r in review_rows(st.load_result(1), st.load_validations(1))}
                r = rows[value_key(DOUBTFUL)]
                self.assertEqual(r["etat"], "corrigée")
                self.assertEqual(r["valeur_retenue"], "7.71E-03")
                self.assertEqual(r["valeur_extraite"], "7.77E-03")
                self.assertEqual(orphan_validations(st.load_result(1), st.load_validations(1)), ["1|9,9|orpheline"])
                # le fichier de validations d'origine n'a pas été réécrit à l'ouverture
                self.assertEqual(json.loads((d / "validations" / "1.json").read_text("utf-8")), old)
            finally:
                st.db.close()


# --------------------------------------------------------------------------- export
class TestExport(TempStore):
    def test_feuille_controle_gwp(self):
        from pep_extractor.exports import SHEETS, rows_for
        k = value_key(DOUBTFUL)
        self.store.set_validations(self.doc_id, [{"cle": k, "etat": "erronée", "correction": "7.71E-03"}])
        res = self.store.load_result(self.doc_id)
        res["validations"] = self.store.load_validations(self.doc_id)
        cols = SHEETS["Controle_GWP"]
        rows = [r for r in (dict(zip(cols, row)) for sheet, row in rows_for(res) if sheet == "Controle_GWP") if r["type_ligne"] == "valeur"]
        self.assertEqual(len(rows), 6)  # GWP-total + GWP, sans GWP-fossil
        by = {(r["page"], r["tableau"], r["ligne"], r["colonne"]): r for r in rows}
        r = by[(3, "T05", 2, 2)]
        self.assertEqual((r["valeur_extraite"], r["valeur_corrigee"], r["valeur_retenue"], r["origine_valeur"]),
                         ("7.77E-03", "7.71E-03", "7.71E-03", "corrigée manuellement"))
        self.assertEqual(by[(4, "T07", 1, 1)]["perimetre"], "Inconnu")
        self.assertEqual(by[(4, "T08", 3, 1)]["indicateur_code"], "GWP")


# --------------------------------------------------------------------------- API
class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["PEP_DATA_DIR"] = str(Path(cls.tmp.name) / "donnees")
        os.environ["PEP_EXPORT_DIR"] = str(Path(cls.tmp.name) / "exports")
        import pep_extractor.server as server
        cls.server = importlib.reload(server)
        from fastapi.testclient import TestClient
        cls.client = TestClient(cls.server.app)
        st = cls.server.store
        cls.doc_id, _ = st.add(Path(cls.tmp.name) / "fiche.pdf", "import")
        st.save_result(cls.doc_id, result([copy.deepcopy(v) for v in (SURE, DOUBTFUL, NO_SCOPE, OLD_GWP)]))

    @classmethod
    def tearDownClass(cls):
        cls.server.store.db.close()
        os.environ.pop("PEP_DATA_DIR", None)
        os.environ.pop("PEP_EXPORT_DIR", None)
        cls.tmp.cleanup()

    def test_liste_puis_correction(self):
        lst = self.client.get("/api/a-verifier").json()
        keys = {r["cle"] for r in lst["lignes"]}
        self.assertIn(value_key(DOUBTFUL), keys)
        self.assertIn(value_key(NO_SCOPE), keys)
        self.assertNotIn(value_key(SURE), keys)
        self.assertEqual(lst["lignes"][0]["fichier"], "fiche.pdf")
        r = self.client.post(f"/api/fiches/{self.doc_id}/valider",
                             json={"items": [{"cle": value_key(DOUBTFUL), "etat": "erronée", "correction": "7.71E-03"}]})
        self.assertEqual(r.status_code, 200)
        keys = {x["cle"] for x in self.client.get("/api/a-verifier").json()["lignes"]}
        self.assertNotIn(value_key(DOUBTFUL), keys)
        allrows = {x["cle"]: x for x in self.client.get("/api/a-verifier?toutes=1").json()["lignes"]}
        self.assertEqual(allrows[value_key(DOUBTFUL)]["origine"], "corrigée manuellement")
        self.assertIn(value_key(SURE), allrows)

    def test_fiche_expose_controle_et_orphelines(self):
        d = self.client.get(f"/api/fiches/{self.doc_id}").json()
        self.assertEqual(len(d["controle_gwp"]), 4)
        self.assertEqual(d["validations_orphelines"], [])


if __name__ == "__main__":
    unittest.main()
