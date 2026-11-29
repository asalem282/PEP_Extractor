"""Feuille « base » de l'export (24 colonnes du modèle client) et feuille de contrôle Controle_GWP.

Toutes les fiches sont fictives : aucun PDF, aucune valeur du corpus ni du classeur modèle.
"""
from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pep_extractor.base_export import BASE_COLUMNS, base_row  # noqa: E402
from pep_extractor.exports import SHEETS, export_all  # noqa: E402
from pep_extractor.store import value_key  # noqa: E402

HEADERS = ["PROD_BRAND", "PROD_MANUFACTURER_PRODUCT_NUMBER", "PROD_EAN", "PROD_UPC", "LOCAL_PRODUCT_DESCRIPTION", "PEP_IND",
           "PEP_OPERATOR", "PEP_VERSION", "PEP_COUNTRY_OF_VALIDITY", "PEP_UF", "PEP_LIFE_SPAN", "PEP_UFUD", "PEP_DATE_CREA",
           "PEP_DATE_VALIDITY", "DATA_TOTAL", "DATA_PRODUCTION", "DATA_TRANSPORT", "DATA_INSTALLATION", "DATA_USE",
           "DATA_END_OF_LIFE", "DATA_BENEFITS", "PEP_VERIFIED", "MODIFIED_BY_REXEL", "PROVIDED_BY_REXEL"]
DU, UF = "unité déclarée / produit", "unité fonctionnelle"


def gv(module, txt, *, ligne=2, page=3, table="T05", code="GWP-total", perim=DU, unite="kg CO2 eq.", fia="élevée",
       deduit="", etape="", col=None):
    num = float(txt.replace(",", ".")) if txt else None
    col = col or 90
    return {"table_id": table, "page": page, "ligne": ligne, "colonne": col,
            "indicateur_original": "Changement climatique - total" if code == "GWP-total" else "Réchauffement climatique",
            "indicateur_code": code, "unite": unite, "phase_originale": module or deduit or etape, "module": module,
            "module_deduit": deduit, "etape": etape, "valeur_texte": txt, "valeur_num": num, "perimetre": perim,
            "titre_tableau": "", "source": "texte", "lecteur": "géométrique", "fiabilite": fia, "alertes": [],
            "section": "", "indicateur_normalise": "", "notes": "", "statut": "ok", "double_lecture": "", "contexte": "",
            "reconnaissance": "intitulé",
            "bbox": [10.0 + 5 * col, 100.0 + 10 * ligne, 14.0 + 5 * col, 108.0 + 10 * ligne]}


def full_line(**kw):
    """Ligne complète fictive : A1-A3, A4, A5, B1-B7, C1-C4, D."""
    vals = [("A1-A3", "1,0E+01"), ("A4", "2,0E+00"), ("A5", "3,0E-01"), ("B1-B7", "4,0E+02"), ("C1-C4", "5,0E+00"),
            ("D", "-6,0E+00")]
    return [gv(m, t, col=i + 1, **kw) for i, (m, t) in enumerate(vals)]


def identity(**over):
    base = {"identifiant_pep": ("XXXX-00001-V02.01-FR", "élevée", "lu dans l'identifiant"),
            "version_pep": ("V02.01", "élevée", "lu dans l'identifiant"),
            "marque": ("Marque fictive", "à vérifier", "nom de marque le plus cité dans le texte"),
            "fabricant": ("Fabricant fictif", "élevée", "préfixe de l'identifiant"),
            "date_edition": ("07-2025", "élevée", "libellé « date d'édition »"),
            "duree_validite": ("5 ans", "élevée", "libellé « durée de validité »"),
            "unite_fonctionnelle": ("« Assurer une fonction fictive pendant 10 ans »", "à vérifier", "libellé « unité fonctionnelle » (paragraphe)"),
            "produit_de_reference": ("PRODUIT FICTIF 100", "à vérifier", "libellé « produit de référence » (tableau)"),
            "reference_commerciale": ("REF-0001", "à vérifier", "libellé « réf. / référence / product number »"),
            "references_couvertes": ("REF-0001, REF-0002, REF-0003", "à vérifier", "libellé « références couvertes »"),
            "nom_produit": ("Gamme fictive", "élevée", "titre de la première page, répété sur les autres pages")}
    base.update(over)
    return [{"champ": k, "valeur": v, "fiabilite": f, "methode": m, "page": 1, "extrait": v} for k, (v, f, m) in base.items()]


def res(values, *, ident=None, coef=None, sha="sha-fictif-1", carac=None):
    return {"fichier": "fiche_fictive.pdf", "sha256": sha, "statut": "ok", "n_pages": 4, "identite": ident or identity(),
            "indicateurs": values, "coefficients": coef or [], "caracteristiques": carac or [], "tableaux": [],
            "avertissements": [], "stats": {}}


def row_of(r, validations=None):
    row, decisions, warnings = base_row(r, validations or {})
    return dict(zip(BASE_COLUMNS, row)), decisions, warnings


class TestStructure(unittest.TestCase):
    def test_colonnes_exactes_et_ordre(self):
        self.assertEqual(BASE_COLUMNS, HEADERS)
        self.assertEqual(SHEETS["base"], HEADERS)
        self.assertEqual(list(SHEETS)[0], "base")

    def test_classeur_exporte(self):
        with tempfile.TemporaryDirectory() as td:
            info = export_all([res(full_line())], td, label="test")
            wb = load_workbook(info["excel"], read_only=True)
            self.assertEqual(wb.sheetnames[0], "base")
            self.assertIn("Controle_GWP", wb.sheetnames)
            rows = list(wb["base"].iter_rows(values_only=True))
            self.assertEqual(list(rows[0]), HEADERS)
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(len(r) == 24 for r in rows))


class TestFormatNumerique(unittest.TestCase):
    def test_cellules_gwp_numeriques_format_scientifique_sans_perte(self):
        vals = full_line()
        vals[0].update(valeur_texte="1,23456789012345E+04", valeur_num=12345.6789012345)   # A1-A3, nombreux chiffres
        vals[5].update(valeur_texte="-6,0E+00", valeur_num=-6.0)                              # D négatif
        vals[1].update(valeur_texte="0,00E+00", valeur_num=0.0)                               # A4 nul
        expected_total = math.fsum([12345.6789012345, 0.0, 0.3, 400.0, 5.0])  # somme exacte, comme le code
        with tempfile.TemporaryDirectory() as td:
            info = export_all([res(vals)], td, label="test")
            ws = load_workbook(info["excel"])["base"]
            hdr = [c.value for c in ws[1]]
            cells = {h: ws.cell(2, i + 1) for i, h in enumerate(hdr)}
        for col in ("DATA_TOTAL", "DATA_PRODUCTION", "DATA_TRANSPORT", "DATA_INSTALLATION", "DATA_USE", "DATA_END_OF_LIFE",
                    "DATA_BENEFITS"):
            with self.subTest(colonne=col):
                c = cells[col]
                self.assertEqual(c.data_type, "n")
                self.assertIsInstance(c.value, (int, float))
                self.assertEqual(c.number_format, "0.00E+00")
        self.assertEqual(cells["DATA_PRODUCTION"].value, 12345.6789012345)  # valeur complète, non arrondie
        self.assertEqual(cells["DATA_TRANSPORT"].value, 0)
        self.assertEqual(cells["DATA_BENEFITS"].value, -6.0)
        self.assertEqual(cells["DATA_TOTAL"].value, expected_total)
        self.assertNotEqual(cells["PEP_VERSION"].number_format, "0.00E+00")  # format réservé aux valeurs GWP


class TestUneLigneSansExtrapolation(unittest.TestCase):
    def test_une_seule_ligne_valeurs_non_multipliees(self):
        coef = [{"valeur_texte": "0,75", "valeur_num": 0.75, "cles_ligne": "REF-0002", "entete_colonne": "Fabrication",
                 "page": 5, "table_id": "T09", "titre_tableau": "Coefficients d'extrapolation", "ligne": 2, "colonne": 2,
                 "indicateur_code": "", "phase_originale": "Fabrication", "etape": "Fabrication", "module": "",
                 "module_deduit": "A1-A3", "notes": "", "fiabilite": "élevée", "alertes": [], "source": "texte",
                 "lecteur": "géométrique", "double_lecture": "", "contexte": "", "bbox": [1, 1, 2, 2]}]
        with tempfile.TemporaryDirectory() as td:
            info = export_all([res(full_line(), coef=coef)], td, label="test")
            rows = list(load_workbook(info["excel"], read_only=True)["base"].iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)  # pas de ligne pour REF-0002 / REF-0003
        d = dict(zip(HEADERS, rows[0]))
        self.assertEqual(d["DATA_PRODUCTION"], 10.0)  # valeur du PDF, sans coefficient

    def test_doublon_d_une_meme_fiche_une_seule_ligne(self):
        with tempfile.TemporaryDirectory() as td:
            info = export_all([res(full_line()), res(full_line())], td, label="test")
            rows = list(load_workbook(info["excel"], read_only=True)["base"].iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)


class TestPhases(unittest.TestCase):
    def test_correspondance_directe_et_total_sans_D(self):
        d, _, w = row_of(res(full_line()))
        self.assertEqual((d["DATA_PRODUCTION"], d["DATA_TRANSPORT"], d["DATA_INSTALLATION"], d["DATA_USE"],
                          d["DATA_END_OF_LIFE"], d["DATA_BENEFITS"]), (10.0, 2.0, 0.3, 400.0, 5.0, -6.0))
        self.assertAlmostEqual(d["DATA_TOTAL"], 10.0 + 2.0 + 0.3 + 400.0 + 5.0)
        self.assertEqual(w, [])

    def test_sous_phases_completes_additionnees(self):
        vals = [v for v in full_line() if v["module"] not in ("A1-A3", "B1-B7")]
        vals += [gv("A1", "1,0E+00", col=21), gv("A2", "2,0E+00", col=22), gv("A3", "3,0E+00", col=23)]
        vals += [gv(f"B{i}", f"{i},0E+00", col=30 + i) for i in range(1, 8)]
        d, decisions, _ = row_of(res(vals))
        self.assertAlmostEqual(d["DATA_PRODUCTION"], 6.0)
        self.assertAlmostEqual(d["DATA_USE"], 28.0)
        self.assertTrue(any(x["colonne_base"] == "DATA_USE" and "somme" in x["motif"] for x in decisions))

    def test_regroupement_prioritaire_sur_les_sous_phases(self):
        vals = full_line() + [gv(f"B{i}", "1,0E+00", col=30 + i) for i in range(1, 8)]
        d, _, _ = row_of(res(vals))
        self.assertEqual(d["DATA_USE"], 400.0)  # B1-B7 écrit, les sous-phases ne sont pas ajoutées

    def test_seul_B6_fourni(self):
        vals = [v for v in full_line() if v["module"] != "B1-B7"] + [gv("B6", "7,0E+01", col=36)]
        d, _, _ = row_of(res(vals))
        self.assertEqual(d["DATA_USE"], 70.0)

    def test_sous_phases_incompletes_cellule_vide(self):
        vals = [v for v in full_line() if v["module"] != "B1-B7"] + [gv("B1", "1,0E+00", col=31), gv("B6", "6,0E+00", col=36)]
        d, decisions, w = row_of(res(vals))
        self.assertIsNone(d["DATA_USE"])
        self.assertIsNone(d["DATA_TOTAL"])
        self.assertTrue(any(x["colonne_base"] == "DATA_USE" and "incompl" in x["motif"] for x in decisions))
        self.assertTrue(w)

    def test_regroupement_a_cheval_non_reparti(self):
        vals = [v for v in full_line() if v["module"] != "B1-B7"] + [
            gv("B1-B7", "", col=40), gv("B1", "1,0E+00", col=31), gv("B2", "2,0E+00", col=32), gv("B6", "6,0E+00", col=36),
            gv("B3-B5,B7", "0,0E+00", col=37)]
        vals = [v for v in vals if v["valeur_texte"]]
        d, _, _ = row_of(res(vals))
        self.assertAlmostEqual(d["DATA_USE"], 9.0)  # B1 + B2 + B6 + (B3-B5,B7) couvrent B1…B7 sans recouvrement

    def test_modules_deduits_du_nom_d_etape(self):
        vals = [gv("", t, deduit=m, col=i + 1) for i, (m, t) in enumerate(
            [("A1-A3", "1,0E+01"), ("A4", "2,0E+00"), ("A5", "3,0E-01"), ("B1-B7", "4,0E+02"), ("C1-C4", "5,0E+00"), ("D", "-6,0E+00")])]
        d, decisions, _ = row_of(res(vals))
        self.assertEqual(d["DATA_PRODUCTION"], 10.0)
        self.assertTrue(any("déduit" in x["motif"] for x in decisions if x["colonne_base"] == "DATA_PRODUCTION"))

    def test_total_ecrit_dans_le_pdf_non_utilise_a_la_place(self):
        vals = full_line() + [gv("", "9,99E+02", etape="Total", col=50)]
        d, decisions, _ = row_of(res(vals))
        self.assertAlmostEqual(d["DATA_TOTAL"], 417.3)  # somme des 5 phases, pas le total écrit
        self.assertTrue(any(x["colonne_base"] == "DATA_TOTAL" and "9,99E+02" in x["motif"] for x in decisions))


class TestDecisionsHumaines(unittest.TestCase):
    def test_valeur_a_verifier_laissee_vide_avec_avertissement(self):
        vals = full_line()
        vals[3]["fiabilite"] = "à vérifier"  # B1-B7
        d, decisions, w = row_of(res(vals))
        self.assertIsNone(d["DATA_USE"])
        self.assertIsNone(d["DATA_TOTAL"])
        self.assertEqual(d["DATA_PRODUCTION"], 10.0)
        self.assertTrue(any("DATA_USE" in m for m in w))

    def test_validation_humaine_rend_la_valeur_exportable(self):
        vals = full_line()
        vals[3]["fiabilite"] = "à vérifier"
        V = {value_key(vals[3]): {"etat": "validée", "correction": ""}}
        d, _, w = row_of(res(vals), V)
        self.assertEqual(d["DATA_USE"], 400.0)
        self.assertEqual(w, [])

    def test_correction_remplace_la_valeur_retenue(self):
        vals = full_line()
        V = {value_key(vals[0]): {"etat": "erronée", "correction": "1,5E+01", "valeur_extraite": "1,0E+01"}}
        d, decisions, _ = row_of(res(vals), V)
        self.assertEqual(d["DATA_PRODUCTION"], 15.0)
        x = next(x for x in decisions if x["colonne_base"] == "DATA_PRODUCTION")
        self.assertEqual((x["valeur_extraite"], x["correction"], x["page"]), ("1,0E+01", "1,5E+01", 3))
        self.assertIn("corrig", x["motif"])

    def test_erronee_sans_correction_laissee_vide(self):
        vals = full_line()
        V = {value_key(vals[0]): {"etat": "erronée", "correction": ""}}
        d, _, w = row_of(res(vals), V)
        self.assertIsNone(d["DATA_PRODUCTION"])
        self.assertTrue(w)

    def test_controle_gwp_conserve_original_correction_et_source(self):
        vals = full_line()
        r = res(vals)
        r["validations"] = {value_key(vals[0]): {"etat": "erronée", "correction": "1,5E+01"}}
        with tempfile.TemporaryDirectory() as td:
            info = export_all([r], td, label="test")
            ws = load_workbook(info["excel"], read_only=True)["Controle_GWP"]
            rows = list(ws.iter_rows(values_only=True))
        hdr = list(rows[0])
        recs = [dict(zip(hdr, x)) for x in rows[1:]]
        v = next(x for x in recs if x["type_ligne"] == "valeur" and x["valeur_extraite"] == "1,0E+01")
        self.assertEqual((v["valeur_corrigee"], v["valeur_retenue"], v["page"]), ("1,5E+01", "1,5E+01", 3))
        self.assertEqual(v["colonne_base"], "DATA_PRODUCTION")
        self.assertTrue(info["avertissements_base"] == [] or isinstance(info["avertissements_base"], list))


class TestIndicateursEtPerimetre(unittest.TestCase):
    def test_ancien_gwp_n_alimente_pas_base(self):
        vals = [dict(v, indicateur_code="GWP") for v in full_line()]
        d, decisions, w = row_of(res(vals))
        self.assertTrue(all(d[c] is None for c in HEADERS if c.startswith("DATA_")))
        self.assertTrue(any("GWP" in x["motif"] for x in decisions))

    def test_gwp_total_seul_utilise_quand_les_deux_existent(self):
        vals = full_line() + [dict(v, indicateur_code="GWP", ligne=9, valeur_texte="9,0E+09", valeur_num=9e9) for v in full_line()]
        d, _, _ = row_of(res(vals))
        self.assertEqual(d["DATA_PRODUCTION"], 10.0)

    def test_unite_declaree_preferee_a_l_unite_fonctionnelle(self):
        vals = full_line(perim=DU) + [dict(v, perimetre=UF, ligne=7, page=4, valeur_texte="8,0E+00", valeur_num=8.0)
                                      for v in full_line(perim=UF)]
        d, _, _ = row_of(res(vals))
        self.assertEqual(d["DATA_PRODUCTION"], 10.0)

    def test_unite_fonctionnelle_seule_non_convertie(self):
        d, decisions, w = row_of(res(full_line(perim=UF)))
        self.assertTrue(all(d[c] is None for c in HEADERS if c.startswith("DATA_")))
        self.assertTrue(any("unité fonctionnelle" in x["motif"] for x in decisions))
        self.assertTrue(w)

    def test_deux_lignes_du_produit_contradictoires(self):
        other = [dict(v, ligne=8, page=6, valeur_texte="7,7E+01", valeur_num=77.0) for v in full_line()]
        d, decisions, w = row_of(res(full_line() + other))
        self.assertIsNone(d["DATA_PRODUCTION"])
        self.assertTrue(any("plusieurs" in x["motif"] for x in decisions if x["colonne_base"] == "DATA_PRODUCTION"))

    def test_ligne_de_suite_du_meme_produit_acceptee(self):
        main = [v for v in full_line() if v["module"] != "B1-B7"] + [gv("B1-B7", "4,0E+02", col=4)]
        suite = [gv("B1-B7", "4,0E+02", page=4, ligne=2, table="T06", col=1)] + \
                [gv(f"B{i}", "1,0E+00", page=4, ligne=2, table="T06", col=1 + i) for i in range(1, 8)]
        d, _, _ = row_of(res(main + suite))
        self.assertEqual(d["DATA_USE"], 400.0)

    def test_unite_non_reconnue(self):
        d, decisions, _ = row_of(res(full_line(unite="t CO2 eq")))
        self.assertIsNone(d["DATA_PRODUCTION"])
        self.assertTrue(any("unité" in x["motif"] for x in decisions))


class TestMetadonnees(unittest.TestCase):
    def test_champs_recopies_et_champs_vides(self):
        carac = [{"categorie": "durée de vie", "intitule_original": "durée de vie de référence de", "valeur_texte": "12",
                  "unite": "ans", "page": 2}]
        d, decisions, _ = row_of(res(full_line(), carac=carac))
        self.assertEqual(d["PEP_VERSION"], "V02.01")
        self.assertEqual(d["PEP_DATE_CREA"], "07/2025")
        self.assertEqual(d["PEP_UF"], "« Assurer une fonction fictive pendant 10 ans »")
        self.assertEqual(d["PEP_LIFE_SPAN"], "12")
        self.assertEqual(d["PROD_MANUFACTURER_PRODUCT_NUMBER"], "REF-0001")
        self.assertEqual(d["LOCAL_PRODUCT_DESCRIPTION"], "PRODUIT FICTIF 100")
        for c in ("PROD_EAN", "PROD_UPC", "PEP_OPERATOR", "PEP_COUNTRY_OF_VALIDITY", "PEP_UFUD",
                  "PEP_DATE_VALIDITY", "PEP_VERIFIED", "MODIFIED_BY_REXEL", "PROVIDED_BY_REXEL"):
            with self.subTest(colonne=c):
                self.assertIsNone(d[c])

    def test_marque_absente_le_fabricant_est_repris(self):
        # la marque n'est connue que par le nom le plus cité (heuristique) : on reprend le fabricant
        d, decisions, _ = row_of(res(full_line()))
        self.assertEqual(d["PROD_BRAND"], "Fabricant fictif")
        self.assertTrue(any(x["colonne_base"] == "PROD_BRAND" and "fabricant" in x["motif"] for x in decisions))

    def test_marque_distincte_indiquee_dans_le_pep(self):
        d, _, _ = row_of(res(full_line(), ident=identity(marque=("Marque distincte", "élevée", "libellé « marque »"))))
        self.assertEqual(d["PROD_BRAND"], "Marque distincte")

    def test_ni_marque_ni_fabricant(self):
        d, _, _ = row_of(res(full_line(), ident=identity(marque=("", "manquante", ""), fabricant=("", "manquante", ""))))
        self.assertIsNone(d["PROD_BRAND"])

    def test_pep_ind_toujours_ind19(self):
        for r in (res(full_line()), res([]), res([dict(v, indicateur_code="GWP") for v in full_line()])):
            with self.subTest():
                self.assertEqual(row_of(r)[0]["PEP_IND"], "IND19")

    def test_duree_de_vie_sans_mention_de_reference_non_recopiee(self):
        carac = [{"categorie": "durée de vie", "intitule_original": "pendant", "valeur_texte": "20", "unite": "ans", "page": 2}]
        d, _, _ = row_of(res(full_line(), carac=carac))
        self.assertIsNone(d["PEP_LIFE_SPAN"])

    def test_formats_de_date(self):
        for raw, want in (("05-2024", "05/2024"), ("8-2026", "08/2026"), ("07/2023", "07/2023"), ("January 2025", "01/2025"),
                          ("mars 2024", "03/2024"), ("05/03/2014", None)):
            with self.subTest(raw=raw):
                d, _, _ = row_of(res(full_line(), ident=identity(date_edition=(raw, "élevée", "libellé"))))
                self.assertEqual(d["PEP_DATE_CREA"], want)

    def test_valeur_melee_a_un_autre_libelle_non_recopiee(self):
        d, decisions, _ = row_of(res(full_line(), ident=identity(produit_de_reference=(
            "PRODUIT FICTIF 100 (Z9-000001) Product Category: Appareil fictif", "à vérifier",
            "libellé « produit de référence » (tableau)"))))
        self.assertIsNone(d["LOCAL_PRODUCT_DESCRIPTION"])
        self.assertTrue(any(x["colonne_base"] == "LOCAL_PRODUCT_DESCRIPTION" and "autre libellé" in x["motif"]
                            for x in decisions))

    def test_reference_heuristique_non_recopiee(self):
        d, _, _ = row_of(res(full_line(), ident=identity(
            reference_commerciale=("4-A500", "à vérifier", "code repéré dans le libellé du produit de référence"))))
        self.assertIsNone(d["PROD_MANUFACTURER_PRODUCT_NUMBER"])


if __name__ == "__main__":
    unittest.main()
