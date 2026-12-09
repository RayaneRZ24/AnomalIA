# Incidents, explications, recommandations et agent de diagnostic

Étude du 30 novembre 2026. Les détecteurs MAD et PCA ne sont pas modifiés :
cette étape organise leurs alertes et les rend exploitables par un opérateur.

Les essais fonctionnels ultérieurs avec un modèle local réel sont documentés dans
[la validation technique](validation_finale.md). Ils ne mesurent pas la qualité des
textes sur un ensemble annoté et ne changent pas les résultats de cette étude.

## Fonctions ajoutées

| Fonction | Ce que voit l’opérateur | Code |
|---|---|---|
| Regroupement en incidents | Alertes proches fusionnées : début, fin, ressources, nombre d’alertes | `src/smartops/incidents.py` |
| Explication | Indicateurs classés par écart à leur seuil, phrase de synthèse | `rank_indicators`, `explain` |
| Signature et sévérité | Famille d’écart (TCP, disque, swap…), sévérité mineure / majeure / critique | `classify`, `_severity` |
| Recommandations | Vérifications opérationnelles identifiées (`CPU-1`, `NET-2`…) | `CHECKS`, `SIGNATURES` |
| Agent de diagnostic | Hypothèses avec confiance, vérifications choisies, limites | `src/smartops/agent.py` |

API : `GET /api/v1/runs/{id}/incidents?corroborated=true|false` et
`POST /api/v1/runs/{id}/incidents/{incident_id}/diagnosis`.

Deux alertes appartiennent au même incident si leurs intervalles se recouvrent ou sont
séparés d’au plus **30 observations**. Un incident est dit **corroboré** lorsqu’au moins
deux indicateurs distincts ont déclenché une alerte. Le classement des indicateurs utilise
le score maximal divisé par le seuil propre à l’indicateur ; une alerte combinée (PCA)
répartit son score entre ses contributeurs enregistrés. Ces paramètres sont fixés dans
`incidents.CONFIG` avant toute mesure.

Les incidents sont calculés à la lecture, à partir des alertes déjà persistées et visibles
jusqu’au curseur confirmé : aucune migration, aucune observation future, aucune annotation.

## Agent de diagnostic

L’agent reçoit un incident et peut appeler trois outils en lecture seule :

- `lire_mesures` : statistiques d’un indicateur de l’incident avant et pendant l’écart,
  bornées au curseur confirmé ;
- `catalogue_verifications` : vérifications et signatures disponibles ;
- `incidents_precedents` : incidents antérieurs de la même lecture.

Sa réponse JSON est validée : un indicateur absent de l’incident ou une vérification
absente du catalogue est supprimé, la boucle est limitée à huit étapes par tentative
(deux tentatives au maximum partageant un budget de 60 secondes), et toute erreur
(réseau, délai, JSON invalide) bascule vers le **diagnostic par règles**. L’interface
indique toujours quel mode a produit le texte. Le contexte de l’incident est préparé sous
le verrou de relecture, mais l’appel au modèle s’exécute hors verrou : un modèle lent ne
bloque jamais la relecture. Un incident inchangé n’est pas renvoyé au modèle (cache FIFO
de 256 entrées). Un repli temporaire par règles n'est pas conservé quand un LLM est configuré.
Les arguments d'outils invalides sont signalés au modèle pour correction et le JSON final
est extrait indépendamment d'un éventuel bloc de raisonnement. Pour TSPulse, l'outil expose
le seuil global du score et l'échelle d'erreur, distincts d'un seuil MAD par indicateur.

N’importe quelle API compatible OpenAI convient. Offres gratuites possibles :
Groq (`openai/gpt-oss-120b`), Google Gemini (`gemini-2.5-flash`), OpenRouter
(modèles `:free`) ou Ollama en local, sans clé et sans sortie de données. Voir
`.env.example`. Seules des mesures normalisées et anonymes de SMD sont transmises.
Les offres gratuites ont des quotas et peuvent conserver les requêtes selon leurs
conditions : à vérifier avant tout usage hors projet de cours.

## Résultats sur les 28 machines

Script : `scripts/evaluate_incidents.py`. Le protocole
(`config/incident_protocol.json`) est figé avant les prédictions ; les annotations ne sont
lues qu’après le calcul de tous les incidents d’une machine. Les rôles
développement / validation / confirmation sont ceux de l’étude de calibration.

**Règle de choix fixée avant les mesures** : pour chaque méthode, garder la variante de
meilleur F1 incident sur validation, à condition d’un rappel des segments d’au moins 50 %.
Elle retient **« incidents corroborés » pour MAD** et **« tous les incidents » pour PCA**.
Ce sont les filtres par défaut de l’interface.

### Détection au niveau incident

| Méthode · variante | Groupe | Alertes → incidents | Incidents corrects | Segments trouvés | F1 incident | Délai médian |
|---|---|---:|---:|---:|---:|---:|
| MAD · tous | 28 machines | 5 297 → 730 | 23,0 % | 63,0 % | 33,7 % | 0 obs. |
| MAD · corroborés (retenu) | 28 machines | 4 662 → 371 | 37,7 % | 56,9 % | 45,4 % | 0 obs. |
| MAD · tous | Confirmation | 953 → 234 | 25,2 % | 60,2 % | 35,5 % | 2 obs. |
| MAD · corroborés (retenu) | Confirmation | 798 → 126 | **38,9 %** | **51,6 %** | **44,4 %** | 3 obs. |
| PCA · tous (retenu) | 28 machines | 490 → 339 | 40,4 % | 39,8 % | 40,1 % | 3 obs. |
| PCA · tous (retenu) | Confirmation | 74 → 70 | 50,0 % | 36,6 % | 42,2 % | 6 obs. |

Un incident est correct s’il recouvre un segment annoté ; un segment est trouvé si un
incident le recouvre. Le filtre corroboré, choisi sur validation, **tient sur la
confirmation** : la part d’incidents corrects passe de 25 % à 39 % pour MAD, au prix de
9 points de rappel des segments.

**Limite importante** : ces mesures par incident sont plus favorables que les mesures
point par point. À l’intérieur des incidents MAD retenus, seuls **10,9 %** des points
sont annotés anormaux (21,4 % sur la confirmation) : certains incidents durent bien plus
longtemps que l’anomalie, par exemple plus de 8 000 observations sur machine-1-1. La précision
point par point des détecteurs reste celle de [la comparaison](comparaison_detecteurs.md).

### Justesse des explications

SMD annote, pour chaque anomalie, les indicateurs responsables (`interpretation.txt`).
On compare le classement des indicateurs de l’incident à cette annotation, uniquement
pour les incidents qui recouvrent l’anomalie (méthode HitRate des auteurs de SMD) :

| Méthode | Paires évaluées | Indicateur principal correct | HitRate@100 % | HitRate@150 % | Hasard @100 % / @150 % |
|---|---:|---:|---:|---:|---:|
| MAD · corroborés | 204 | **71,6 %** | 44,1 % | 49,1 % | 19,0 % / 28,5 % |
| MAD · corroborés · confirmation | 53 | 71,7 % | 45,6 % | 47,0 % | 18,0 % / 27,0 % |
| PCA · tous | 153 | 73,2 % | 30,7 % | 31,7 % | 19,0 % / 28,5 % |

L’indicateur présenté en premier fait partie des indicateurs annotés dans environ
**7 cas sur 10**, soit plus de trois fois mieux qu’un classement aléatoire. Pour PCA, le
HitRate reste limité car une alerte combinée ne conserve que trois contributeurs.

### Non mesuré

- La **signature**, la **sévérité** et les **vérifications** ne sont pas évaluables
  sur SMD : il n’existe pas d’annotation de cause ni de procédure. Ce sont des règles
  expertes fixées a priori, présentées comme des hypothèses.
- La qualité des textes de l’agent LLM n’est pas mesurée : aucun modèle n’était configuré
  lors de cette étude. Les tests vérifient la boucle d’outils, la validation et le repli
  avec un modèle simulé.
- Toutes les machines SMD avaient déjà été examinées : ces résultats restent
  exploratoires, comme les études précédentes.

## Reproduction

```powershell
$env:PYTHONPATH = "src;scripts"
.venv/Scripts/python.exe -B scripts/evaluate_incidents.py
.venv/Scripts/python.exe -B -m pytest tests/test_incidents.py -q
```

Rapports : [synthèse](../reports/incident_evaluation.json),
[détail par machine](../reports/incident_evaluation_machines.csv).
