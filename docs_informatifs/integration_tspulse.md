# Intégration TSPulse

## Résultat de l’intégration et du pilote

La version Docker est en service et le parcours navigateur TSPulse avec les
poids officiels passe : lancement, contexte, analyse, pause et arrêt. Les sept
tests navigateur passent, dont un parcours réel sans réponses simulées. Le
checkpoint et son empreinte sont aussi vérifiés dans le profil persisté en base.
La capture [interface réelle](../reports/tspulse_live.png) correspond à ce test.

Vérification finale du 15 novembre : les 32 tests backend ont passé lors du
contrôle complet avec PostgreSQL et poids réels. Les trois tests ciblés TSPulse
ont ensuite passé après la dernière correction de gestion mémoire, notamment
l’interruption et le rollback du curseur lors d’une erreur d’inférence depuis
une commande API. Cette correction est incluse dans l’image backend redéployée,
et le parcours navigateur avec poids réels a passé de nouveau sur cette image.

Le pilote est terminé sur les **trois machines prédéfinies et 80 873 observations**.
Les mêmes machines et mêmes points sont utilisés pour les trois méthodes :

| Méthode | Précision micro | Rappel micro | F1 micro | Points normaux signalés à tort | Segments entièrement manqués |
|---|---:|---:|---:|---:|---:|
| MAD | 19,18 % | 74,38 % | 30,49 % | 13 078 | 6 / 25 |
| PCA | 49,92 % | 63,45 % | 55,88 % | 2 655 | 12 / 25 |
| TSPulse adapté | 37,17 % | 20,35 % | 26,30 % | 1 435 | 11 / 25 |

TSPulse signale moins de points normaux que ces contrôles mais manque **3 323
des 4 172 points anormaux**. Le pilote ne confirme pas sa supériorité ; PCA
obtient une meilleure précision et un meilleur rappel sur ces trois machines.
TSPulse reste une méthode supplémentaire à évaluer, pas un remplacement par défaut.
Les résultats du pilote ne doivent pas être comparés directement aux agrégats
antérieurs sur les 28 machines.

| Machine | Précision TSPulse | Rappel TSPulse | Débit hors ligne |
|---|---:|---:|---:|
| machine-1-1 | 32,33 % | 20,38 % | 169,6 observations/s |
| machine-2-1 | 66,07 % | 3,16 % | 170,0 observations/s |
| machine-3-1 | 49,62 % | 85,39 % | 150,7 observations/s |

Les débits mesurent l’inférence et la reconstruction des alertes hors ligne,
avec lots, hors chargement initial et calibration. Ils ne garantissent pas le
débit de l’API sous plusieurs utilisateurs. Le test réel de relecture à 60 obs/s
dépasse le contexte et confirme l’égalité du curseur et de l’index analysé.

Sources locales : [résultats JSON](../reports/tspulse_pilot_v3.json),
[détail CSV](../reports/tspulse_pilot_v3_machines.csv),
[validation du service](../reports/validation_tspulse.json).

## Poids et dépendances

AnomalIA ajoute **TSPulse · préentraîné** comme méthode explicite, avec MAD
conservé par défaut. SMD reste le seul dataset du projet.

[Provenance figée](../config/tspulse_model.json), modèle officiel
[`ibm-granite/granite-timeseries-tspulse-r1`](https://huggingface.co/ibm-granite/granite-timeseries-tspulse-r1),
révision `2e64fcdc2a06d3565dfadaf0065c0ab5055f80f2`.
Le téléchargement et le chargement vérifient les fichiers par SHA-256. Le
chargement utilise safetensors, les fichiers locaux et le mode évaluation,
sans poids manquants ni poids réinitialisés. Aucun téléchargement n’est effectué
par le backend pendant une lecture. La licence est conservée dans
[third_party](../third_party/TSPulse-LICENSE.txt).

Les dépendances CPU sont inscrites dans `pyproject.toml` et `uv.lock` :
granite-tsfm 0.3.12, PyTorch CPU 2.11 et Transformers 4.57.6. Le projet cible
Python 3.11 à 3.13. L’interface reste Next.js ; les démonstrations Streamlit
de la bibliothèque ne sont pas utilisées.

## Préparation

À la racine du projet, avec Docker Desktop démarré :

```powershell
uv sync --locked
.venv/Scripts/python.exe -B scripts/download_tspulse.py
.venv/Scripts/python.exe -B scripts/prepare_tspulse.py --machine machine-1-1
docker compose up -d --build
```

La préparation lit uniquement la référence d’apprentissage et écrit un profil
dans `data/models/tspulse/profiles`. Le cache est lié aux empreintes du train,
des poids, des variables et de la configuration, puis vérifié avant réutilisation.
`prepare_tspulse.py` sans argument prépare les trois machines pilotes historiques ;
`--all` prépare les 28 machines. Le premier lancement peut aussi préparer un
profil absent, avec un état « Préparation… » et un délai de démarrage de 15 minutes.
Le lancement suivant réutilise le profil.

Le backend monte les données de surveillance sans annotations et le dossier du
modèle. Les labels d’évaluation ne sont pas montés dans le service. Les migrations
réutilisent la même image que le backend ; les bibliothèques lourdes disposent
d’une couche de construction distincte des sources et d’un cache uv Docker.

Prévoir de la mémoire et de l’espace disque libres pour l’installation et les
images. Une tentative a échoué sur le poste saturé, avec environ 260 Mo de RAM
libre. Éviter les constructions et évaluations lourdes concurrentes sur ce poste.
Les lots ont été réduits à 16 canaux, et le réglage CPU par défaut est un thread
(`SMARTOPS_TORCH_THREADS`). Les mesures courtes favorisent ce réglage, sans
constituer une garantie de débit du service complet.

## Scoring causal

Les poids restent ceux du modèle publié, sans fine-tuning. Le modèle officiel à
un canal est appliqué aux 38 indicateurs en lots indépendants. Il n’apprend pas
automatiquement les corrélations propres aux métriques SMD.

Une fenêtre de **512 observations passées** produit les **16 prévisions**
suivantes. Chaque valeur est comparée à sa prévision lorsqu’elle arrive.
Les prévisions en cache ne contiennent pas les observations futures réelles.
Les 512 premiers points du test constituent le contexte ; le premier score est
disponible à l’index 512. L’interface distingue ce contexte d’une absence d’alerte.

Le train est séparé chronologiquement 80 % / 20 %. Des blocs de 16 prévisions
sont échantillonnés uniformément tous les 128 points de référence pour limiter
le coût CPU. Le nombre exact de points scorés est conservé dans le profil.
Le test est ensuite scoré entièrement, sans ce saut.

L’échelle par variable est fixée sur les erreurs absolues de la première partie :
maximum de leur médiane, de 1,4826 fois leur MAD et de 0,001. Le score global
est le maximum des erreurs normalisées sur les 38 canaux. Le seuil est le
quantile 99,5 % de ces scores sur la seconde partie, avec un minimum de 3.
Les labels de test n’interviennent pas dans ces calculs.

Trois dépassements consécutifs ouvrent une alerte globale ; cinq observations
sous le seuil la ferment. La catégorie affichée est l’indicateur dominant à
l’ouverture. Les contributions indiquent des écarts prédictifs, pas une cause
de panne. Le score n’est pas une probabilité.

L’adaptation utilise la tête de prévision, pas toute la pipeline rétrospective
officielle. Elle ne réajuste pas la normalisation sur le test et n’utilise pas de
lissage centré. Les performances publiées ne peuvent pas lui être attribuées.

## Reproduction des tests

```powershell
# Logique hors PostgreSQL et poids réels
.venv/Scripts/python.exe -B -m pytest tests -m "not integration and not model" -q
# Vrais poids téléchargés
.venv/Scripts/python.exe -B -m pytest tests/test_tspulse.py -m model -q
# Trois machines pilotes complètes
.venv/Scripts/python.exe -B scripts/evaluate_tspulse.py
# Les 28 machines, plus coûteux
.venv/Scripts/python.exe -B scripts/evaluate_tspulse.py --all
```

Le pilote utilise machine-1-1, machine-2-1 et machine-3-1, définies dans la
configuration SMD antérieure à cette étude. Il écrit un protocole figé avant
prédictions et labels, puis `reports/tspulse_pilot_v3.json` et
`reports/tspulse_pilot_v3_machines.csv` après réussite. Les 512 points de contexte
sont comptés comme négatifs, sans exclusion des métriques. Aucun ajustement des
prédictions aux segments annotés n’est appliqué.

Les protocoles v1/v2 sont conservés comme tentatives interrompues pour coût ou
mémoire, sans résultats publiés. Les paramètres n’ont pas été choisis à partir
de performances de test observées. SMD ayant déjà été examiné, l’évaluation
reste exploratoire et le pilote ne représente pas les 28 machines.

Les tentatives interrompues n’ont pas été utilisées pour choisir des seuils
d’après les labels. Après libération des ressources du poste, la version v3
a été exécutée jusqu’au bout ; aucun paramètre n’a ensuite été modifié à partir
de ces résultats.

## Cache de profils en déploiement

En local, le chemin par défaut reste `data/models/tspulse/profiles`. Sous Docker,
les poids sont en lecture seule et `SMARTOPS_TSPULSE_PROFILES_DIR` désigne le volume
nommé `/app/data/tspulse-profiles`, initialisé pour UID 10001. Les profils préparés
près des poids restent lus comme solution de repli, sans recalibration. Les paramètres,
poids et empreintes des profils restent inchangés. Les anciens protocoles conservent
les empreintes du code employé lors de leurs études ; leur historique n'est pas réécrit.
