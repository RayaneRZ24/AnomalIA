# Audit technique — Pistes d’amélioration et correctifs à traiter

Ce document recense les points d’amélioration identifiés lors de l’audit du projet **SmartOps**, classés par priorité avec les fichiers concernés et la piste de résolution recommandée.

---

## Priorité haute — Bugs fonctionnels et déploiement

- [ ] **Ne pas mettre en cache un repli transitoire du LLM vers les règles**
  - **Fichier** : [`src/smartops/replay_api.py`](../src/smartops/replay_api.py) (route `POST /runs/{identifier}/incidents/{incident_id}/diagnosis`, lignes 139–153)
  - **Problème** : Lorsque `client` est configuré mais que l’appel LLM échoue temporairement (quota HTTP 429 dépassé, coupure réseau, délai expiré), `diagnose()` renvoie un diagnostic de secours (`mode == "regles"`). Ce résultat dégradé est malgré tout stocké dans `request.app.state.diagnoses[key]`, ce qui empêche le bouton *« Relancer le diagnostic »* de réinterroger le modèle tant que l’incident n’a pas évolué.
  - **Piste** : Mettre en cache uniquement lorsque `client is None` ou `result["mode"] == "agent"`. Remplacer également `if len(cache) > 256: cache.clear()` par une éviction FIFO (`cache.pop(next(iter(cache)))`).

- [ ] **Aligner le délai d’attente navigateur sur celui du proxy Next.js pour le diagnostic**
  - **Fichiers** : [`frontend/src/components/incidents-panel.tsx`](../frontend/src/components/incidents-panel.tsx) (ligne 17) et [`frontend/src/app/api/backend/[...path]/route.ts`](../frontend/src/app/api/backend/%5B...path%5D/route.ts) (ligne 29)
  - **Problème** : Le proxy Next.js laisse `120000` ms (120 s) au diagnostic de l’agent (notamment pour absorber les attentes `Retry-After`), mais `incidents-panel.tsx` coupe l’appel côté navigateur à `90000` ms (90 s).
  - **Piste** : Passer le timeout client de `incidents-panel.tsx` à `125000` ms (légèrement supérieur au proxy pour recevoir une erreur JSON propre plutôt qu’un `AbortError` navigateur).

- [ ] **Durcir le parsing des appels d’outils et de la réponse JSON de l’agent LLM**
  - **Fichier** : [`src/smartops/agent.py`](../src/smartops/agent.py) (`Toolbox.call`, `Toolbox.measures`, `_parse`, `_investigate`)
  - **Problèmes** :
    1. `json.loads(call["function"].get("arguments") or "{}")` peut renvoyer `None` (si l’API émet `"null"`) ou une liste, provoquant un `AttributeError` sur `arguments.get(...)`.
    2. Dans `measures()`, un paramètre `avant` non numérique passé par le modèle lève `ValueError` et interrompt toute la tentative au lieu de retourner `{"erreur": ...}` au modèle.
    3. `_parse()` extrait de la première `{` à la dernière `}` (`find("{")` / `rfind("}")`), ce qui échoue si un modèle de raisonnement (`gpt-oss-120b`, Qwen, DeepSeek…) émet des accolades dans un bloc de réflexion avant le JSON final.
    4. Pour un run `tspulse-v1`, le seuil est stocké à la racine du profil (`profile["threshold"]` dans [`src/smartops/tspulse.py`](../src/smartops/tspulse.py)) et non dans `profile["features"][feature]["threshold"]`, si bien que `lire_mesures` renvoie `"seuil_en_echelles": null`.
  - **Piste** : Vérifier `isinstance(arguments, dict)` dans `_investigate`, convertir `avant` avec un bloc `try/except (TypeError, ValueError)`, utiliser `json.JSONDecoder().raw_decode` pour extraire le dernier objet JSON valide dans `_parse()`, et propager le seuil global TSPulse dans `diagnosis_context` ou `lire_mesures`.

- [ ] **Sécuriser la construction de `migrate` et les droits d’écriture du volume TSPulse sous Linux**
  - **Fichiers** : [`compose.yaml`](../compose.yaml) (lignes 20–45) et [`Dockerfile`](../Dockerfile) (lignes 12–13)
  - **Problèmes** :
    1. Le service `migrate` utilise `image: smartops-backend` sans `build: .` ni `pull_policy: build`, alors que `backend` dépend de `migrate`. Un `docker compose up -d` (sans `--build`) sur un poste neuf tente de télécharger `smartops-backend` depuis Docker Hub et échoue.
    2. Sur un hôte Linux natif, `./data/models/tspulse` créé par l’utilisateur hôte (`UID 1000`, mode `0755`) n’est pas inscriptible par l’utilisateur conteneur `smartops` (`UID 10001`), ce qui empêche la création à la volée de `profiles/*.json` (`PermissionError` converti en `503 MODEL_UNAVAILABLE`).
  - **Piste** : Ajouter `build: .` (ou `pull_policy: build`) sur `migrate` dans `compose.yaml`, et documenter les permissions de `data/models/tspulse/profiles` sous Linux (ou stocker le cache de profils générés à chaud dans un volume Docker dédié inscriptible par `10001`).

---

## Priorité moyenne — Concurrence, performance et base de données

- [ ] **Réduire la contention du verrou global `ReplayManager.lock` pendant l’inférence CPU**
  - **Fichier** : [`src/smartops/replay.py`](../src/smartops/replay.py) (`command`, `tick`, `read`, `alerts`, `incidents`, `events`, `page`)
  - **Problème** : `fit_detector()` au démarrage et `observe_tspulse()` dans `tick()` s’exécutent à l’intérieur de `with self.lock:`. Comme toutes les routes `GET` acquièrent également `self.lock`, une préparation ou un lot d’inférence PyTorch sur CPU bloque temporairement les lectures HTTP et le flux SSE.
  - **Piste** : Laisser les lectures PostgreSQL (`read`, `alerts`, `incidents`, `events`) s’appuyer directement sur les transactions MVCC de PostgreSQL sans prendre le verrou du worker, ou précharger `fit_detector` hors verrou avant la transition d’état.

- [ ] **Ajouter des index composites sur la table `alerts` et stabiliser le secret HMAC**
  - **Fichiers** : [`src/smartops/storage.py`](../src/smartops/storage.py) (modèle `Alert`), [`migrations/versions/`](../migrations/versions/), [`src/smartops/replay.py`](../src/smartops/replay.py) (ligne 46)
  - **Problème** : Seule la colonne `run_id` possède un index dédié (`ix_alerts_run_id`) en plus de la contrainte unique `(run_id, feature_id, detected_index)`, alors que les requêtes filtrent sur `(run_id, status)` et trient par `(run_id, detected_index DESC)`. Par ailleurs, `self.secret = secrets.token_bytes(32)` est régénéré à chaque démarrage, invalidant les curseurs de pagination en cours.
  - **Piste** : Ajouter une migration Alembic créant un index sur `(run_id, detected_index)` et `(run_id, status)`, et permettre de fixer optionnellement la clé HMAC via une variable d’environnement dans `Settings`.

---

## Priorité basse — Hygiène des dépendances, tests et documentation

- [ ] **Corriger les dépendances parasites (`httpx2`, `cn`) et supprimer le code mort**
  - **Fichiers** :
    - [`pyproject.toml`](../pyproject.toml) (ligne 27) : remplacer `"httpx2>=2.16.0"` par `"httpx>=0.28,<1"` dans `[dependency-groups].dev` (requis par `fastapi.testclient.TestClient`, aujourd’hui présent uniquement par dépendance transitive) puis régénérer `uv.lock`.
    - [`frontend/package.json`](../frontend/package.json) (ligne 16) : désinstaller le paquet npm inutilisé `"cn"` (`npm uninstall cn` dans `frontend/`, l’utilitaire réel étant dans [`frontend/src/lib/utils.ts`](../frontend/src/lib/utils.ts)).
    - [`frontend/src/components/latency-chart.tsx`](../frontend/src/components/latency-chart.tsx) : supprimer ce composant orphelin s’il n’est plus prévu à la feuille de route.
    - [`frontend/src/app/page.tsx`](../frontend/src/app/page.tsx) (ligne 105) : inclure `incidents.error` dans l’agrégation des erreurs affichées par la bannière d’alerte.

- [ ] **Compléter les tests E2E Playwright sur les incidents et éviter de salir l’arbre Git**
  - **Fichier** : [`frontend/e2e/integration.spec.ts`](../frontend/e2e/integration.spec.ts) (ligne 34)
  - **Problèmes** :
    1. Le test écrit systématiquement une capture d’écran dans `../reports/interface_smd.png` (fichier suivi par Git), ce qui laisse le dépôt modifié après chaque exécution locale de Playwright.
    2. Aucun test Playwright ne vérifie encore de bout en bout l’interaction utilisateur avec `IncidentsPanel` (filtre *Plusieurs indicateurs*, affichage des vérifications recommandées, lancement du diagnostic et focus graphique).
  - **Piste** : Déplacer les captures générées par les tests vers `test-results/` (ignoré par Git), et ajouter un test E2E dédié au panneau d’incidents.

- [ ] **Mettre à jour les légers écarts documentaires et ajouter un linter Python en CI**
  - **Fichiers** :
    - [`README.md`](../README.md) (ligne 35) : mentionner les **trois** méthodes disponibles dans l’interface (*Par indicateur* / MAD, *Indicateurs combinés* / PCA, et *TSPulse · préentraîné*) au lieu de deux.
    - [`docs_informatifs/incidents_diagnostic.md`](incidents_diagnostic.md) (ligne 39) : remplacer *« limitée à cinq étapes »* par *« huit étapes »* (`MAX_STEPS = 8` dans [`src/smartops/agent.py`](../src/smartops/agent.py)).
    - [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) : ajouter une vérification `ruff check` et `npm run typecheck` rapide en amont du build Docker.
