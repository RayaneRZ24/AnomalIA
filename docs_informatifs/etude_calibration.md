# Étude de calibration et de référence temporelle

Étude exploratoire SMD du 12 novembre 2026, distincte du benchmark initial.
Les candidats restent hors ligne : cette étude n’enregistre pas de méthode
supplémentaire dans l’API et ne modifie pas le choix par défaut de l’interface.

**Décision : aucun remplacement validé.** La calibration globale passe le
critère de validation, mais échoue sur la confirmation interne. La variante
temporelle augmente la précision globale, avec un rappel insuffisant. Les
paramètres n’ont pas été changés après ces résultats.

## Résultats sur les 28 machines

| Méthode | Précision | Rappel | F1 | Points normaux signalés à tort | Segments entièrement manqués |
|---|---:|---:|---:|---:|---:|
| MAD actuel | 10,31 % | 59,64 % | 17,58 % | 152 775 | 122 / 327 |
| PCA actuelle | 17,48 % | 42,84 % | 24,83 % | 59 545 | 198 / 327 |
| MAD avec calibration globale | 11,81 % | 46,07 % | 18,80 % | 101 305 | 165 / 327 |
| Innovations causales et calibration globale | 28,11 % | 36,82 % | 31,88 % | 27 725 | 161 / 327 |

La dernière variante améliore le F1 global et réduit fortement les faux positifs,
mais elle manque davantage de points anormaux que MAD. Un meilleur F1 ne suffit
pas à respecter la contrainte de rappel fixée dans cette expérience.

## Choix sur validation puis confirmation

| Groupe / méthode | Précision | Rappel | Décision |
|---|---:|---:|---|
| Validation · MAD actuel | 12,02 % | 63,00 % | Contrôle |
| Validation · calibration globale | 13,90 % | 53,85 % | Sélectionnée selon la règle fixée |
| Validation · innovations causales | 29,93 % | 36,18 % | Rejetée : rappel inférieur à 50 % |
| Confirmation · MAD actuel | 19,53 % | 50,64 % | Contrôle |
| Confirmation · calibration globale | 22,95 % | 16,04 % | Échec du candidat sélectionné |
| Confirmation · innovations causales | 36,88 % | 14,05 % | Résultat descriptif, sans nouvelle sélection |

Le choix de la calibration globale a été enregistré avant le calcul des nouvelles
prédictions de confirmation. Après son échec, la variante temporelle n’a pas été
substituée au candidat sélectionné. La hausse de précision sur les 28 machines
ne doit pas masquer cet échec de confirmation.

## Ce que l’expérience apprend

- La référence temporelle atténue effectivement une longue alerte de régime :
  sur machine-3-4, les faux positifs passent de 20 004 à 1 403 et la précision
  de 4,61 % à 39,21 %, avec un rappel qui passe de 98,98 % à 92,63 %.
  Ce résultat local ne se généralise pas aux autres machines.
- Le multiplicateur global peut être excessif : il atteint **55,5555** sur
  machine-1-2 pour les deux candidats. Ceux-ci n’y détectent aucun des **542
  points anormaux**. Il faut étudier la sensibilité de cette calibration à la
  variable extrême, sans plafonner le multiplicateur a posteriori pour embellir
  les résultats de cette étude.
- Le problème des incidents manqués n’est pas résolu : sur machine-2-2, le
  rappel reste proche de 1 % pour la calibration globale et de 1,5 % pour la
  variante temporelle. Des seuils plus stricts ne créent pas les signaux manquants.
- L’absorption d’un palier persistant par la référence glissante est démontrée
  par le test synthétique. Elle constitue une explication possible de certaines
  pertes de rappel, sans être prouvée comme leur cause unique sur SMD.

Une prochaine étude devrait donc examiner une calibration moins sensible à une
variable extrême et une référence temporelle protégée contre l’absorption d’une
anomalie, avec un nouveau protocole et de nouveaux candidats fixés avant mesures.
Les deux variantes de cette étude restent des expériences, pas des méthodes
annoncées fiables pour l’exploitation.
L’[étude suivante de référence protégée](etude_reference_protegee.md) teste
explicitement le gel de l’adaptation et une ancre historique, sans modifier
les présents résultats ni leur protocole.

## Protocole fixé avant les nouvelles mesures

Le [protocole figé](../config/calibration_study_protocol.json) contient les
paramètres, empreintes des sources et affectations des 28 machines :

- 14 machines de développement ;
- 7 machines de validation pour choisir entre les deux variantes fixes ;
- 7 machines de confirmation interne, dont les nouvelles prédictions sont calculées après l’enregistrement du choix.

Les groupes viennent d’un tri SHA-256 des identifiants avec la graine
`smartops-calibration-study-2026-11-12`, sans utiliser les scores pour affecter
les machines. Il n’y a ni recherche de paramètres ni modification des candidats
après mesure. Les deux variantes sont mesurées sur chaque machine avant lecture
de ses labels. Les contrôles MAD/PCA proviennent des résultats déjà reproduits
par le diagnostic ; l’empreinte de ce rapport est conservée dans le protocole.

Le train publié reste la seule source des profils et seuils. Les annotations du
test ne servent qu’au calcul des métriques et au choix entre les candidats déjà
fixés sur les machines de validation.

**Limite :** les tests des 28 machines ont déjà été examinés dans les études
précédentes. La confirmation interne organise les nouvelles expériences ; elle
ne crée pas un test indépendant ni une preuve de généralisation.

## Candidat 1 : MAD avec calibration globale

Version `mad-global-v2`.

Le candidat ajuste d’abord les mêmes médianes, échelles robustes et seuils par
variable que MAD sur le découpage chronologique 80 % / 20 % du train. Sur la
partie de calibration, il calcule ensuite à chaque observation :

`score_global = max_j(|x_j - médiane_j| / échelle_j / seuil_j)`.

Le multiplicateur commun vaut le maximum entre 1 et le quantile 99,5 % de ce
score. Tous les seuils individuels sont multipliés par ce facteur. Le score et
les seuils individuels utilisent donc la même partie de calibration ; il ne
s’agit pas d’une nouvelle partition indépendante ni d’une garantie statistique.

Cette règle vise la décision globale portant sur 38 variables. Elle ne diminue
aucun seuil individuel. Persistance de trois observations et récupération de
cinq observations sont conservées. Une fréquence empirique de dépassement sur
la calibration n’est pas une garantie de faux positifs sur le test, notamment
en présence d’un décalage de régime et de dépendances temporelles.

## Candidat 2 : innovations causales et calibration globale

Version `mad-local-global-v1`.

Chaque valeur est remplacée par son écart à la médiane des **128 observations
précédentes**, en excluant l’observation courante. Le même ajustement robuste et
la même calibration globale sont appliqués à ces écarts.

Le train et le test démarrent chacun avec leur propre historique vide ; aucune
continuité entre les deux séries publiées n’est supposée. Les 128 premières
observations du train ne servent pas à ajuster le modèle. L’ajustement et la
calibration utilisent ensuite 80 % / 20 % des observations restantes. Les 128
premières observations du test sont indisponibles pour ce candidat et comptées
comme des prédictions négatives, sans être exclues des métriques. Le rapport
enregistre ce coût de démarrage par machine.

La médiane glissante ne dépend d’aucune observation future. Elle peut réduire
les longues alertes liées à un niveau devenu durable. **Elle peut aussi absorber
une anomalie persistante et aggraver le rappel.** Aucune protection contre cette
absorption n’est revendiquée pour ce candidat expérimental. Le test synthétique
d’un palier persistant vérifie explicitement ce comportement.

Les scores portent sur des résidus, pas sur les niveaux bruts normalisés.
Leurs profils expérimentaux ne doivent pas être injectés dans l’API ou affichés
comme des preuves de niveau physique sans une intégration spécifique.

## Règle de choix et de confirmation

Sur les sept machines de validation, retenir le candidat de meilleure précision
micro qui satisfait simultanément :

1. Un rappel micro d’au moins **50 %**.
2. Une précision micro strictement supérieure à celle de MAD sur ces machines.

Le rappel minimal est une convention de cette expérience, fixée avant les
mesures ; il ne constitue pas un engagement métier. En cas d’égalité, le rappel
puis l’identifiant de version départagent les candidats. Si aucun ne satisfait
ces critères, aucun candidat n’est sélectionné.

Le choix et les résultats de validation sont enregistrés dans un fichier figé
**avant les prédictions sur les machines de confirmation**. Les deux variantes
fixes y sont ensuite rapportées, sans changer de sélection. Un candidat choisi
doit à nouveau respecter les deux critères sur la confirmation interne.

Les mesures comprennent précision, rappel, F1, taux de points normaux signalés
à tort, résultats par machine et segments entièrement manqués. Aucun
ajustement des prédictions aux intervalles annotés n’est réalisé.

## Reproduction

```powershell
.venv/Scripts/python.exe -B scripts/study_calibration.py
.venv/Scripts/python.exe -B -m pytest tests -m "not integration" -q
```

Le script exige le diagnostic précédent et les données SMD préparées. Il refuse
d’écraser un protocole ou une sélection dont le contenu serait différent. Une
modification du code ou des paramètres impose une nouvelle étude identifiée.
L’empreinte du protocole est calculée sur sa sérialisation JSON triée, indentée
avec deux espaces, encodée en UTF-8 avec fins de ligne LF ; les empreintes des
sources et du rapport de contrôle portent sur leurs octets exacts.

Fichiers produits : [résultats](../reports/calibration_study.json),
[machines](../reports/calibration_study_machines.csv),
[sélection avant confirmation](../reports/calibration_study_selection.json).

## Vérification technique

Les 16 tests hors intégration passent, dont trois nouveaux tests couvrant la
calibration de l’union des variables, la causalité et le démarrage de la fenêtre,
l’absorption d’un palier persistant, l’ordre JSON du profil, les groupes
reproductibles, le rejet d’un candidat trop peu sensible et les fichiers figés.
Les huit tests d’intégration PostgreSQL ne sont pas nécessaires à cette étude
hors ligne et n’ont pas été relancés pour ce changement.
Les empreintes figées des sources, du protocole et du rapport de contrôle ont été
vérifiées après l’exécution, ainsi que les 16 agrégats groupe/méthode à partir
des 112 lignes machine/méthode exportées. L’étude est terminée sur les 28 machines.
