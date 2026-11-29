# PEP Extractor

Application locale qui extrait les données des fiches PEP (Profil Environnemental Produit) au format PDF
et les exporte en Excel et CSV. Rien ne quitte cet ordinateur.

## Lancer

- **Mac** : double-cliquez sur **`Lancer PEP Extractor.command`**.
- **Windows** : double-cliquez sur **`Lancer PEP Extractor.bat`**. **Windows n'a pas encore été essayé sur un vrai
  PC** : le code est adapté (OCR RapidOCR, sélecteur de dossier Windows) mais l'installation, l'OCR, le contrôle
  manuel, l'export et les temps de traitement restent à vérifier (liste des contrôles dans le README,
  « Essai Windows à faire »). Sur Mac, le moteur OCR de Windows (RapidOCR) a été mesuré sur les 30 fiches de test :
  mêmes valeurs et phases GWP qu'Apple Vision ; les fiches avec pages OCR sont environ 2 fois plus lentes en mode
  complet, les autres ne le sont pas (docs/BILAN_TESTS.md).

Une fenêtre de terminal s'ouvre (à laisser ouverte), puis le navigateur affiche l'application à l'adresse
http://127.0.0.1:8756/. Au premier lancement, les composants s'installent tout seuls (Python 3.11 ou 3.12 requis,
connexion Internet nécessaire pour l'installation et le téléchargement des modèles de lecture Docling).
Installation depuis un clone Git et prérequis détaillés : voir [README.md](README.md).

## Utiliser

1. **Fiches** : glissez des PDF ou un dossier, ou « Lier un dossier de ce Mac » (aucune copie, conseillé pour un gros volume).
2. **Lancer l'extraction** : la barre indique l'avancement et le temps restant. « Arrêter » stoppe après la fiche en cours.
3. Cliquez sur une fiche : onglets Synthèse, **GWP par phase**, Indicateurs, Caractéristiques, CPEF / coefficients,
   Tableaux bruts, Alertes. Un clic sur une valeur la surligne dans la page du PDF.
4. **Valider** : après avoir comparé une valeur au PDF, marquez-la ✓ (conforme) ou ✗ (erronée, avec la valeur correcte
   si vous voulez la noter). Au clavier : `V` = conforme, `X` = erronée, flèches = valeur suivante. « Valider la ligne »
   (onglet GWP) et « Valider les valeurs affichées » (onglet Indicateurs) traitent un lot. Recliquer retire la marque.
   Les validations sont enregistrées dans `donnees/validations/`, conservées quand la fiche est retraitée (tant que la
   valeur lue au même endroit n'a pas changé) et reportées dans les exports (colonnes `validation`, `valeur_corrigee`,
   `validation_ligne`). La valeur extraite d'origine n'est jamais écrasée.
5. **À vérifier** : cet onglet rassemble, toutes fiches confondues, les valeurs GWP-total qui attendent une décision
   (lecture incertaine, périmètre ou unité non extraits, cellule vide, valeur signalée erronée sans correction).
   Un clic sur une ligne affiche la page source avec la valeur surlignée et un lien « Ouvrir le PDF à la page N ».
   « ✓ Valider » confirme la valeur extraite ; « ✗ Corriger… » enregistre la valeur correcte. La colonne
   « Valeur retenue » indique si l'on utilise la valeur **extraite** ou la valeur **corrigée manuellement** ; la valeur
   extraite reste toujours affichée. Chaque décision enregistre aussi une copie de la valeur extraite et de sa source
   (page, tableau, ligne, colonne, cadre, empreinte du PDF). Un périmètre non extrait est affiché « Inconnu », jamais déduit.
   Les intitulés anciens sans « total » (« Réchauffement climatique », « Global warming »…) gardent le code `GWP`,
   distinct de `GWP-total`. Les fiches traitées avant ce changement gardent l'ancien code jusqu'à leur retraitement ;
   les validations sont conservées (leur clé ne dépend pas du code).
6. **Exports Excel / CSV** : un classeur et un CSV par feuille, dans `exports/`. La première feuille, **`base`**, suit le
   modèle client (24 colonnes, voir ci-dessous) ; la feuille **`Controle_GWP`** garde la provenance et le détail des décisions.
   Si des cellules de `base` restent vides parce qu'une valeur attend une vérification, l'écran d'export les liste.

## Parcours de contrôle jusqu'à la feuille `base`

1. **Import du PDF** (onglet « Fiches »), puis **extraction**.
2. **« À vérifier »** : les valeurs GWP-total incertaines (OCR, double lecture divergente, périmètre ou unité non lus…)
   y apparaissent avec leur page source surlignée.
3. **Validation ou correction** : « ✓ Valider » ou « ✗ Corriger… ». La valeur extraite n'est jamais écrasée.
4. **Export** : la feuille `base` reprend la valeur retenue (extraite, ou corrigée) ; une valeur encore à vérifier laisse
   sa cellule vide. Recommencer 2-3 puis exporter de nouveau jusqu'à ce que l'écran d'export n'affiche plus d'alerte.

### Règles de la feuille `base`

- **Une ligne par fiche** (PEP / produit de référence). Aucun coefficient d'extrapolation n'est appliqué et aucune ligne
  n'est créée pour les autres références couvertes par la fiche. Un même PDF importé deux fois ne donne qu'une ligne.
- **Colonnes `DATA_*` : GWP-total uniquement**, par unité déclarée / produit. L'ancien indicateur « Réchauffement
  climatique » (code `GWP`) n'y est jamais reporté. Une fiche qui ne donne que des valeurs par unité fonctionnelle laisse
  ces colonnes vides (pas de conversion par `PEP_UFUD`). Si le périmètre n'est pas écrit près du tableau, les valeurs
  passent par « À vérifier » avant de pouvoir être exportées.
- **Phases** : `DATA_PRODUCTION` = A1-A3, `DATA_TRANSPORT` = A4, `DATA_INSTALLATION` = A5, `DATA_USE` = B1-B7 (ou B6
  si seul B6 est fourni), `DATA_END_OF_LIFE` = C1-C4, `DATA_BENEFITS` = D. Une valeur regroupée écrite dans le PDF est
  reprise telle quelle ; sinon les sous-phases sont additionnées seulement si elles couvrent toute la catégorie, sans
  recouvrement. Sinon la cellule reste vide et la raison est écrite dans `Controle_GWP`.
- **`DATA_TOTAL`** = somme des cinq phases A1-A3, A4, A5, B1-B7, C1-C4 (sans D) ; vide si l'une manque. Le total écrit
  dans le PDF est seulement rappelé dans `Controle_GWP`, pour comparaison.
- **Métadonnées** : recopiées seulement si elles sont lues sous un libellé explicite du PDF (version du document, date
  d'édition au format MM/AAAA, unité fonctionnelle telle qu'écrite, durée de vie de référence, référence et désignation
  du produit de référence). `PROD_BRAND` : la marque si le PEP en indique une distincte du fabricant, sinon le
  fabricant. `PEP_IND` vaut toujours `IND19`. Restent vides : EAN, UPC, opérateur, pays, `PEP_UFUD`, date de fin de
  validité (jamais calculée), `PEP_VERIFIED` (ce n'est pas la validation faite dans l'application),
  `MODIFIED_BY_REXEL`, `PROVIDED_BY_REXEL`.
- **Format** : les colonnes `DATA_*` sont des nombres Excel (pas du texte), affichés en notation scientifique
  (`1,23E+04`), avec la valeur complète conservée sans arrondi.
- Les fiches traitées avant la séparation GWP / GWP-total gardent l'ancien codage : utilisez « Tout retraiter » avant
  un export `base` (les validations sont conservées).

## Comment les tableaux sont lus

- **Lecture géométrique** (moteur principal des tableaux d'indicateurs) : position exacte de chaque mot dans le PDF,
  filets du tableau, colonnes de valeurs alignées. Les valeurs sont recopiées telles quelles.
- **Lecture IA** (Docling / TableFormer) : seconde lecture indépendante, confrontée à la première, et lecteur des
  tableaux de coefficients à cellules fusionnées.
- **OCR** pour les pages dont les chiffres ne sont pas dans la couche texte (tableaux vectorisés ou images) :
  Apple Vision sur Mac, RapidOCR sous Windows (le moteur utilisé est indiqué dans chaque résultat).
  Toute valeur issue de l'OCR est marquée « à vérifier ».
- Aucun calcul : pas d'extrapolation, pas d'application de coefficients, les regroupements de phases sont conservés.
  La somme des phases n'est comparée au total que pour lever une alerte.

## Statut d'une fiche : GWP-total uniquement

Le statut (« ok » / « à vérifier ») ne porte que sur le GWP-total. « ok » : un GWP-total a été trouvé et chacune de ses
valeurs est de fiabilité élevée ou validée par vous. « à vérifier » : une valeur GWP-total reste à contrôler, a été
signalée erronée, ou aucun GWP-total n'a été trouvé. Les autres indicateurs sont toujours extraits et exportés
(onglet « Tous les indicateurs », feuille `Indicateurs`) mais n'influencent pas le statut. La feuille `GWP_total`
de l'export est celle à utiliser.

## Fiabilité

- **élevée** : valeur retrouvée dans la couche texte au même endroit, rattachement ligne/colonne sans ambiguïté, contrôles passés.
- **à vérifier** : au moins un contrôle a échoué ; la raison est écrite (OCR, en-tête ambigu, total ≠ somme des phases…).
- **manquante** : cellule vide dans la fiche.
- « module » = code écrit dans la fiche ; « module déduit » = code usuel du nom d'étape quand la fiche ne l'écrit pas.

## Modes

- **Complet** (par défaut) : double lecture. Mesuré le 24/11/2026 sur le corpus de test (30 fiches, Mac Apple Silicon) :
  médiane 12 s par fiche, 55 s au plus (fiche avec OCR), 572 s au total.
- **Rapide** : lecture géométrique seule, environ 4 fois plus rapide (médiane 4 s, 134 s au total) avec les mêmes
  valeurs GWP et les mêmes phases sur ce corpus, mais : le périmètre écrit au-dessus d'un tableau n'est pas lu
  (« Inconnu » pour 94 valeurs GWP de plus sur 359), et sans recoupement les désaccords entre deux lectures ne sont
  plus signalés (4 valeurs non signalées). La liste « À vérifier » passe de 176 à 261 valeurs. À réserver aux gros
  volumes, en sachant que le contrôle humain sera plus long.
- Changer de mode exécute réellement l'autre mode : un résultat déjà obtenu en mode complet n'est pas repris par
  le mode rapide, et le mode utilisé est indiqué dans chaque résultat.

## Dossiers

- `pep_extractor/` code de l'application · `donnees/` base locale, résultats, cache · `exports/` exports générés
- `corpus/pdfs/` fiches publiques de test · `research/` scripts et journaux d'essais (non nécessaires à l'usage)

## État des tests (10/11/2026)

Voir `docs/BILAN_TESTS.md`.
