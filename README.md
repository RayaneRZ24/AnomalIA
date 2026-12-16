# AnomalIA — Supervision intelligente d’infrastructures informatiques

**SMD — Server Machine Dataset est le seul dataset retenu pour le projet et ses prochaines étapes.**
La version est figée dans [config/dataset.json](config/dataset.json), les variables dans
[config/smd_features.json](config/smd_features.json), et la décision dans
[choix_dataset.md](docs_informatifs/choix_dataset.md).

## Livrables et architecture

- **Compte rendu final** : [rapport-final.pdf](docs/rapport/rapport-final.pdf) ([sources LaTeX](docs/rapport/rapport-final.tex))
- **Diapositives de soutenance** : [AnomalIA-soutenance.pdf](docs/presentation/AnomalIA-soutenance.pdf)
- **Fiche de suivi du projet** : [fiche-de-suivi.md](docs/fiche-de-suivi.md)
- **GitDiagram du dépôt** : [docs/gitdiagram.md](docs/gitdiagram.md) · [ouvrir sur gitdiagram.com](https://gitdiagram.com/RayaneRZ24/AnomalIA)
- **Schémas d’architecture et résultats** : [architecture globale](docs/rapport/figures/architecture.pdf), [chaîne de traitement et agent](docs/rapport/figures/pipeline_agent.pdf), [comparaison des détecteurs](docs/rapport/figures/comparaison_detecteurs.pdf)
- **Validation et démonstration** : [validation finale](docs_informatifs/validation_finale.md) et [guide de recette/démo](docs_informatifs/recette_finale.md)

### GitDiagram du dépôt

```mermaid
flowchart TB
    User["Opérateur (Navigateur :3000)"]

    subgraph Offline["Chaîne hors ligne (scripts/ · config/)"]
        Scripts["download_smd · audit_smd · prepare_smd"]
        MonData["data/monitoring-smd (Parquet sans labels)"]
        EvalData["data/evaluation-smd (Labels isolés hors Docker)"]
        EvalScripts["compare_detectors · evaluate_incidents · evaluate_tspulse"]
        Reports["reports/*.json · *.csv"]
        Scripts --> MonData
        Scripts --> EvalData
        MonData --> EvalScripts
        EvalData --> EvalScripts
        EvalScripts --> Reports
    end

    subgraph Docker["Pile Docker Compose (compose.yaml)"]
        UI["frontend/ (Next.js 16 · ECharts · Proxy /api/v1)"]
        API["src/smartops/ (FastAPI · Relecture causale · MAD/PCA/TSPulse)"]
        Agent["Incidents corroborés + Agent LLM (3 outils RO · repli règles)"]
        PG[("PostgreSQL 18 + migrations/ (Alembic · REPEATABLE READ)")]
        UI -->|"REST + SSE"| API
        API --> Agent
        API -->|"SQL"| PG
        MonData -.->|"Montage RO"| API
    end

    LLM["LLM externe optionnel (Ollama / Groq)"]
    CI["CI GitHub Actions (Ruff · TS · Docker · 85 tests Py/PG · 10 E2E)"]

    User --> UI
    Agent -.->|"JSON validé (60 s)"| LLM
    CI -.-> Docker
```

**En bref :** la chaîne hors ligne (`scripts/`, `config/`) prépare SMD en Parquet et isole les labels hors de Docker ; la pile Docker Compose (`compose.yaml`) relie l'interface Next.js (`frontend/`), l'API FastAPI causale avec MAD/PCA/TSPulse, incidents et agent en lecture seule (`src/smartops/`), et PostgreSQL 18 (`migrations/`) ; le LLM reste externe avec repli automatique par règles, et la CI valide l'ensemble du dépôt.

## Données

28 machines, 38 variables par machine : CPU, charge, mémoire, disque et réseau.
708 405 observations d’apprentissage et 708 420 observations de test.
Les valeurs sont normalisées ; les fichiers ne fournissent ni dates absolues,
ni logs système, ni traces distribuées. Les annotations sont réservées à l’évaluation.

```powershell
uv sync --locked
uv run --no-sync python scripts/download_smd.py
uv run --no-sync python scripts/audit_smd.py
uv run --no-sync python scripts/prepare_smd.py
```

`--verify-only` vérifie les 113 fichiers sans accès réseau. Les données sont dans
`data/raw/SMD`, la provenance dans `data/sources/SMD`, les rapports dans `reports/smd_*`.
Les données sont exclues de Git. La licence est dans [third_party/SMD-LICENSE.txt](third_party/SMD-LICENSE.txt).

## Application

Le socle Next.js/React, FastAPI, PostgreSQL et Docker Compose est disponible.
La relecture SMD est intégrée : 28 machines, 38 indicateurs par machine, familles
CPU/mémoire/disque/réseau, cadence de 1 à 60 observations par seconde, pause/reprise/arrêt.
Les courbes et le tableau présentent les valeurs normalisées jusqu’au curseur confirmé.
Le registre préparé est sous `data/monitoring-smd` ; les annotations sont isolées sous
`data/evaluation-smd`, jamais monté dans le backend. La cadence est celle de présentation,
pas une fréquence physique d’origine. Les dates ne sont pas inventées.
Trois méthodes sont disponibles avant lancement : **Par indicateur** (référence robuste),
**Indicateurs combinés** (PCA) et **TSPulse** (préentraîné, poids et profil requis).
Le détecteur choisi analyse les 38 variables et persiste
les alertes et leurs mesures justificatives. Leur précision reste faible :
il sert de référence expérimentale, pas de garantie de panne. Voir
[la référence](docs_informatifs/detection.md) et
[la comparaison PCA](docs_informatifs/comparaison_detecteurs.md).
Le [diagnostic détaillé des erreurs](docs_informatifs/diagnostic_detecteurs.md)
identifie les longues fausses alertes, les variables associées et les incidents
manqués. Le [protocole des prochaines expériences](docs_informatifs/validation_experimentale.md)
précise les limites d’une validation sur un test SMD déjà examiné.
Une [étude de calibration globale et de référence temporelle](docs_informatifs/etude_calibration.md)
compare deux variantes hors ligne avec une règle de choix fixée avant les mesures.
Une [étude de référence protégée](docs_informatifs/etude_reference_protegee.md)
teste ensuite le gel de l’adaptation en présence d’un écart suspect, avec une
référence historique fixe.
L’[intégration TSPulse](docs_informatifs/integration_tspulse.md) ajoute les poids
préentraînés officiels, un scoring causal et la préparation des profils par machine.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up --build -d
```

Interface : <http://localhost:3000>. API : <http://localhost:18000/docs>.
Voir [le guide de démarrage](docs_informatifs/demarrage.md) et
[la recette manuelle et la démonstration](docs_informatifs/recette_finale.md).
Les contrôles réalisés et leurs limites sont dans
[le compte rendu technique](docs_informatifs/validation_finale.md).

## Incidents et agent de diagnostic

Les alertes proches sont regroupées en **incidents** : indicateurs classés, explication,
signature, sévérité et **vérifications recommandées**. Un **agent de diagnostic** peut
examiner un incident avec des outils en lecture seule et proposer des hypothèses. Il
fonctionne avec un fournisseur compatible OpenAI prenant en charge les outils,
à renseigner dans `.env` ; sans modèle, le diagnostic par règles est utilisé.
Sur les 28 machines, MAD passe de 5 297 alertes à 371 incidents corroborés, dont 38 % sont
corrects. L'indicateur principal correspond aux annotations dans 71,6 % des 204 paires
incident/anomalie qui se recouvrent ; ce n'est pas un taux de diagnostic de cause exacte.
Résultats, protocole et
limites : [incidents et diagnostic](docs_informatifs/incidents_diagnostic.md).

## Prochaines étapes

1. Consolider une validation indépendante des résultats exploratoires.
2. Réduire les fausses alertes sans ajuster les seuils sur les annotations de test,
   en particulier les incidents MAD trop longs.
3. Évaluer les réponses de l’agent avec un modèle configuré.

La [conception préliminaire](docs_informatifs/conception_preliminaire.md), la
[conception détaillée](docs_informatifs/conception_detaillee.md) et le
[contrat API](docs_informatifs/contrat_api_v1.md) distinguent le socle des fonctions prévues.

## Technologies

Next.js, React, TypeScript, Tailwind CSS, shadcn/ui, ECharts, TanStack Query ;
FastAPI/Pydantic ; PostgreSQL, SQLAlchemy, Psycopg 3, Alembic et Parquet ;
Docker Compose, pytest, Playwright et GitHub Actions.

Le produit s'appelle **AnomalIA**. Le module Python `smartops`, les variables
`SMARTOPS_*` et les identifiants Docker/PostgreSQL existants restent les identifiants
techniques de compatibilité des installations et des protocoles expérimentaux.

## Qualité et maintenance

L'audit et le suivi des corrections sont dans
[audit_ameliorations.md](docs_informatifs/audit_ameliorations.md).
Les contrôles Ruff, TypeScript et l'audit npm de production précèdent les constructions
Docker dans la CI. Les captures des tests navigateur sont générées sous
`frontend/test-results/`, exclu de Git.

Next.js est verrouillé en version 16.5.1. La prochaine publication coordonnée de
correctifs est annoncée pour le **15 décembre 2026** ; au 9 décembre, ces correctifs
ne sont pas encore publiés ([annonce officielle](https://nextjs.org/blog/upcoming-nextjs-security-release-december-2026)).
