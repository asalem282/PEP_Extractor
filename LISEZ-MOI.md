# PEP Extractor

Application locale qui extrait les données des fiches PEP (Profil Environnemental Produit) au format PDF
et les exporte en Excel et CSV. Rien ne quitte cet ordinateur.

## Lancer

Double-cliquez sur **`Lancer PEP Extractor.command`**. Une fenêtre Terminal s'ouvre (à laisser ouverte),
puis le navigateur affiche l'application à l'adresse http://127.0.0.1:8756/.
Au premier lancement sur un autre Mac, les composants s'installent tout seuls (Python 3.11 ou 3.12 requis,
connexion Internet nécessaire pour l'installation et le téléchargement des modèles de lecture).
Installation depuis un clone Git, Linux et Windows (expérimental, sans OCR) : voir [README.md](README.md).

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
5. **Exports Excel / CSV** : un classeur (une feuille par type de donnée) et un CSV par feuille, dans `exports/`.

## Comment les tableaux sont lus

- **Lecture géométrique** (moteur principal des tableaux d'indicateurs) : position exacte de chaque mot dans le PDF,
  filets du tableau, colonnes de valeurs alignées. Les valeurs sont recopiées telles quelles.
- **Lecture IA** (Docling / TableFormer) : seconde lecture indépendante, confrontée à la première, et lecteur des
  tableaux de coefficients à cellules fusionnées.
- **OCR Apple Vision** pour les pages dont les chiffres ne sont pas dans la couche texte (tableaux vectorisés ou images).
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

- **Complet** : double lecture, environ 5 à 130 s par fiche selon le nombre de pages et l'OCR.
- **Rapide** : lecture géométrique seule, sans recoupement ni lecture IA des coefficients. Ce mode n'a pas été testé.

## Dossiers

- `pep_extractor/` code de l'application · `donnees/` base locale, résultats, cache · `exports/` exports générés
- `corpus/pdfs/` fiches publiques de test · `research/` scripts et journaux d'essais (non nécessaires à l'usage)

## État des tests (10/11/2026)

Voir `docs/BILAN_TESTS.md`.
