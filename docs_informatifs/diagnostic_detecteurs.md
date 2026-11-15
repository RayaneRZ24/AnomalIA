# Diagnostic des erreurs MAD et PCA

Étude du 12 novembre 2026. SMD reste le seul dataset du projet.

## Périmètre et vérification

Les deux détecteurs figés ont été rejoués sur les **28 machines et 708 420
observations** de test. Les annotations sont chargées après les prédictions des
deux méthodes, sans entrer dans l’apprentissage, les scores ou la persistance.
Pour chacune des 56 paires machine/méthode, les empreintes de profil et les
nombres TP/FP/FN/TN, observations et alertes reproduisent exactement la comparaison
précédente. Aucun seuil, modèle, défaut d’interface ou comportement du backend
n’est changé par cet audit.

Les intervalles d’alerte sont comptés de la détection incluse à la récupération
exclue ; une alerte encore ouverte se termine à la fin de la série pour le calcul.
Les premières observations avant confirmation ne sont pas ajoutées aux prédictions.
Aucune correction à partir des segments annotés n’est appliquée.

## Résultats globaux

| Mesure | MAD | PCA |
|---|---:|---:|
| Précision point par point | 10,31 % | 17,48 % |
| Rappel point par point | 59,64 % | 42,84 % |
| Points normaux signalés à tort | 152 775 | 59 545 |
| Points anormaux manqués | 11 883 | 16 829 |
| Segments anormaux entièrement manqués | 122 / 327 | 198 / 327 |
| Alertes sans aucun recouvrement avec un segment anormal | 3 554 / 5 297 | 290 / 490 |
| Segments déjà couverts par une alerte avant leur début | 87 | 19 |

Une alerte qui recouvre un incident peut aussi rester active sur beaucoup de
points normaux. Les deux dernières mesures ne remplacent donc pas la précision
point par point. Un recouvrement n’établit pas une détection spécifique de
l’incident, surtout lorsqu’une alerte était déjà active. Les nombres d’objets
d’alerte ne sont pas directement comparables : MAD émet par variable, PCA
maintient une alerte globale.

## 1. Les longues alertes dominent une partie des erreurs

Sur **machine-3-4**, les deux méthodes ouvrent une alerte à l’observation 2744
et la maintiennent jusqu’à la fin, à la borne exclusive 23687 : **20 943
observations**, dont **19 976 normales et 967 anormales**. Le rappel global de
cette machine est proche de 99 %, mais sa précision reste proche de 4,6 %.
Il serait trompeur d’en déduire une bonne détection des incidents.

Autres exemples : MAD maintient une alerte `curr_estab` sur machine-1-6 pendant
20 372 observations, dont 16 687 normales. PCA maintient une alerte associée à
`mem_u_e` sur machine-3-10 pendant 9 031 observations, dont 8 491 normales.

Pour MAD, les cinq machines avec le plus de faux positifs représentent **48,7 %**
des points normaux signalés à tort : machine-3-4, machine-1-6, machine-2-8,
machine-3-8 et machine-1-1. Pour PCA, cinq machines en représentent **83,6 %** :
machine-3-4, machine-3-10, machine-3-11, machine-3-7 et machine-2-8.

La récupération de cinq observations consécutives contribue à la durée des
alertes, mais ses queues ne suffisent pas à expliquer le problème : les sommes
de points normaux après le dernier dépassement sont de 15 763 pour MAD et 1 368
pour PCA. Pour MAD, ces durées sont comptées par objet et peuvent se recouvrir ;
elles ne doivent pas être soustraites du total global de faux positifs.

## 2. Les erreurs concernent aussi mémoire, disque et réseau

Points normaux couverts par au moins une alerte de chaque composant :

| Composant associé à l’alerte | MAD | PCA |
|---|---:|---:|
| CPU | 20 221 | 3 374 |
| Mémoire | 93 921 | 43 889 |
| Disque | 31 424 | 2 261 |
| Réseau | 60 084 | 10 021 |

**Ces nombres ne mesurent pas une précision de localisation.** Les labels utilisés
décrivent l’état global de la machine, pas la vérité par composant. En PCA, la
catégorie est celle de l’indicateur dominant à l’ouverture ; elle n’explique pas
à elle seule la décision du modèle ou la cause physique d’une panne.

Pour MAD, plusieurs composants peuvent signaler le même point normal : 41 068
points normaux ont au moins deux composants actifs. Il ne faut donc pas sommer
les lignes du tableau pour retrouver les faux positifs globaux.

`mem_u_e` concentre 82 340 points normaux couverts par une alerte MAD ; suivent
`curr_estab` (26 670), `mem_shmem` (21 787), `disk_u` (21 504) et `mem_u`
(21 414). Ces durées par variable se recouvrent aussi.

## 3. Une référence fixe peut rester en décalage avec le test

Sur machine-3-4, pour `mem_u_e`, la médiane de référence MAD vaut **0,985277**,
avec une échelle robuste de **0,00363825**, alors que la médiane des points
annotés normaux du test vaut **0,101905**. Sur machine-1-6, `disk_q` passe d’une
médiane de référence de **0,003168** à une médiane normale de test de **0,083543**.

Ces observations suggèrent des différences de régime ou de représentation entre
la référence et le test, auxquelles une référence statique peut réagir longtemps.
Elles ne prouvent ni une panne, ni une cause physique, ni une erreur de
normalisation : les paramètres de normalisation originaux ne sont pas fournis.
La médiane normale du test sert uniquement à ce diagnostic a posteriori ; elle
ne doit pas être injectée dans le détecteur.

Le plancher d’échelle à 0,001 n’explique pas à lui seul MAD : les variables à ce
plancher représentent 26 132 des 375 795 points normaux comptés dans les durées
par variable, soit environ 7 %. Ces durées se recouvrent. Pour PCA, examiner
l’échelle du seul indicateur dominant ne suffit pas à expliquer un score combiné.

## 4. Certains incidents longs sont entièrement manqués

Sur **machine-2-2**, MAD ne détecte que 46 des 2 833 points anormaux, PCA 30 :
rappels respectifs de **1,62 % et 1,06 %**. Les deux manquent intégralement le
segment [18541, 19382), long de **841 observations**.

PCA manque aussi des segments de 872 et 852 observations sur cette même machine.
Sur machine-3-2, elle ne produit aucune alerte et manque les **10 segments
anormaux**, soit 1 109 points. Il ne s’agit donc pas uniquement d’incidents trop
courts pour la confirmation de trois observations.

## Priorités pour la prochaine expérience

1. **Étudier une calibration globale de la décision MAD sur la référence.** La
   décision actuelle est l’union de 38 tests par variable. Une calibration par
   variable ne contrôle pas directement la fréquence des alertes globales. Garder
   les alertes explicables par variable, mais évaluer un contrôle du score global.
2. **Traiter les écarts de régime persistants.** Comparer une référence fixe à
   une approche temporelle strictement causale. Toute mise à jour doit être
   protégée contre l’absorption d’une anomalie persistante ; elle peut améliorer
   les faux positifs tout en dégradant le rappel. Le bénéfice reste à démontrer.
3. **Examiner les incidents manqués avec des signaux temporels.** Les modèles
   actuels évaluent surtout un état instantané et une courte persistance. Tester
   des variations ou des fenêtres historiques, sans utiliser d’observation future.
4. **Comparer sous une contrainte de rappel déclarée à l’avance.** Maximiser la
   précision seule pourrait favoriser un modèle qui ne signale presque rien.
   Conserver précision, rappel, F1, taux de faux positifs et segments manqués.

Ces pistes sont des hypothèses guidées par le diagnostic, pas des améliorations
déjà validées. Ne pas supprimer `mem_u_e`, choisir un seuil par machine ou
remplacer automatiquement MAD par PCA en fonction des résultats de ce test.

## Reproduction et fichiers

```powershell
.venv/Scripts/python.exe -B scripts/diagnose_detectors.py
.venv/Scripts/python.exe -B -m pytest tests/test_error_audit.py -q
```

Les données préparées sont nécessaires. L’audit fonctionne hors ligne, sans
PostgreSQL et sans modifier les données ou les anciens rapports de comparaison.
Validation : 13 tests hors intégration réussis, dont trois nouveaux tests des
intervalles, segments manqués et recouvrements. Les 56 masques machine/méthode
et les couvertures des 654 segments ont aussi été vérifiés à partir des exports.
Il écrit ses propres fichiers :

- [Synthèse JSON](../reports/error_audit.json).
- [56 paires machine/méthode](../reports/error_audit_machines.csv).
- [224 associations de composants](../reports/error_audit_components.csv).
- [2 128 associations de variables](../reports/error_audit_features.csv).
- [5 787 objets d’alerte](../reports/error_audit_alerts.csv).
- [654 évaluations de segments](../reports/error_audit_incidents.csv).

La séparation des prochaines expériences est décrite dans
[le protocole de validation](validation_experimentale.md). Le test SMD a déjà
été examiné : ce diagnostic reste exploratoire.
