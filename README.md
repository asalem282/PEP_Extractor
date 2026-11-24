# PEP Extractor

Application locale qui extrait l'indicateur **GWP-total** (et l'ancien « Réchauffement climatique ») des fiches PEP
(Profil Environnemental Produit) au format PDF, avec provenance de chaque valeur et validation humaine, puis
l'exporte en Excel et CSV. Le serveur écoute uniquement sur `127.0.0.1` : aucune donnée ne quitte l'ordinateur.

Le guide d'utilisation (import, validation, exports, fiabilité) est dans [LISEZ-MOI.md](LISEZ-MOI.md).
L'état des tests est dans [docs/BILAN_TESTS.md](docs/BILAN_TESTS.md).

## Systèmes pris en charge

| Système | État | Remarques |
|---|---|---|
| **macOS, Apple Silicon** | Pris en charge, testé | Configuration de développement et de test (Python 3.12). |
| macOS, Intel | Non testé | Mêmes instructions ; dépend de la disponibilité des paquets de Docling/PyTorch pour Intel. |
| Linux | Expérimental, non testé | Pas d'OCR ; pas de sélecteur « Lier un dossier ». |
| Windows | Expérimental, non testé | Pas d'OCR ; pas de sélecteur « Lier un dossier ». |

**Limite hors macOS.** L'OCR utilise Apple Vision (`ocrmac`), qui n'existe que sur macOS. Sous Linux et Windows,
une fiche dont une page n'a pas de couche texte exploitable (tableau vectorisé ou image) est mise **en erreur**
avec le message « OCR indisponible hors macOS » : elle n'est pas lue partiellement. Dans le corpus de test,
c'est le cas de 4 fiches sur 30. Traitez ces fiches sur un Mac.
Le bouton « Lier un dossier de ce Mac » utilise le sélecteur de macOS ; ailleurs, glissez les PDF ou le dossier
dans la fenêtre.

## Prérequis

- **Python 3.11 ou 3.12** (3.13 non testé). macOS : `brew install python@3.12` ou https://www.python.org/downloads/.
  Windows : installeur python.org (le lanceur `py` est installé avec).
- **Connexion Internet au premier lancement** : installation des paquets (environ 1,7 Go avec PyTorch) et
  téléchargement des modèles Docling lors de la première extraction.
- Environ 3 Go d'espace disque.

## Installation et lancement depuis un clone

```bash
git clone <URL-du-dépôt> PEP_Extractor
```

```bash
cd PEP_Extractor
```

Le premier lancement crée l'environnement `.venv` et installe `requirements.txt` ; les suivants démarrent directement.
L'application s'ouvre dans le navigateur à l'adresse http://127.0.0.1:8756/. Laissez la fenêtre de terminal ouverte
pendant l'utilisation ; fermez-la (ou Ctrl+C) pour arrêter.

### macOS

Double-cliquez sur **`Lancer PEP Extractor.command`**. Si macOS bloque le fichier (téléchargé ou cloné), faites
clic droit > Ouvrir, ou rendez-le exécutable :

```bash
chmod +x "Lancer PEP Extractor.command"
```

Équivalent en ligne de commande :

```bash
python3.12 lancer.py
```

### Linux (expérimental)

```bash
python3.12 lancer.py
```

Le paquet `python3.12-venv` (ou équivalent) doit être installé. L'ouverture d'un dossier d'export utilise `xdg-open`.

### Windows (expérimental)

Double-cliquez sur **`Lancer PEP Extractor.bat`**, ou dans un terminal :

```bash
py -3.12 lancer.py
```

### Installation manuelle (tous systèmes)

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

```bash
.venv/bin/python -m pep_extractor.server
```

Sous Windows, remplacez `.venv/bin/python` par `.venv\Scripts\python.exe`. Puis ouvrez http://127.0.0.1:8756/.

## Configuration

Aucune clé ni aucun compte n'est nécessaire. Trois variables facultatives sont décrites dans
[.env.example](.env.example) : `PEP_PORT` (port, défaut 8756), `PEP_DATA_DIR` (défaut `donnees/`) et
`PEP_EXPORT_DIR` (défaut `exports/`). Pour les modifier, copiez `.env.example` en `.env` : les deux lanceurs
le lisent. Une variable déjà définie dans le terminal a priorité sur `.env` avec `lancer.py`.

## Tests

Tests du contrôle des valeurs GWP-total (liste « À vérifier », validation, correction, provenance, compatibilité des
données existantes). Ils n'utilisent ni PDF ni données locales :

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Mesure de la qualité GWP et comparaison des modes (nécessite des PDF et une référence vérifiée à la main, qui restent
locaux ; les sorties vont dans `research/results/`, ignoré par Git) :

```bash
.venv/bin/python research/mesure_modes.py --corpus corpus/pdfs --out research/results/mesure_AAAA-MM-JJ
```

```bash
.venv/bin/python research/mesure_gwp.py --reference research/verif/liste.txt --resultats research/results/mesure_AAAA-MM-JJ
```

Résultats de la dernière mesure : [docs/BILAN_TESTS.md](docs/BILAN_TESTS.md).

## Ce qui n'est pas dans le dépôt

Exclus par `.gitignore` et propres à chaque poste :

- `.venv/` et `research/.venv_docling/` : environnements Python, recréés par le lanceur ;
- `donnees/` : base SQLite, cache, résultats, validations humaines et PDF importés de chaque utilisateur ;
- `exports/` : classeurs Excel et CSV générés ;
- `corpus/pdfs/` et tout fichier `*.pdf` ;
- `research/results/`, `research/verif/`, `research/png/`, `research/docling_out/`, `*.log` : résultats et
  journaux d'essais ;
- `.env` et `.claude/settings.local.json`.

**Corpus PDF et validations de test.** Le corpus de 30 fiches (`corpus/pdfs/`) et les validations qui
l'accompagnent sont uniquement des données de test locales du mainteneur. Ils ne sont pas nécessaires à
l'équipe pour installer, lancer ou utiliser l'application, et ne doivent pas être ajoutés au dépôt. Chaque membre
travaille avec ses propres fiches ; ses validations sont créées dans son propre dossier `donnees/`. Les tests
automatisés (`tests/`) n'utilisent ni PDF ni données locales. La liste des sources du corpus
([research/corpus_urls.tsv](research/corpus_urls.tsv)) ne sert qu'à refaire les essais de `research/`, si besoin.

Les dossiers `donnees/` et `exports/` sont recréés automatiquement au démarrage.

## Organisation du code

- `pep_extractor/` : application (serveur FastAPI `server.py`, lecture des PDF `parsing.py`, tableaux
  `geometry.py` / `tables.py`, exports `exports.py`, interface `static/index.html`)
- `lancer.py`, `Lancer PEP Extractor.command`, `Lancer PEP Extractor.bat` : lanceurs
- `research/` : scripts d'essais (non nécessaires à l'usage)
- `.claude/` : configuration Claude Code du projet (dont la règle qualité `skills/pep-gwp-qa`)
