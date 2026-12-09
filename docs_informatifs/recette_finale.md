# Recette et démonstration d’AnomalIA

Cette recette complète les tests automatiques. Elle sert à valider le parcours
opérateur à deux, puis à préparer la démonstration. Le seul dataset du projet est SMD.

## Démarrer

Depuis la racine du dépôt, avec Docker Desktop démarré et les données déjà préparées :

```powershell
docker compose build backend
docker compose build frontend
docker compose up -d
docker compose ps
```

Attendre la réussite d'une commande avant la suivante. Ouvrir
<http://localhost:3000>. Les trois services persistants doivent être sains ; la
migration doit s'être terminée avec le code 0. Ne pas reconstruire les images ni
lancer une étude sur les 28 machines pendant une démonstration.

## Parcours manuel à valider

Noter pour chaque essai : machine, méthode, numéro d'observation, résultat attendu,
résultat obtenu et capture en cas d'écart. Les cases restent à cocher par le binôme.

- [ ] **Lecture** : sélectionner la première machine, « Par indicateur »,
  60 observations/s, puis « Lancer ». Les observations et le graphique avancent.
- [ ] **Pause et reprise** : mettre en pause ; la position doit rester stable.
  Reprendre ; elle doit augmenter. Le choix de machine reste bloqué pendant la lecture.
- [ ] **Ressources** : parcourir CPU, mémoire, disque et réseau. Les indicateurs
  changent ; l'absence d'alerte pour un composant est possible et doit être annoncée.
- [ ] **Alertes** : ouvrir les mesures d'une alerte. Vérifier le score, son seuil
  et la période. Cliquer « Afficher sur le graphique », puis revenir aux dernières
  observations. Le graphique ne doit pas dépasser la position de lecture.
- [ ] **Incidents** : comparer « Tous » et « Plusieurs indicateurs ». Ouvrir les
  vérifications recommandées et retrouver l'indicateur principal sur le graphique.
  Un incident regroupe des alertes proches ; sa sévérité est une règle de priorité.
- [ ] **Diagnostic** : mettre en pause, demander le diagnostic, lire les hypothèses,
  les indicateurs cités, les vérifications et les limites. Le mode affiché doit
  correspondre à celui réellement utilisé : agent ou règles.
- [ ] **Incident évolutif** : reprendre après un diagnostic ; si les preuves de
  l'incident changent, l'ancienne réponse ne doit plus être présentée comme actuelle.
- [ ] **Arrêt** : arrêter la lecture ; une autre machine doit devenir sélectionnable.
  Relancer une nouvelle lecture et vérifier qu'aucun diagnostic précédent ne réapparaît.
- [ ] **Analyse combinée** : arrêter, choisir « Indicateurs combinés », relancer et
  vérifier les contributeurs lorsqu'une alerte apparaît. Le délai peut varier selon la machine.
- [ ] **Petit écran et actualisation** : vérifier l'absence de débordement horizontal,
  puis recharger la page ; l'état persistant de la lecture doit être retrouvé.
- [ ] **TSPulse, essai séparé** : utiliser les poids et profils déjà préparés.
  Attendre le contexte de 512 observations ; aucune alerte n'est attendue avant.
  Ne pas lancer simultanément Ollama, une reconstruction et une évaluation globale.

## Diagnostic facultatif avec un modèle de langage

Sans configuration LLM, le diagnostic par règles fonctionne. Une panne, une réponse
invalide ou un délai dépassé produit également ce repli, explicitement affiché.
Le bouton permet de réessayer après une panne temporaire.

Le fournisseur doit gérer les appels d'outils et les messages de conversation de
l'API compatible OpenAI. Une compatibilité HTTP seule ne garantit pas un bon diagnostic.
Renseigner les valeurs dans le fichier local `.env`, jamais dans Git ni une capture :

```dotenv
LLM_BASE_URL=<URL se terminant par /v1>
LLM_MODEL=<identifiant exact du modèle disponible>
LLM_API_KEY=<si le fournisseur en demande une>
LLM_TIMEOUT=30
```

Pour un backend exécuté sur Windows, Ollama local utilise
`http://127.0.0.1:11434/v1`. Pour un backend Docker, vérifier d'abord que l'adresse
`http://host.docker.internal:11434/v1` est accessible depuis ce conteneur ;
ne pas modifier l'exposition réseau d'Ollama sans nécessité. Un changement du fichier
`.env` exige de recréer le backend : `docker compose up -d backend`.

Un appel utilise le délai configuré (maximum 60 s) ; les deux tentatives de huit
étapes maximum partagent un budget de 60 s, attentes de quota comprises.
Le relais web laisse 120 s et le navigateur 150 s. Le chargement
initial d'un modèle local peut dépasser ce budget ; le précharger séparément avant
la démonstration. La validation des identifiants ne prouve pas l'exactitude du texte.

L'essai du 30 novembre a obtenu une réponse avec `llama3.2:3b` sur CPU en 57,3 s,
avec consultation de `lire_mesures`. Le chemin GPU de ce poste a dépassé le délai.
Cet essai utilisait `LLM_TIMEOUT=50` et un contexte Ollama de 2048 jetons.
Cela reste un essai fonctionnel unique, proche du budget maximal, pas une garantie
de délai ni une évaluation de la qualité du diagnostic. Voir le
[compte rendu technique](validation_finale.md). Pour reproduire un essai CPU isolé,
Ollama documente `CUDA_VISIBLE_DEVICES=-1` et `GGML_VK_VISIBLE_DEVICES=-1`
([prise en charge matérielle](https://docs.ollama.com/gpu)) ; ces variables doivent
être présentes au démarrage du processus Ollama. Ne pas cumuler ce test et une construction.

## Démonstration en cinq minutes

1. Expliquer le besoin : surveiller des métriques de serveurs et aider à examiner les écarts.
2. Lancer la première machine en mode « Par indicateur » à 60 observations/s.
3. Mettre en pause après l'apparition d'un incident ; montrer les mesures et le regroupement.
4. Ouvrir les vérifications, le diagnostic et le graphique de l'indicateur principal.
5. Expliquer les résultats et les limites avec les rapports expérimentaux.

La démonstration rejoue des mesures réelles enregistrées. Elle ne mesure pas le PC
en direct. Les valeurs sont normalisées, pas des pourcentages physiques ; les positions
sont des numéros d'observation, pas des dates. SMD ne fournit pas les journaux système :
la corrélation métriques/journaux et la cause exacte d'une panne ne sont pas démontrées.
Les vérifications sont proposées à l'opérateur, jamais exécutées automatiquement.

Les scores de détection sont exploratoires et ne décrivent pas la qualité de l'agent LLM.
En particulier, les 71,6 % de l'étude d'incidents portent sur l'indicateur principal
dans 204 paires incident/anomalie qui se recouvrent, et ne représentent pas un taux
de diagnostic correct de toutes les pannes.

## Relancer les contrôles automatiques

```powershell
.venv/Scripts/python.exe -B -m pytest tests -m "not integration and not model" -q
Set-Location frontend
npm run typecheck
$env:PLAYWRIGHT_CHANNEL = "msedge"
npm run test:e2e -- --workers=1
```

Les tests PostgreSQL demandent `TEST_DATABASE_URL` et utilisent des schémas temporaires
isolés. Les tests navigateur exigent l'application démarrée. L'essai réel TSPulse est
optionnel et activé séparément dans `e2e/tspulse-live.spec.ts` ; les cas simulés de
l'interface ne mesurent aucune performance ML.

Les captures de chaque test et les traces en cas d'échec se trouvent dans
`frontend/test-results/`. Les images conservées sous `reports/` sont des archives
des validations précédentes et ne sont plus réécrites par les tests automatiques.
