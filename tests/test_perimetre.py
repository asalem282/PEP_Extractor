"""Périmètre d'un tableau (unité fonctionnelle / unité déclarée) lu dans son titre et le texte voisin.

Cas réel (texte reformulé) : titre « … à l'échelle de l'équipement », puis une phrase d'introduction qui cite à la
fois l'équipement et l'unité fonctionnelle pour expliquer la conversion. Le titre, sans ambiguïté, doit l'emporter.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pep_extractor.tables import table_context  # noqa: E402


def doc_with(texts: list[str]) -> tuple[dict, dict]:
    items = [{"page": 1, "bbox": [50, 100 + 20 * i, 500, 112 + 20 * i], "label": "text", "text": t}
             for i, t in enumerate(texts)]
    table = {"page": 1, "bbox": [50, 100 + 20 * len(texts) + 10, 500, 600], "titles": [], "label_head": []}
    return {"items": items}, table


TITLE_EQ = "IMPACTS ENVIRONNEMENTAUX DU PRODUIT A L'ECHELLE DE L'EQUIPEMENT"
INTRO_MIXED = ("Le tableau présente les indicateurs pour le produit à l'échelle de l'équipement. Pour la durée de vie "
               "de référence, prendre les impacts de l'unité fonctionnelle multipliés par 5.")


class TestPerimetre(unittest.TestCase):
    def test_titre_sans_ambiguite_prioritaire_sur_phrase_mixte(self):
        doc, table = doc_with([TITLE_EQ, INTRO_MIXED])
        self.assertEqual(table_context(doc, table)["scope"], "unité déclarée / produit")

    def test_titre_unite_fonctionnelle_reste_unite_fonctionnelle(self):
        doc, table = doc_with(["IMPACTS ENVIRONNEMENTAUX A L'ECHELLE DE L'UNITE FONCTIONNELLE",
                               "Les résultats ont été obtenus selon les méthodes de la norme."])
        self.assertEqual(table_context(doc, table)["scope"], "unité fonctionnelle")

    def test_phrase_mixte_seule_inchangee(self):
        # sans autre indice, la règle existante (dernier terme cité) s'applique toujours
        doc, table = doc_with([INTRO_MIXED])
        self.assertEqual(table_context(doc, table)["scope"], "unité fonctionnelle")

    def test_aucun_indice_reste_vide(self):
        doc, table = doc_with(["Indicateurs d'impact environnemental", "Résultats détaillés par étape"])
        self.assertEqual(table_context(doc, table)["scope"], "")


if __name__ == "__main__":
    unittest.main()
