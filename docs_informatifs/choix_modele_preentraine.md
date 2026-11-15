# Choix d’un modèle existant pour SmartOps

Recherche du 14 novembre 2026. **Recommandation : évaluer IBM Granite TSPulse
R1 en priorité.** Ce choix privilégie des poids déjà disponibles, une adaptation
réalisable et un déploiement local. Sa supériorité sur nos détecteurs n’a pas
encore été mesurée. SMD reste le seul dataset utilisé dans le projet.

Après cette sélection documentaire, l’[intégration et le pilote réel](integration_tspulse.md)
ont été réalisés. TSPulse ne surpasse pas PCA sur les trois machines pilotes
avec notre adaptation causale et notre protocole ; la recommandation initiale
était un choix de candidat, pas une garantie de performance.

## Comparaison

| Modèle | Ressource existante | Décision pour le projet |
|---|---|---|
| IBM Granite TSPulse R1 | Poids préentraînés, variante anomalie, environ 1,08 million de paramètres, inférence CPU, Apache-2.0 | Premier candidat à évaluer |
| TranAD | Architecture multivariée et code PyTorch, entraînement documenté, BSD-3-Clause | Alternative si un entraînement spécifique est préférable |
| Anomaly Transformer | Architecture temporelle et scripts SMD, MIT | Autre candidat ; son évaluation d’origine utilise une correction par segments |

Sources : [fiche officielle TSPulse](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1),
[TranAD officiel](https://github.com/imperial-qore/TranAD),
[Anomaly Transformer officiel](https://github.com/thuml/Anomaly-Transformer).
Les classements publiés ne sont pas directement comparables à nos métriques.

## Ressource retenue pour le prochain essai

Identifiant : `ibm-granite/granite-timeseries-tspulse-r1`, variante anomalie
`tspulse-hybrid-allhead-512-p8-r1`, publiée sur la branche `main`. Une révision
immuable des poids et du code devra être enregistrée avant l’expérience.

Le modèle combine des représentations temporelles et fréquentielles et peut
être utilisé avant tout réentraînement. L’adaptation commence donc par les
entrées SMD et la calibration des scores ; un fine-tuning éventuel sera une
expérience distincte. Voir le [papier des auteurs](https://arxiv.org/html/2505.13033v3).

## Adaptations indispensables

1. **Respecter la causalité.** Le code officiel ajuste une normalisation sur la
   série reçue, renormalise globalement les scores et propose un lissage centré.
   Pour SmartOps, apprendre les transformations sur la référence, utiliser les
   seules observations disponibles, dater le score à sa disponibilité et éviter
   de modifier les décisions passées à partir du futur. Sources :
   [prétraitement et scores](https://raw.githubusercontent.com/ibm-granite/granite-tsfm/main/tsfm_public/models/tspulse/utils/ad_helpers.py),
   [pipeline et lissage](https://raw.githubusercontent.com/ibm-granite/granite-tsfm/main/tsfm_public/toolkit/time_series_anomaly_detection_pipeline.py).
2. **Distinguer plusieurs canaux et relations apprises.** Le checkpoint utilise
   le mode `common_channel`. Le préentraînement n’apprend pas directement les
   corrélations propres aux 38 variables SMD. Le papier décrit un mélange de
   canaux lors d’une adaptation ; cette capacité devra être évaluée séparément.
   Sources : [configuration publiée](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1/raw/main/config.json),
   [papier, sections 3 et détails d’architecture](https://arxiv.org/html/2505.13033v3).
3. **Mesurer démarrage et latence.** Le contexte de base est de 512 observations ;
   la fiche recommande environ 1 536 à 2 048 points pour une détection stable.
   L’inférence CPU possible ne garantit pas notre cadence de 60 observations/s
   sur 38 canaux. Un essai local doit mesurer ces coûts.
4. **Conserver une comparaison honnête.** Figer scores et seuils avant confirmation,
   mesurer précision/rappel sans correction par segments, comparer à MAD/PCA,
   et signaler l’exposition préalable des tests SMD. Un score de classement
   publié n’est pas une précision obtenue dans SmartOps.

La bibliothèque officielle fournit une intégration Python/PyTorch ; les contraintes
de sa version exacte devront être résolues avant installation dans notre environnement.
Voir les [dépendances officielles](https://github.com/ibm-granite/granite-tsfm/blob/main/pyproject.toml).

Cette recherche ne télécharge pas les poids, ne modifie pas les dépendances et
n’intègre pas encore TSPulse dans l’interface. Le prochain livrable sera un essai
causal et reproductible des poids préentraînés sur SMD, avec coûts d’exécution
et résultats mesurés.
