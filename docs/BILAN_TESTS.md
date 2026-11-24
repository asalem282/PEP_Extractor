# Bilan des tests – 10/11/2026

## Jeu de test
30 fiches PEP publiques, 11 fabricants (Legrand 7, Eaton 5, Hager 5, ABB 3, Schneider Electric 3, Cordivari 2,
Aldes, Atlantic, Chappée, Electra, Delta Dore), français et anglais, référentiels PCR ed2.1 à ed4,
dont 4 fiches avec pages sans couche texte (OCR). Liste des sources : `research/corpus_urls.tsv`.

## Ce qui a été exécuté
- Traitement par lot dans l'application : 32 fiches enchaînées, 0 plantage, 0 fiche en erreur.
- Import de fichiers, import d'un dossier lié, rejet d'un fichier non PDF : testés.
- Export : classeur Excel (9 feuilles) et 8 CSV générés et relus (33 fiches, 11 264 valeurs d'indicateurs).
- Statuts : 10 fiches sans alerte, 23 « à vérifier » (souvent pour un champ d'identification, pas pour les valeurs).
- Une ligne GWP-total est extraite pour chacune des 30 fiches (51 lignes en comptant les tableaux multiples).

## Ce qui a été comparé au PDF
Contrôle visuel de la ligne GWP sur image de page : ABB 00480 (identique au PDF, y compris une incohérence
présente dans le PDF lui-même : total 1,93E+00 pour une phase d'utilisation à 1,37E+01, signalée par l'outil).
Contrôle visuel de tableaux entiers ou partiels : Atlantic p.2, Legrand 00748 et 062565, Schneider FR p.4,
Eaton 00231 p.4, Chappée p.5-6, Electra p.6, Hager 00129 et 01552, ABB 00734.
### Vérification systématique des lignes GWP-total (soir du 10/11/2026)
Pour chacune des 48 lignes GWP-total extraites des 30 fiches (359 valeurs), l'en-tête du tableau et la ligne ont été
découpés dans le PDF (`research/verif_gwp.py`, images dans `research/verif/`) et lus à l'œil, face à la liste des
valeurs extraites (`research/verif/liste.txt`).
- Résultat : **les 359 valeurs et leur rattachement à une phase sont identiques au PDF** ; aucune erreur trouvée sur ces lignes.
- Recherche de lignes GWP oubliées : les mentions de l'intitulé GWP non extraites ont été relues une à une ; ce sont des
  glossaires, des graphiques ou des tableaux de coefficients. Aucune ligne de valeurs GWP manquante n'a été trouvée.
- Largeur des tableaux : contrôle pleine largeur sur Legrand, Schneider et Aldes, pas de colonne oubliée à droite.
- Portée : cela ne couvre que les lignes GWP-total de ces 30 fiches. Les autres indicateurs n'ont pas été vérifiés un à un,
  et ce résultat ne se transpose pas tel quel à d'autres fabricants ou mises en page.
- Défauts d'affichage relevés (valeurs et modules justes) : sur Electra et Legrand 00854, l'intitulé de groupe
  « Utilisation » n'est accolé qu'à une seule des colonnes B ; sur Aldes, la mention « (par kW) » de l'en-tête d'unité
  n'est pas reprise dans l'unité.

### Défauts trouvés pendant cette vérification, hors ligne GWP, et corrigés
Sur les pages lues par OCR, **des lignes entières étaient perdues sans alerte** :
- les filets verticaux lus comme « | » collés aux nombres faisaient rejeter la ligne (Legrand OCR : 5 lignes sur 11 lues,
  11 sur 11 après correction, relues face à l'image) ;
- deux colonnes serrées fusionnaient (ABB 00481 : ODP, AP, EP, POCP, ADP-minéraux absents ; présents après correction,
  relus face à l'image) ;
- une lettre O lue à la place d'un zéro (« 2,02E+O1 ») vidait la cellule ; elle est maintenant corrigée avec l'alerte
  « chiffre corrigé après OCR » (ABB 00480 p.6 relue face à l'image : identique).
Effet : ABB 00480 166 → 212 valeurs, ABB 00481 110 → 231, Legrand OCR 30 → 66. Les lignes GWP des 30 fiches sont
inchangées après ces corrections (comparaison automatique avant/après).
Aussi corrigé : unité OCR « kgC02 » + « eq. » recollée ; cartouche administratif (règles PCR/PSR) pris pour un tableau
de coefficients sur des fiches Hager.

## Limites connues
- Pages OCR (ABB, une Legrand) : valeurs toujours « à vérifier ». Il reste des cellules non lues (signalées
  « manquante ») sur les pages 7-8 des fiches ABB, et des unités mal lues (« kg Peq. », « kg502 eq. »). Seules la page 6
  d'ABB 00480 et 00481 et la page 4 de la Legrand OCR ont été relues en entier.
- Delta Dore : 168 valeurs « à vérifier » non investiguées (colonnes de pourcentages intercalées).
- Aldes : le périmètre (unité fonctionnelle / équipement) est faux sur une partie des tableaux.
- Hager : unité séparée de l'intitulé par une règle approximative (signalée).
- Identification : nom de produit faux sur quelques fiches ; produit de référence et référence commerciale souvent vides.
- « CPEF » : le sigle n'a pas été recherché dans le corpus ; la détection repose sur des mots-clés
  (coefficient, extrapolation, facteur, CPEF). Les tableaux de coefficients n'ont pas été vérifiés contre les PDF.
- Caractéristiques techniques : repérage par expressions dans le texte, non vérifié systématiquement.
- Chappée p.6 : la fiche imprime des valeurs sur une ligne de titre de section ; l'outil le signale sans les réattribuer.
