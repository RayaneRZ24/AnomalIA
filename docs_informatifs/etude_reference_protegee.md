# Étude d’une référence temporelle protégée

Étude exploratoire SMD du 14 novembre 2026. Un candidat fixe est évalué hors
ligne : `mad-protected-ewma-v1`. Les études précédentes sont conservées.

**Décision : remplacement rejeté selon les critères fixés.** Le candidat passe
la validation, mais échoue sur la confirmation interne. Il reste hors de l’API
et de l’interface ; les paramètres n’ont pas été changés après les mesures.

## Résultats

Les 28 machines couvrent 708 420 observations et 327 segments anormaux.

| Méthode | Précision | Rappel | F1 | Points normaux signalés à tort | Segments entièrement manqués |
|---|---:|---:|---:|---:|---:|
| MAD actuel | 10,31 % | 59,64 % | 17,58 % | 152 775 | 122 / 327 |
| Référence temporelle précédente, non protégée | 28,11 % | 36,82 % | 31,88 % | 27 725 | 161 / 327 |
| Référence protégée | 12,20 % | 56,11 % | 20,04 % | 118 896 | 132 / 327 |

Face à MAD, les faux positifs diminuent de **33 879 points, soit 22,2 %**,
mais 1 041 points anormaux supplémentaires sont manqués. La protection conserve
plus de rappel que la référence temporelle précédente, avec une précision plus
faible. Elle ne résout donc pas simultanément les deux difficultés.

| Groupe / méthode | Précision | Rappel | Conclusion |
|---|---:|---:|---|
| Validation · MAD actuel | 12,02 % | 63,00 % | Contrôle |
| Validation · référence protégée | 13,89 % | 61,90 % | Éligible à la confirmation |
| Confirmation · MAD actuel | 19,53 % | 50,64 % | Contrôle |
| Confirmation · référence protégée | 17,20 % | 48,44 % | Échec des deux critères |

Sur la confirmation, la précision est inférieure à celle de MAD et le rappel
reste sous 50 %. Le seuil minimal n’est pas abaissé a posteriori, et les groupes
ne sont pas recomposés pour obtenir un résultat favorable.

Les gains sont hétérogènes. Sur machine-2-9, les faux positifs passent de 11 587
à 2 094, avec 201 points anormaux manqués contre 92 auparavant. Sur machine-1-8,
ils augmentent de 5 972 à 7 966, et les points anormaux manqués de 419 à 447.
Le mécanisme peut donc dégrader les résultats de certaines machines, même si
ses totaux globaux progressent.

## Fonctionnement

La médiane, l’échelle robuste et le seuil MAD de chaque variable sont ajustés
sur le train publié avec le découpage chronologique 80 % / 20 % actuel. Ces
paramètres historiques ne changent jamais pendant la lecture du test.

Chaque variable possède en plus un centre adaptatif, initialisé à sa médiane
historique. À chaque observation, avant toute mise à jour :

1. Calculer l’écart au centre adaptatif et l’écart à la médiane historique,
   divisés par l’échelle robuste fixe.
2. Considérer la variable comme suspecte dès que son écart adaptatif dépasse
   **75 % du seuil MAD**, ou que l’écart historique dépasse **deux fois ce seuil**.
3. Suspendre la mise à jour de cette variable dès le premier point suspect,
   sans attendre l’ouverture d’une alerte. Une alerte active bloque aussi la
   mise à jour pendant les observations de récupération.
4. En dehors de ces cas, mettre à jour le centre par une moyenne exponentielle :
   `centre_suivant = centre + (2 / 129) × (valeur - centre)`.

La décision anormale vaut : écart adaptatif supérieur au seuil MAD **ou** écart
historique supérieur à deux fois ce seuil. La confirmation demande trois
observations anormales consécutives et la récupération cinq observations
conformes, comme pour MAD actuel. Les valeurs manquantes suspendent l’adaptation
et ne prouvent jamais une récupération.

Le gel est **par variable**, sans bloquer automatiquement les autres indicateurs.
L’échelle et les seuils ne sont pas adaptés. Aucune observation future ni aucun
label de test n’intervient. Le centre part de la référence apprise, sans supposer
que train et test sont deux séries temporelles contiguës ; aucun démarrage de
128 points du test n’est exclu ou nécessaire pour cette variante.

L’EWMA remplace ici la médiane glissante non protégée de l’étude précédente.
Le coefficient correspond à une mémoire exponentielle, pas à une fenêtre
strictement bornée aux 128 derniers points. Une observation déjà utilisée garde
un poids qui décroît ; les observations bloquées n’entrent pas dans le centre.

## Ce que la protection garantit et ses limites

Sur le test synthétique d’un palier au-dessus du seuil, le centre se fige au
premier dépassement suspect et l’alerte reste active jusqu’à la fin. La variante
ne fait donc pas disparaître ce palier en le réinjectant dans sa référence.

Une dérive lente suffisamment petite peut être suivie. La référence historique
impose une limite : au-delà du seuil historique, une alerte peut être maintenue
même lorsque le centre adaptatif s’était rapproché du signal.

Cela ne distingue pas automatiquement une panne persistante d’un changement
normal de régime. Un changement normal mais brutal peut aussi figer le centre
et produire une longue fausse alerte. Une anomalie progressive sous la bande de
garde peut être partiellement absorbée, jusqu’à la limite de l’ancre historique.
Les tests synthétiques établissent des comportements précis, pas une garantie
de détection de tous les incidents réels.

Le multiplicateur global de l’étude précédente n’est pas réutilisé : cette
variante teste la protection avec les seuils MAD individuels initiaux. Elle
n’apporte pas une nouvelle calibration statistique du taux global d’alerte.

## Protocole fixé avant les nouvelles mesures

[Protocole JSON](../config/protected_study_protocol.json).

- Mêmes 14 machines de développement, 7 de validation et 7 de confirmation que
  l’étude précédente, affectées sans utiliser les performances pour les répartir.
- Un seul candidat, sans recherche de paramètres ni changement après mesure.
- Prédictions complètes avant lecture des labels de chaque machine.
- Contrôles MAD, PCA et variantes précédentes provenant du rapport antérieur,
  identifié par son empreinte SHA-256.
- Éligibilité sur validation : précision micro strictement supérieure à MAD et
  rappel micro d’au moins **50 %**. Ce minimum est une convention de l’étude.
- Éligibilité enregistrée avant le calcul des nouvelles prédictions de confirmation.
- Pour envisager une intégration, ces deux critères doivent être satisfaits sur
  validation, confirmation interne **et** sur les 28 machines réunies.
- Même calcul point par point, union des alertes par variable, intervalle
  [détection, récupération), sans ajustement aux segments annotés.

Toutes ces machines ont déjà été examinées, y compris dans l’étude précédente.
Cette séparation ordonne la nouvelle expérience ; elle ne crée pas une validation
indépendante. Une confirmation favorable resterait une observation exploratoire.

## Reproduction

```powershell
.venv/Scripts/python.exe -B scripts/study_protected.py
.venv/Scripts/python.exe -B -m pytest tests -m "not integration" -q
```

Le script exige les données SMD préparées et
`reports/calibration_study_machines.csv`. Il ne modifie ni le backend actif,
ni les données, ni les anciennes études. Le protocole et l’éligibilité sont
figés ; une modification exige une nouvelle étude identifiée.

L’empreinte du protocole porte sur le JSON trié, indenté avec deux espaces,
encodé UTF-8 avec fins de ligne LF. Les empreintes des sources et du contrôle
portent sur leurs octets exacts.

Rapports : [synthèse](../reports/protected_study.json),
[machines](../reports/protected_study_machines.csv),
[compteurs d’adaptation par variable](../reports/protected_study_adaptation.csv),
[éligibilité avant confirmation](../reports/protected_study_selection.json).

## Tests techniques

20 tests hors intégration passent, dont quatre nouveaux tests portant sur :

- Le gel avant confirmation et la conservation d’un palier anormal persistant.
- Le suivi d’une dérive bornée et la limite imposée par l’ancre historique.
- Les valeurs manquantes, la causalité, l’indépendance du découpage en lots,
  la reprise depuis un état JSON et l’absence de mutation de l’état fourni.
- Le rejet d’une variante très précise mais sous le minimum de rappel.

Les huit tests d’intégration PostgreSQL sont exclus de cette vérification hors
ligne ; le code de l’API et l’interface ne sont pas modifiés.
Après l’exécution, les empreintes des sources, du protocole et du contrôle sont
conformes. Les 20 agrégats groupe/méthode sont vérifiés à partir des 140 lignes
machine/méthode. Pour chacune des 1 064 variables évaluées, le nombre de mises
à jour plus le nombre d’observations gelées couvre exactement toute la série,
et le centre adaptatif final reste dans [0, 1].
