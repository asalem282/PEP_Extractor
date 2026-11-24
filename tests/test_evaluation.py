"""Outil de mesure de l'extraction GWP face à la référence vérifiée à la main.

Données entièrement fictives : aucun PDF ni aucune valeur du corpus local.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pep_extractor.evaluation import evaluate, parse_reference, phase_tag  # noqa: E402

REF = """## 01 a.pdf p6 T12 l2 [GWP-total] unité=kg CO2 eq. | unité déclarée / produit
   Total     «Total» = 8,88E+00  [à vérifier]
   A1-A3*    «Produc- tion» = 5,55E+00  [à vérifier]
   C1-C4     «Fin de vie» = 2,22E-01
   D*        «Avan- tages» = - 3,33E+00
## 02 a.pdf p6 T12 l2 [GWP-total] unité=kg CO2 eq. | unité déclarée / produit
   Total     «Total» = 8,88E+00  [à vérifier]
   A1-A3*    «Produc- tion» = 5,55E+00  [à vérifier]
   C1-C4     «Fin de vie» = 2,22E-01
   D*        «Avan- tages» = - 3,33E+00
## 03 b.pdf p3 T05 l2 [Réchauffement climatique] unité=kg CO2 eq | unité fonctionnelle
   A1-A3     «Fabrication» = 0,00E+00
   A4        «Distribution» = 0,00E+00
   B1-B7*    «Phase d'usage» = 7.77E-03  [à vérifier]
"""


def v(page, tid, ligne, col, module, deduit, phase, txt, fia="élevée", code="GWP-total", etape="", label="GWP-total",
      unite="kg CO2 eq.", perim="unité déclarée / produit"):
    return {"page": page, "table_id": tid, "ligne": ligne, "colonne": col, "module": module, "module_deduit": deduit,
            "etape": etape, "phase_originale": phase, "valeur_texte": txt, "fiabilite": fia, "indicateur_code": code,
            "indicateur_original": label, "unite": unite, "perimetre": perim, "alertes": [], "bbox": [0, 0, 1, 1]}


def res(vals, statut="ok"):
    return {"statut": statut, "indicateurs": vals}


class TestReference(unittest.TestCase):
    def test_lecture_et_doublons(self):
        ref = parse_reference(REF)
        self.assertEqual(len(ref["lignes"]), 2)          # le bloc 02 duplique le 01 (même fiche importée deux fois)
        self.assertEqual(ref["doublons"], 1)
        self.assertEqual(sum(len(l["valeurs"]) for l in ref["lignes"]), 7)
        l0 = ref["lignes"][0]
        self.assertEqual((l0["fichier"], l0["page"], l0["table_id"], l0["ligne"]), ("a.pdf", 6, "T12", 2))
        self.assertEqual(l0["indicateur_original"], "GWP-total")
        self.assertEqual(l0["unite"], "kg CO2 eq.")
        self.assertEqual(l0["perimetre"], "unité déclarée / produit")
        self.assertEqual(l0["valeurs"][3], {"tag": "D*", "phase": "Avan- tages", "valeur": "- 3,33E+00", "fiabilite": "élevée"})
        self.assertEqual(l0["valeurs"][1]["fiabilite"], "à vérifier")

    def test_etiquette_de_phase(self):
        self.assertEqual(phase_tag({"module": "C1-C4", "module_deduit": "", "etape": ""}), "C1-C4")
        self.assertEqual(phase_tag({"module": "", "module_deduit": "B1-B7", "etape": "Utilisation"}), "B1-B7*")
        self.assertEqual(phase_tag({"module": "", "module_deduit": "", "etape": "Total"}), "Total")


class TestEvaluation(unittest.TestCase):
    def setUp(self):
        self.ref = parse_reference(REF)

    def good(self):
        return {
            "a.pdf": res([v(6, "T12", 2, 1, "", "", "Total", "8,88E+00", "à vérifier", etape="Total"),
                          v(6, "T12", 2, 2, "", "A1-A3", "Produc- tion", "5,55E+00", "à vérifier"),
                          v(6, "T12", 2, 3, "C1-C4", "", "Fin de vie", "2,22E-01"),
                          v(6, "T12", 2, 4, "", "D", "Avan- tages", "- 3,33E+00")]),
            "b.pdf": res([v(3, "T05", 2, 1, "A1-A3", "", "Fabrication", "0,00E+00", code="GWP", label="Réchauffement climatique", unite="kg CO2 eq", perim="unité fonctionnelle"),
                          v(3, "T05", 2, 2, "A4", "", "Distribution", "0,00E+00", code="GWP", label="Réchauffement climatique", unite="kg CO2 eq", perim="unité fonctionnelle"),
                          v(3, "T05", 2, 3, "", "B1-B7", "Phase d'usage", "7.77E-03", "à vérifier", code="GWP",
                            label="Réchauffement climatique", unite="kg CO2 eq", perim="unité fonctionnelle")]),
        }

    def test_tout_correct(self):
        s = evaluate(self.ref, self.good())["resume"]
        self.assertEqual(s["n_reference"], 7)
        self.assertEqual((s["correctes"], s["valeurs_correctes"], s["phases_correctes"]), (7, 7, 7))
        self.assertEqual((s["valeur_erronee"], s["phase_erronee"], s["manquantes"]), (0, 0, 0))
        self.assertEqual(s["corrections_necessaires"], 0)
        self.assertEqual(s["signalees_a_verifier"], 3)
        self.assertEqual(s["erreurs_non_signalees"], 0)
        self.assertEqual(s["codes"], {"GWP-total": 4, "GWP": 3})

    def test_regroupement_redistribue_est_une_erreur_de_phase(self):
        r = self.good()
        r["a.pdf"]["indicateurs"][2] = v(6, "T12", 2, 3, "C1", "", "Fin de vie", "2,22E-01")  # C1-C4 devenu C1
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["phase_erronee"], 1)
        self.assertEqual(s["valeurs_correctes"], 7)
        self.assertEqual(s["phases_correctes"], 6)
        self.assertEqual(s["erreurs_non_signalees"], 1)

    def test_valeur_mal_lue(self):
        r = self.good()
        r["b.pdf"]["indicateurs"][2]["valeur_texte"] = "7.71E-03"
        out = evaluate(self.ref, r)
        s = out["resume"]
        self.assertEqual((s["valeur_erronee"], s["valeurs_correctes"], s["phases_correctes"]), (1, 6, 7))
        self.assertEqual(s["erreurs_non_signalees"], 0)   # la valeur était signalée « à vérifier »
        bad = [d for d in out["details"] if d["resultat"] == "valeur_erronee"][0]
        self.assertEqual((bad["attendu"], bad["obtenu"]), ("7.77E-03", "7.71E-03"))

    def test_valeurs_identiques_dans_une_ligne_ne_se_confondent_pas(self):
        r = self.good()
        r["b.pdf"]["indicateurs"][1]["module"] = "A5"  # deux « 0,00E+00 » : un seul est mal rattaché
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual((s["correctes"], s["phase_erronee"]), (6, 1))

    def test_valeur_absente_et_fiche_en_erreur(self):
        r = self.good()
        del r["a.pdf"]["indicateurs"][3]
        r["b.pdf"] = res([], statut="erreur")
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["manquantes"], 4)
        self.assertEqual(s["corrections_necessaires"], 4)
        self.assertEqual(s["fiches_en_erreur"], ["b.pdf"])

    def test_valeur_sans_reference_comptee_a_part(self):
        r = self.good()
        r["a.pdf"]["indicateurs"].append(v(7, "T13", 1, 1, "A1-A3", "", "Fabrication", "9,9"))
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["hors_reference"], 1)
        self.assertEqual(s["correctes"], 7)

    def test_fiche_sans_reference_non_comparable(self):
        r = self.good()
        r["c.pdf"] = res([v(1, "T01", 1, 1, "A1-A3", "", "Fabrication", "1")])
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["fiches_sans_reference"], ["c.pdf"])
        self.assertEqual(s["n_reference"], 7)

    def test_ecarts_unite_perimetre_rapportes_sans_etre_comptes_comme_erreurs(self):
        r = self.good()
        for x in r["a.pdf"]["indicateurs"]:
            x["perimetre"] = ""
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["correctes"], 7)
        self.assertEqual(s["ecarts_perimetre"], 4)

    def test_ecart_de_formatage_compte_a_part(self):
        r = self.good()
        r["a.pdf"]["indicateurs"][3]["valeur_texte"] = "-3,33E+00"  # référence « - 3,33E+00 » : même nombre
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual(s["correctes"], 6)                 # correspondance textuelle exacte
        self.assertEqual(s["ecarts_formatage"], 1)
        self.assertEqual(s["correctes_numeriquement"], 7)   # même nombre et même phase
        self.assertEqual(s["valeur_erronee"], 1)            # le texte diffère : l'écart reste visible

    def test_vraie_erreur_n_est_pas_un_ecart_de_formatage(self):
        r = self.good()
        r["b.pdf"]["indicateurs"][2]["valeur_texte"] = "7.71E-03"
        s = evaluate(self.ref, r)["resume"]
        self.assertEqual((s["ecarts_formatage"], s["correctes_numeriquement"]), (0, 6))

    def test_restriction_aux_fiches_mesurees(self):
        from pep_extractor.evaluation import restrict
        sub = restrict(self.ref, {"b.pdf"})
        self.assertEqual([l["fichier"] for l in sub["lignes"]], ["b.pdf"])
        self.assertEqual(sub["fiches_exclues"], ["a.pdf"])
        s = evaluate(sub, {"b.pdf": self.good()["b.pdf"]})["resume"]
        self.assertEqual((s["n_reference"], s["correctes"], s["manquantes"]), (3, 3, 0))
        self.assertEqual(len(self.ref["lignes"]), 2)  # la référence d'origine n'est pas modifiée

    def test_la_reference_n_est_pas_modifiee(self):
        import copy
        before = copy.deepcopy(self.ref)
        evaluate(self.ref, self.good())
        self.assertEqual(self.ref, before)


if __name__ == "__main__":
    unittest.main()
