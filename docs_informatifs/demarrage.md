# Démarrage et vérification

SMD est le seul dataset, figé dans `config/dataset.json`.

```powershell
uv sync --locked
uv run --no-sync python scripts/download_smd.py
uv run --no-sync python scripts/download_smd.py --verify-only
uv run --no-sync python scripts/audit_smd.py
uv run --no-sync python scripts/prepare_smd.py
```

Les données restent sous `data/raw/SMD`. L’audit produit `reports/smd_*`. La préparation
vérifie les empreintes et publie les 28 machines sous `data/monitoring-smd`. Les
annotations restent sous `data/evaluation-smd`, hors du volume backend.

Avec Docker Desktop démarré :

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose build backend
docker compose build frontend
docker compose up -d
```

Interface : <http://localhost:3000>. API : <http://localhost:18000/docs>.
PostgreSQL local : port 15432. Le backend monte seulement `data/monitoring-smd`, en
lecture seule. Si le registre est vide, aucune session ne peut être démarrée et
l’interface affiche un état vide sans série de substitution.

Les constructions sont séparées pour réduire les pointes de mémoire sur un poste
de développement. Attendre la fin de chaque commande avant la suivante. Les essais
opérateur et le déroulé de présentation sont dans [la recette finale](recette_finale.md).
Les délais réseau de construction sont augmentés pour les gros fichiers CPU,
avec deux téléchargements simultanés au maximum ([variables uv](https://docs.astral.sh/uv/reference/environment/)).

Le service `migrate` possède sa propre déclaration de construction de l'image backend,
ce qui permet aussi le premier démarrage par `docker compose up -d` sans image préexistante.
Sous Linux comme sous Docker Desktop, les poids TSPulse sont montés en lecture seule.
Les profils générés sont écrits dans le volume nommé `tspulse_profiles`, initialisé
avec le propriétaire UID 10001 à `/app/data/tspulse-profiles`. Les profils déjà préparés
près des poids restent réutilisés ; aucun `chmod 777` du dossier hôte n'est nécessaire.

Pour conserver les curseurs de pagination entre redémarrages, définir dans `.env`
`CURSOR_SIGNING_KEY` avec un secret aléatoire d'au moins 32 caractères, identique
entre les démarrages. Sans cette valeur, une clé éphémère est générée. Ne pas publier
le fichier `.env` ni la clé. Les lectures utilisent des transactions PostgreSQL
`REPEATABLE READ` en lecture seule, indépendantes du verrou des calculs du worker.

Contrôles rapides avant construction :

```powershell
uv run --no-sync ruff check src scripts tests migrations
npm --prefix frontend run typecheck
```

`uv run --no-sync pytest -q` lance les tests Python. Les tests PostgreSQL exigent
`TEST_DATABASE_URL` et créent des schémas isolés. Ne pas afficher ni enregistrer les secrets.
La CI prépare une petite fixture synthétique dans `data/monitoring-test` pour les
parcours du moteur générique. Cette fixture n’est pas SMD et ne sert pas à entraîner
ou évaluer un modèle. La production ne charge aucune fixture automatiquement.

## Évaluer le détecteur

```powershell
uv run --no-sync python scripts/evaluate_detector.py
```

Cette commande produit les prédictions avant de lire les annotations, puis écrit
`reports/detection_evaluation.json` et `.csv`. Elle ne change aucun seuil. Les profils
sont ajustés uniquement sur les références d’apprentissage préparées.

Comparer les deux candidats figés :
`uv run --no-sync python scripts/compare_detectors.py`.
Le script conserve le protocole et écrit `reports/detector_comparison.*`.
