"""Exports Excel et CSV : une base de données « à plat », chaque valeur liée à sa fiche et à son contexte."""
from __future__ import annotations

import csv
import json
import math
import re
import time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_ROWS = 1_000_000


def _full_precision(value):
    """openpyxl écrit les nombres avec « %.16g » : un double qui demande 17 chiffres perd son dernier bit.
    repr() donne l'écriture la plus courte qui restitue exactement le nombre ; Excel la relit sans perte."""
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    return _openpyxl_safe_string(value)


from openpyxl.cell import _writer as _openpyxl_writer  # noqa: E402  (openpyxl==3.1.5, voir requirements.txt)

_openpyxl_safe_string = _openpyxl_writer.safe_string
_openpyxl_writer.safe_string = _full_precision
ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

from .base_export import BASE_COLUMNS, DATA_FORMAT, base_row
from .review import review_rows
from .store import gwp_summary, value_key

GWP_COLS = ["Total", "A1-A3", "A4", "A5", "B1-B7", "B1", "B2", "B3", "B4", "B5", "B6", "B7", "C1-C4", "C1", "C2", "C3", "C4", "D"]

SHEETS = {
    "base": BASE_COLUMNS,
    "Fiches": ["fichier", "statut", "identifiant_pep", "version_pep", "langue_declaree", "fabricant", "marque", "nom_produit",
               "produit_de_reference", "reference_commerciale", "nombre_references_couvertes", "categorie_produit",
               "date_edition", "duree_validite", "regles_pcr", "regles_psr", "habilitation_verificateur",
               "logiciel_base_de_donnees", "normes_citees", "unite_fonctionnelle", "site_web", "nb_pages", "pages_ocr",
               "mode_lecture", "nb_valeurs_indicateurs", "nb_fiabilite_elevee", "nb_a_verifier", "nb_cellules_vides",
               "nb_coefficients", "nb_caracteristiques", "nb_alertes", "nb_erreurs", "chemin_pdf",
               "nb_validees_manuellement", "nb_signalees_erronees",
               "statut_gwp_total", "nb_valeurs_gwp_total", "nb_gwp_a_verifier", "nb_gwp_validees", "nb_gwp_erronees"],
    "Identification": ["fichier", "identifiant_pep", "champ", "valeur", "fiabilite", "page", "methode", "extrait_source"],
    "GWP_total": ["fichier", "identifiant_pep", "fabricant", "nom_produit", "page", "tableau", "ligne", "perimetre",
                  "titre_tableau", "indicateur_original", "indicateur_code", "unite"] + GWP_COLS
                 + ["autres_phases", "modules_deduits_du_nom_d_etape", "fiabilite_ligne", "alertes",
                    "validation_ligne", "corrections_manuelles"],
    "Controle_GWP": ["type_ligne", "fichier", "identifiant_pep", "page", "tableau", "ligne", "colonne", "indicateur_original",
                     "indicateur_code", "unite", "phase_originale", "module", "module_deduit", "perimetre",
                     "valeur_extraite", "fiabilite", "etat_verification", "valeur_corrigee", "valeur_retenue",
                     "origine_valeur", "date_decision", "a_verifier", "raisons", "cadre_pdf",
                     "colonne_base", "valeur_base", "motif_base"],
    "Indicateurs": ["fichier", "identifiant_pep", "fabricant", "nom_produit", "page", "tableau", "ligne", "colonne",
                    "perimetre", "titre_tableau", "section", "indicateur_original", "indicateur_code",
                    "indicateur_normalise", "unite", "phase_originale", "etape", "module", "module_deduit",
                    "valeur_texte", "valeur_num", "notes", "statut", "fiabilite", "alertes", "source", "lecteur",
                    "double_lecture", "cadre_pdf", "validation", "valeur_corrigee", "date_validation"],
    "Caracteristiques": ["fichier", "identifiant_pep", "fabricant", "nom_produit", "categorie", "intitule_original",
                         "valeur_texte", "valeur_num", "unite", "fiabilite", "page", "methode", "extrait_source"],
    "Coefficients_CPEF": ["fichier", "identifiant_pep", "fabricant", "nom_produit", "page", "tableau", "titre_tableau",
                          "ligne", "colonne", "cles_ligne", "entete_colonne", "indicateur_code", "phase_originale",
                          "etape", "module", "module_deduit", "valeur_texte", "valeur_num", "notes", "fiabilite",
                          "alertes", "source", "lecteur", "double_lecture", "contexte",
                          "validation", "valeur_corrigee", "date_validation"],
    "Tableaux_bruts": ["fichier", "identifiant_pep", "page", "tableau", "type", "lecteur", "titre", "n_ligne"]
                      + [f"col_{i}" for i in range(1, 31)],
    "Avertissements": ["fichier", "identifiant_pep", "niveau", "message", "page"],
}

README = [
    ("PEP Extractor – lecture de l'export", ""),
    ("", ""),
    ("base", "Feuille principale au format du modèle client : 24 colonnes, une ligne par fiche PEP (produit de référence). "
             "Aucun coefficient d'extrapolation appliqué, aucune ligne pour les références couvertes. Colonnes DATA_* : "
             "GWP-total uniquement (l'ancien indicateur GWP n'est pas utilisé), par unité déclarée du produit. DATA_TOTAL = "
             "somme des cinq phases sans D. Cellule vide = information absente, ambiguë ou en attente de vérification : "
             "la raison est écrite dans Controle_GWP (lignes « décision base »)."),
    ("Fiches", "Une ligne par fiche PEP : identification, métadonnées et bilan de l'extraction."),
    ("Identification", "Chaque champ d'identification avec sa page, l'extrait source et la méthode."),
    ("GWP_total", "Changement climatique total, une ligne par tableau, une colonne par phase TELLE QUE PRÉSENTÉE dans la fiche. "
                  "Si la fiche regroupe des phases (ex. C1-C4), seule la colonne du regroupement est remplie. Aucune valeur n'est calculée."),
    ("Controle_GWP", "Lignes « valeur » : une ligne par valeur GWP-total (et ancien « Réchauffement climatique », code GWP) : valeur extraite, "
                     "décision humaine, valeur corrigée, valeur retenue et son origine (« extraite » ou « corrigée manuellement »), "
                     "page et cadre dans le PDF. « a_verifier » = oui tant qu'une décision est attendue."),
    ("Indicateurs", "Toutes les valeurs d'indicateurs (une ligne = une valeur) : indicateur, unité, phase, périmètre, page."),
    ("Caracteristiques", "Caractéristiques techniques repérées (masse, puissance, durée de vie, composition…) avec l'extrait source."),
    ("Coefficients_CPEF", "Tableaux de coefficients d'extrapolation / CPEF, valeur par valeur, avec les clés de ligne et l'en-tête de colonne. "
                          "Les coefficients ne sont JAMAIS appliqués."),
    ("Tableaux_bruts", "Tous les tableaux lus, cellule par cellule (relations lignes/colonnes préservées)."),
    ("Avertissements", "Erreurs, alertes et informations par fiche."),
    ("", ""),
    ("valeur_texte", "Valeur exactement telle qu'écrite dans le PDF."),
    ("valeur_num", "Même valeur convertie en nombre (sans arrondi) pour les calculs. Vide si la cellule n'est pas un nombre."),
    ("fiabilite", "« élevée » : tous les contrôles sont passés. « à vérifier » : au moins un contrôle a échoué (voir « alertes »). "
                  "« manquante » : cellule vide dans la fiche."),
    ("module", "Code de module écrit dans la fiche (A1-A3, B6, C1-C4, D…)."),
    ("module_deduit", "Code usuel déduit du nom d'étape quand la fiche n'écrit pas le code (ex. « Fabrication » → A1-A3). À utiliser en connaissance de cause."),
    ("perimetre", "Unité à laquelle se rapportent les valeurs (unité fonctionnelle ou unité déclarée / produit), d'après le titre du tableau."),
    ("double_lecture", "Résultat de la confrontation entre la lecture géométrique et la lecture par IA (TableFormer)."),
    ("source", "« texte » : valeur lue dans la couche texte du PDF. « OCR » : page sans texte exploitable, lue par reconnaissance optique (toujours à vérifier)."),
    ("statut_gwp_total", "Feuille Fiches : « ok » si un GWP-total a été trouvé et que chacune de ses valeurs est soit de fiabilité élevée, "
                         "soit validée par vous ; « à vérifier » sinon (y compris si aucun GWP-total n'a été trouvé)."),
    ("validation", "Contrôle manuel fait dans l'application : « validée » (vous avez confirmé la valeur face au PDF) ou « erronée » "
                   "(vous l'avez signalée fausse). Vide : valeur non contrôlée à la main."),
    ("valeur_corrigee", "Valeur correcte saisie par vous lors d'un signalement « erronée ». La valeur extraite d'origine n'est jamais écrasée."),
    ("validation_ligne", "Feuille GWP_total : « validée » si toutes les valeurs de la ligne sont validées, sinon le décompte."),
    ("cadre_pdf", "Position de la valeur dans la page (x0, y0, x1, y1 en points PDF, origine en haut à gauche)."),
]


def _clean(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = " | ".join(str(x) for x in v)
    if isinstance(v, str):
        return ILLEGAL.sub(" ", v)[:32000]
    return v


def _ident(res: dict) -> dict:
    return {f["champ"]: f["valeur"] for f in res.get("identite", [])}


def rows_for(res: dict, base: bool = True, doublon_de: str = ""):
    """Génère (feuille, ligne) pour une fiche ; ("__avertissements__", liste) pour la feuille base."""
    idt = _ident(res)
    fichier, pid = res.get("fichier", ""), idt.get("identifiant_pep", "")
    fab, prod = idt.get("fabricant", ""), idt.get("nom_produit", "")
    st = res.get("stats", {})
    V = res.get("validations") or {}
    def vinfo(v):
        x = V.get(value_key(v))
        return [x["etat"], x.get("correction", ""), x.get("date", "")] if x else ["", "", ""]
    allv = res.get("indicateurs", []) + res.get("coefficients", [])
    G = gwp_summary(res, V)
    n_ok = sum(1 for v in allv if vinfo(v)[0] == "validée")
    n_ko = sum(1 for v in allv if vinfo(v)[0] == "erronée")
    yield "Fiches", [fichier, res.get("statut", ""), pid] + [idt.get(k, "") for k in SHEETS["Fiches"][3:21]] + [
        res.get("n_pages", ""), ", ".join(str(p) for p in res.get("pages_ocr", [])), res.get("mode", ""),
        st.get("valeurs_indicateurs", ""), st.get("fiabilite_elevee", ""), st.get("a_verifier", ""), st.get("manquantes", ""),
        st.get("coefficients", ""), st.get("caracteristiques", ""), st.get("alertes", ""), st.get("erreurs", ""),
        res.get("chemin", ""), n_ok, n_ko, G["statut"], G["n"], G["a_verifier"], G["validees"], G["erronees"]]
    for f in res.get("identite", []):
        yield "Identification", [fichier, pid, f["champ"], f["valeur"], f["fiabilite"], f.get("page") or "", f["methode"], f["extrait"]]
    # ---- GWP : une ligne par ligne de tableau
    groups: dict = {}
    for v in res.get("indicateurs", []):
        if v["indicateur_code"] in ("GWP-total", "GWP"):
            groups.setdefault((v["table_id"], v["ligne"]), []).append(v)
    for (tid, ligne), vals in groups.items():
        v0 = vals[0]
        cols = {c: "" for c in GWP_COLS}
        others, deduced, alerts = [], False, []
        worst = "élevée"
        for v in vals:
            key = "Total" if v["etape"] == "Total" else (v["module"] or v["module_deduit"])
            if v["module_deduit"] and not v["module"]:
                deduced = True
            val = v["valeur_num"] if v["valeur_num"] is not None else v["valeur_texte"]
            if key in cols and cols[key] == "" and not (key == "Total" and v["module"] not in ("", "A-C")):
                cols[key] = val
            elif v["valeur_texte"]:
                others.append(f"{v['phase_originale'] or key or '?'} = {v['valeur_texte']}")
            if v["fiabilite"] == "à vérifier":
                worst = "à vérifier"
                alerts.extend(a for a in v["alertes"] if a not in alerts)
        vs = [vinfo(v) for v in vals]
        nv, ne = sum(1 for x in vs if x[0] == "validée"), sum(1 for x in vs if x[0] == "erronée")
        vline = "" if not nv + ne else "validée" if nv == len(vals) else f"{nv} validée(s), {ne} erronée(s) sur {len(vals)}"
        corr = [f"{v['phase_originale'] or v['etape'] or '?'} : {v['valeur_texte']} → {x[1] or '?'}" for v, x in zip(vals, vs) if x[0] == "erronée"]
        yield "GWP_total", [fichier, pid, fab, prod, v0["page"], tid, ligne, v0["perimetre"], v0["titre_tableau"],
                            v0["indicateur_original"], v0["indicateur_code"], v0["unite"]] + [cols[c] for c in GWP_COLS] + [
            " ; ".join(others), "oui" if deduced else "non", worst, " | ".join(alerts[:6]), vline, " ; ".join(corr)]
    if base and not doublon_de:
        brow, decisions, warns = base_row(res, V)
        yield "base", brow
        yield "__avertissements__", warns
    elif doublon_de:
        decisions = [{"colonne_base": "", "valeur_base": None, "cles": [],
                      "motif": f"même PDF que {doublon_de} (empreinte identique) : aucune ligne supplémentaire dans base"}]
    else:
        decisions = []
    used = {k: d for d in decisions for k in d.get("cles", [])}
    for r in review_rows(res, V):
        d = used.get(r["cle"], {})
        yield "Controle_GWP", ["valeur", fichier, pid, r["page"], r["table_id"], r["ligne"], r["colonne"], r["indicateur_original"],
                               r["indicateur_code"], r["unite"], r["phase_originale"], r["module"], r["module_deduit"],
                               r["perimetre"], r["valeur_extraite"], r["fiabilite"], r["etat"], r["correction"],
                               r["valeur_retenue"] or "", r["origine"], r["date_decision"], "oui" if r["a_verifier"] else "non",
                               " | ".join(r["raisons"]), ", ".join(str(x) for x in r["bbox"]) if r["bbox"] else "",
                               d.get("colonne_base", ""), d.get("valeur_base", ""), d.get("motif", "")]
    for d in decisions:
        yield "Controle_GWP", ["décision base", fichier, pid, d.get("page", ""), d.get("table_id", ""), d.get("ligne", ""), "",
                               "", "", "", "", "", "", "", d.get("valeur_extraite") or "", "", "", d.get("correction") or "",
                               "", "", "", "", "", "", d["colonne_base"],
                               "" if d.get("valeur_base") is None else d["valeur_base"], d["motif"]]
    for v in res.get("indicateurs", []):
        yield "Indicateurs", [fichier, pid, fab, prod, v["page"], v["table_id"], v["ligne"], v["colonne"], v["perimetre"],
                              v["titre_tableau"], v["section"], v["indicateur_original"], v["indicateur_code"],
                              v["indicateur_normalise"], v["unite"], v["phase_originale"], v["etape"], v["module"],
                              v["module_deduit"], v["valeur_texte"], v["valeur_num"] if v["valeur_num"] is not None else "",
                              v["notes"], v["statut"], v["fiabilite"], " | ".join(v["alertes"]), v["source"], v["lecteur"],
                              v["double_lecture"], ", ".join(str(x) for x in v["bbox"]) if v.get("bbox") else ""] + vinfo(v)
    for c in res.get("caracteristiques", []):
        yield "Caracteristiques", [fichier, pid, fab, prod, c["categorie"], c["intitule_original"], c["valeur_texte"],
                                   c["valeur_num"] if c["valeur_num"] is not None else "", c["unite"], c["fiabilite"],
                                   c["page"], c["methode"], c["extrait"]]
    for v in res.get("coefficients", []):
        yield "Coefficients_CPEF", [fichier, pid, fab, prod, v["page"], v["table_id"], v["titre_tableau"], v["ligne"],
                                    v["colonne"], v["cles_ligne"], v["entete_colonne"], v["indicateur_code"],
                                    v["phase_originale"], v["etape"], v["module"], v["module_deduit"], v["valeur_texte"],
                                    v["valeur_num"] if v["valeur_num"] is not None else "", v["notes"], v["fiabilite"],
                                    " | ".join(v["alertes"]), v["source"], v["lecteur"], v["double_lecture"], v["contexte"][:500]] + vinfo(v)
    for t in res.get("tableaux", []):
        for i, row in enumerate(t["cellules"]):
            yield "Tableaux_bruts", [fichier, pid, t["page"], t["table_id"], t["type"], t["lecteur"], t["titre"], i + 1] + (
                row[:29] + [" ¦ ".join(row[29:])] if len(row) > 30 else row + [""] * (30 - len(row)))
    for w in res.get("avertissements", []):
        yield "Avertissements", [fichier, pid, w["niveau"], w["message"], w.get("page") or ""]


def export_all(results, out_dir: str | Path, label: str | None = None) -> dict:
    """results : itérable de résultats de fiches. Écrit un classeur Excel et un CSV par feuille."""
    stamp = label or time.strftime("%Y-%m-%d_%Hh%Mm%S")
    out = Path(out_dir) / f"export_{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    wb = Workbook(write_only=True)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F4E46")
    warn_fill = PatternFill("solid", fgColor="FFF2CC")
    miss_fill = PatternFill("solid", fgColor="F2F2F2")

    def readme_sheet():
        ws_read = wb.create_sheet("Lisez-moi")
        ws_read.column_dimensions["A"].width = 28
        ws_read.column_dimensions["B"].width = 140
        for i, (a, b) in enumerate(README):
            ca, cb = WriteOnlyCell(ws_read, a), WriteOnlyCell(ws_read, b)
            ca.font = Font(bold=True, size=14 if i == 0 else 11)
            cb.alignment = Alignment(wrap_text=True, vertical="top")
            ws_read.append([ca, cb])

    sheets, counts, csvs, writers = {}, {}, {}, {}
    widths = {"valeur": 50, "extrait_source": 60, "message": 110, "alertes": 60, "titre_tableau": 45, "indicateur_original": 48,
              "nom_produit": 40, "fichier": 34, "unite_fonctionnelle": 60, "cles_ligne": 50, "contexte": 50, "chemin_pdf": 50,
              "phase_originale": 28, "intitule_original": 40, "produit_de_reference": 40, "titre": 40, "methode": 40}

    def new_sheet(name: str, part: int):
        title = name if part == 1 else f"{name}_{part}"
        ws = wb.create_sheet(title)
        cols = SHEETS[name]
        for i, c in enumerate(cols):
            ws.column_dimensions[get_column_letter(i + 1)].width = widths.get(c, max(12, min(24, len(c) + 3)))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"
        hdr = []
        for c in cols:
            cell = WriteOnlyCell(ws, c)
            cell.font, cell.fill = head_font, head_fill
            hdr.append(cell)
        ws.append(hdr)
        return ws

    for name, cols in SHEETS.items():
        sheets[name] = [new_sheet(name, 1)]
        if name == "base":
            readme_sheet()  # « base » en premier, puis le mode d'emploi
        counts[name] = 0
        f = open(out / f"{name}.csv", "w", newline="", encoding="utf-8-sig")
        csvs[name] = f
        writers[name] = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writers[name].writerow(cols)

    n_docs = 0
    seen: dict = {}
    warnings: list[str] = []
    for res in results:
        n_docs += 1
        sha = res.get("sha256") or ""
        first = seen.get(sha, "") if sha else ""
        if sha and not first:
            seen[sha] = res.get("fichier", "")
        for name, row in rows_for(res, doublon_de=first):
            if name == "__avertissements__":
                warnings += [f"{res.get('fichier', '')} : {w}" for w in row]
                continue
            row = [_clean(x) for x in row]
            counts[name] += 1
            if counts[name] > MAX_ROWS * len(sheets[name]):
                sheets[name].append(new_sheet(name, len(sheets[name]) + 1))
            ws = sheets[name][-1]
            cols = SHEETS[name]
            if name == "base":
                cells = []
                for c, x in zip(cols, row):
                    cell = WriteOnlyCell(ws, x)
                    if c.startswith("DATA_") and isinstance(x, (int, float)):
                        cell.number_format = DATA_FORMAT  # nombre Excel, affichage scientifique, sans arrondi
                    cells.append(cell)
                ws.append(cells)
                writers[name].writerow(["" if x is None else repr(x) if isinstance(x, float) else str(x) for x in row])
                continue
            fia = None
            for key in ("fiabilite", "fiabilite_ligne"):
                if key in cols:
                    fia = row[cols.index(key)]
            if name == "Fiches":
                fia = "à vérifier" if row[1] != "ok" else None
            if fia in ("à vérifier", "manquante"):
                styled = []
                for x in row:
                    cell = WriteOnlyCell(ws, x)
                    cell.fill = warn_fill if fia == "à vérifier" else miss_fill
                    styled.append(cell)
                ws.append(styled)
            else:
                ws.append(row)
            writers[name].writerow([("" if x is None else str(x).replace("\n", " ")) if not isinstance(x, float) else repr(x) for x in row])
    for f in csvs.values():
        f.close()
    xlsx = out / f"PEP_extraction_{stamp}.xlsx"
    wb.save(xlsx)
    info = {"dossier": str(out), "excel": str(xlsx), "csv": [str(out / f"{n}.csv") for n in SHEETS],
            "fiches": n_docs, "lignes": counts, "date": stamp, "avertissements_base": warnings}
    (out / "export.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), "utf-8")
    return info
