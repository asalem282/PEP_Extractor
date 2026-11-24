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

## Mesure du 24/11/2026 : qualité GWP et modes rapide / complet

Référence : les 359 valeurs GWP (48 lignes, 30 fiches) vérifiées à l'œil le 10/11/2026 (valeur et phase seulement ;
l'unité et le périmètre de la référence n'ont pas été vérifiés et ne servent pas de référence). Référence et PDF
restent locaux. Chaque mode est exécuté sur les 30 PDF, l'un après l'autre, chacun avec un cache vide qui lui est
propre (`research/mesure_modes.py`), puis comparé à la référence (`research/mesure_gwp.py`, `pep_extractor/evaluation.py`).

| Mesure (dénominateur) | complet, publié | rapide, publié | complet, corrigé | rapide, corrigé |
|---|---|---|---|---|
| Durée totale / médiane par fiche | 605 s / 14,5 s | 137 s / 4,0 s | 572 s / 12,1 s | 134 s / 3,8 s |
| Valeur et phase correctes (/359) | 359 | 359 | 359 | 359 |
| Valeurs mal lues · mauvaise phase · manquantes (/359) | 0 · 0 · 0 | 0 · 0 · 0 | 0 · 0 · 0 | 0 · 0 · 0 |
| Erreurs non signalées « à vérifier » | 0 | 0 | 0 | 0 |
| Valeurs de référence signalées « à vérifier » (/359) | 31 | 27 | 31 | 27 |
| Liste « À vérifier » avant décision (/359 valeurs GWP extraites) | 176 | 261 | 176 | 261 |
| Périmètre non extrait (/359) | 153 | 247 | 153 | 247 |
| Unité non extraite (/359) | 0 | 0 | 0 | 0 |
| Valeurs extraites sans référence (non comparables) | 0 | 0 | 0 | 0 |

« publié » = moteur du commit fdc650b ; « corrigé » = avec les deux correctifs ci-dessous. Les durées varient d'un
passage à l'autre (charge de la machine) : l'écart de 5 % entre les deux mesures du mode complet n'est pas significatif.

Correctifs mis en évidence par la mesure :
- Périmètre : une phrase citant à la fois l'unité fonctionnelle et l'équipement l'emportait sur un titre sans
  ambiguïté (« à l'échelle de l'équipement »). Une fiche concernée (pages 9 à 11, dont 14 valeurs GWP), contrôlée sur le
  PDF. Aucune autre valeur, phase, unité, fiabilité ni statut ne change sur les 10 962 valeurs d'indicateurs comparées.
- Mode rapide : il reprenait le cache de la lecture IA du mode complet, et n'était donc jamais exécuté après un passage
  complet. Il est désormais réellement exécuté et le mode utilisé est indiqué correctement (tests de non-régression).

Mode par défaut : **complet**, conservé. Le mode rapide est environ 4 fois plus rapide sans erreur de valeur ni de
phase sur ce corpus, mais il ne lit pas le périmètre écrit au-dessus des tableaux (+94 valeurs « Inconnu ») et ne
signale pas 4 désaccords que la double lecture repère : la liste « À vérifier » grossit de 85 valeurs (+48 %).

Cas difficiles examinés : pages OCR (27 valeurs GWP, toutes justes et toutes signalées « à vérifier ») ; phases
regroupées (total A-C, B3-B5,B7, A1-C4 conservés) ; tableaux sur plusieurs pages (périmètre hérité de la page de titre) ;
périmètres définis loin du tableau (affichés « Inconnu », jamais déduits).

Limites : un seul corpus de 30 fiches et 11 fabricants ; la référence ne couvre que les lignes GWP et ne valide ni
l'unité ni le périmètre ; 153 valeurs GWP restent à périmètre « Inconnu » même en mode complet ; mesures sur une seule
machine (Mac Apple Silicon, modèles Docling déjà téléchargés). Ces résultats ne garantissent pas l'absence d'erreur
sur d'autres fiches : le contrôle humain reste prévu.

## Mesure du 24/11/2026 (étape 4) : OCR multiplateforme RapidOCR

But : un moteur OCR utilisable sous Windows. RapidOCR (ONNX, modèles de 32 Mo fournis avec le paquet Python, aucun
téléchargement à l'exécution) est comparé à Apple Vision. **Mesures faites sur Mac (Apple Silicon)** avec
`PEP_OCR=rapidocr` (même chemin de code que sous Windows : détection des pages OCR, lecture des valeurs et lecture
Docling par RapidOCR), sur les mêmes 30 PDF, chaque mode avec un cache vide isolé. Apple Vision : mesure de l'étape 3
(même corpus, même machine). **Aucune mesure n'a encore été faite sur un PC Windows.**

| Mesure (dénominateur) | Vision complet | RapidOCR complet | Vision rapide | RapidOCR rapide |
|---|---|---|---|---|
| Durée totale (30 fiches) | 572 s | 698 s (×1,22) | 134 s | 210 s (×1,57) |
| dont 4 fiches avec pages OCR | 151 s | 300 s (×2,0) | 30 s | 129 s (×4,3) |
| dont 26 fiches sans OCR | 421 s | 398 s | 103 s | 81 s |
| Médiane par fiche | 12,1 s | 12,6 s | 3,8 s | 2,8 s |
| Détection des pages OCR seule (30 fiches) | 138 s | 83 s | 138 s | 83 s |
| Valeur + phase, texte identique à la référence (/359) | 359 | 358 | 359 | 358 |
| Valeur + phase, même nombre (/359) | 359 | 359 | 359 | 359 |
| Écarts de formatage | 0 | 1 | 0 | 1 |
| Mauvaise phase · manquantes · erreurs non signalées | 0 · 0 · 0 | 0 · 0 · 0 | 0 · 0 · 0 | 0 · 0 · 0 |
| Fiches en erreur | 0 | 0 | 0 | 0 |
| Pages OCR détectées | 25 (4 fiches) | identiques | 25 (4 fiches) | identiques |
| Liste « À vérifier » avant décision (/359) | 176 | 176 | 261 | 261 |

Écart de formatage : une valeur de la colonne D (« Bene-fits ») d'une fiche ABB lue par OCR. Le PDF imprime le nombre
sans espace après le signe moins ; RapidOCR le recopie ainsi, alors que le texte de référence, issu de la lecture Apple
Vision, porte une espace. Même nombre, même phase : la référence n'a pas été modifiée et l'écart reste compté à part.

Sur les 26 fiches sans OCR, les résultats des deux moteurs sont identiques (valeurs, phases, unités, périmètres,
fiabilité, coefficients, statuts). Les 27 valeurs GWP des pages OCR sont justes et toutes signalées « à vérifier »
avec les deux moteurs. Hors GWP, sur les pages OCR, RapidOCR ne laisse aucune cellule vide (Apple Vision : 23) mais
lit 14 valeurs de moins sur deux fiches ABB ; ces indicateurs secondaires n'ont pas été vérifiés à la main.

Défauts corrigés pendant cette étape :
- la détection des pages OCR appelait toujours Apple Vision : sous Windows, aucune page n'aurait été lue par OCR ;
- cette détection relisait tout le texte des pages suspectes (703 s sur 30 fiches) : elle ne lit plus que les zones
  absentes de la couche texte (83 s), avec exactement les mêmes pages détectées sur les 30 fiches ;
- RapidOCR conserve les options de l'appel précédent : chaque appel les fixe désormais explicitement.

Surcoût restant : la lecture des pages OCR (25 pages sur 4 fiches) est environ 2 fois plus lente qu'avec Apple
Vision en mode complet et 4 fois en mode rapide. Les fiches sans OCR ne sont pas ralenties. La réutilisation de la
lecture de détection pour la lecture des valeurs a été examinée et écartée : aucune page OCR du corpus n'a une couche
texte vide, et les deux lectures ne portent ni sur les mêmes zones ni sur la même résolution.

Choix : Apple Vision reste le moteur par défaut sur Mac ; RapidOCR est utilisé sous Windows et Linux. La référence ne
valide ni les unités ni les périmètres (identiques entre les deux moteurs).

**Windows : à valider sur un vrai PC.** Installation, lancement par le `.bat`, OCR, sélecteur de dossier, contrôle
manuel, export et durées n'ont pas encore été testés sous Windows (liste des contrôles dans le README).
