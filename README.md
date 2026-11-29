# PEP Extractor

Application locale qui extrait l'indicateur **GWP-total** (et l'ancien « Réchauffement climatique ») des fiches PEP
(Profil Environnemental Produit) au format PDF, avec provenance de chaque valeur et validation humaine, puis
l'exporte en Excel et CSV. Le serveur écoute uniquement sur `127.0.0.1` : aucune donnée ne quitte l'ordinateur.

Le guide d'utilisation (import, validation, exports, fiabilité) est dans [LISEZ-MOI.md](LISEZ-MOI.md).
L'état des tests est dans [docs/BILAN_TESTS.md](docs/BILAN_TESTS.md).

## Systèmes pris en charge

| Système | État | OCR des pages sans couche texte | Remarques |
|---|---|---|---|
| **macOS, Apple Silicon** | Pris en charge, testé | Apple Vision (par défaut) ou RapidOCR | Configuration de développement et de test (Python 3.12). |
| **Windows 10 / 11** | **Prévu, à valider sur un vrai PC** | RapidOCR | Code adapté et mesuré sur Mac avec le même moteur OCR ; aucun essai sur un PC Windows à ce jour (voir « Essai Windows à faire »). |
| macOS, Intel | Non testé | Apple Vision | Dépend de la disponibilité des paquets Docling / PyTorch pour Intel. |
| Linux | Non testé, non prioritaire | RapidOCR | Seulement si l'équipe l'utilise. Sélecteur de dossier : paquet `python3-tk`. |

**OCR.** Les pages dont les chiffres ne sont pas dans la couche texte (tableaux vectorisés ou images) sont lues par
OCR. Sur Mac, le moteur par défaut est Apple Vision (celui mesuré à l'étape 3). Sous Windows et Linux, c'est
**RapidOCR** (ONNX), dont les modèles (32 Mo) sont fournis avec le paquet Python : aucun téléchargement à l'exécution.
`PEP_OCR=rapidocr` force RapidOCR sur Mac (comparaison). Toute valeur lue par OCR reste « à vérifier ».
Mesuré **sur Mac** sur les 30 fiches de test avec RapidOCR : les 359 valeurs GWP de référence ont la bonne valeur et la
bonne phase (une seule différence de formatage, même nombre), mêmes pages OCR détectées, aucune fiche en erreur,
résultats identiques sur les 26 fiches sans OCR. Durée totale : 698 s en mode complet (Apple Vision : 572 s) et
210 s en mode rapide (134 s) ; le surcoût vient des 4 fiches OCR, environ 2 fois plus lentes en mode complet.
Détails : [docs/BILAN_TESTS.md](docs/BILAN_TESTS.md). Les durées sous Windows n'ont pas encore été mesurées.

**Sélecteur de dossier.** « Lier un dossier de cet ordinateur » ouvre le sélecteur du Finder sur Mac et la boîte de
dialogue de Windows (module `tkinter`, inclus dans l'installeur python.org) ; sinon, glissez les PDF ou le dossier
dans la fenêtre.

## Prérequis

- **Python 3.11 ou 3.12** (3.13 non testé). macOS : `brew install python@3.12` ou https://www.python.org/downloads/.
  Windows : installeur 64 bits de python.org, en laissant cochées les options par défaut « py launcher » et
  « tcl/tk and IDLE » (sélecteur de dossier) ; cocher « Add python.exe to PATH » est facultatif.
- **Git** pour cloner le dépôt (Windows : https://git-scm.com/download/win), ou téléchargement du dépôt en ZIP.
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

### Windows (à valider sur un vrai PC)

Double-cliquez sur **`Lancer PEP Extractor.bat`**. Il cherche Python 3.12 puis 3.11 (`py -3.12`, `py -3.11`, puis
`python`), crée `.venv` et installe les dépendances au premier lancement (plusieurs minutes, connexion Internet),
puis ouvre le navigateur. En cas d'erreur, la fenêtre reste ouverte avec le message. Équivalent dans un terminal :

```bash
py -3.12 lancer.py
```

Si Windows SmartScreen bloque le `.bat` (fichier téléchargé), choisissez « Informations complémentaires » puis
« Exécuter quand même ». Le pare-feu peut demander une autorisation : le serveur n'écoute que sur 127.0.0.1.

#### Essai Windows à faire (non réalisé à ce jour)

À faire sur un PC Windows de l'équipe, avant de considérer Windows comme pris en charge :

1. **Clone propre** : `git clone`, puis double-clic sur `Lancer PEP Extractor.bat` ; noter la durée d'installation
   et l'absence d'erreur.
2. **Import** : « Lier un dossier de cet ordinateur » (la boîte de dialogue Windows s'ouvre) et glisser-déposer de PDF.
3. **OCR** : traiter au moins une fiche dont les tableaux sont des images ; le résultat doit indiquer le moteur
   `rapidocr` et ses valeurs doivent apparaître « à vérifier ».
4. **Cas difficiles** : une fiche à phases regroupées (ex. C1-C4, B3-B5,B7) et une fiche dont le tableau GWP est
   réparti sur plusieurs pages.
5. **Contrôle manuel** : onglet « À vérifier », page source surlignée, « ✓ Valider » et « ✗ Corriger… », lien
   « Ouvrir le PDF à la page N ».
6. **Export** : générer l'export, ouvrir le classeur Excel et la feuille `Controle_GWP`, « Ouvrir le dossier ».
7. **Temps** : durée de traitement par fiche, à comparer à celles du Mac (docs/BILAN_TESTS.md).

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

## Export au format client (feuille `base`)

L'export Excel commence par la feuille `base` (24 colonnes du modèle client, une ligne par fiche, GWP-total par unité
déclarée, sans extrapolation), suivie de `Controle_GWP` (provenance et raison de chaque cellule). Parcours et règles :
[LISEZ-MOI.md](LISEZ-MOI.md), « Parcours de contrôle jusqu'à la feuille base ».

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
