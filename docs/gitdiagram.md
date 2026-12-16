# GitDiagram — Architecture du dépôt AnomalIA

Lien interactif GitDiagram : <https://gitdiagram.com/RayaneRZ24/AnomalIA>

```mermaid
flowchart TB
    User["Opérateur (Navigateur :3000)"]

    subgraph Offline["Chaîne hors ligne (scripts/ · config/)"]
        Scripts["scripts/download_smd.py · audit_smd.py · prepare_smd.py"]
        Config["config/*_protocol.json · smd_features.json"]
        MonData["data/monitoring-smd (Parquet sans labels)"]
        EvalData["data/evaluation-smd (Labels isolés hors Docker)"]
        EvalScripts["scripts/compare_detectors.py · evaluate_incidents.py · evaluate_tspulse.py"]
        Reports["reports/*.json · *.csv"]
        Config --> Scripts
        Scripts --> MonData
        Scripts --> EvalData
        MonData --> EvalScripts
        EvalData --> EvalScripts
        EvalScripts --> Reports
    end

    subgraph Docker["Pile Docker Compose (compose.yaml)"]
        subgraph Front["frontend/ (Next.js 16 · React · ECharts)"]
            UI["src/app/page.tsx · metric-chart · alerts-panel · incidents-panel"]
            Proxy["Proxy interne /api/backend/api/v1"]
            UI --> Proxy
        end

        subgraph Back["src/smartops/ (FastAPI · UID 10001)"]
            API["api.py · replay_api.py (REST & SSE)"]
            Replay["replay.py (Relecture causale · HMAC · REPEATABLE READ)"]
            Detectors["detection.py (MAD) · multivariate.py (PCA) · tspulse.py"]
            Incidents["incidents.py (Regroupement corroboré · règles)"]
            Agent["agent.py · diagnosis_cache.py (3 outils RO · budget 60 s)"]
            API --> Replay
            Replay --> Detectors
            API --> Incidents
            API --> Agent
            Agent --> Incidents
        end

        subgraph DB["Base & Migrations"]
            Migrate["migrations/ (Alembic 0001 → 0006)"]
            PG[("PostgreSQL 18 (runs · alertes · profils)")]
            Migrate --> PG
        end

        Proxy -->|"REST + SSE"| API
        Replay -->|"SQL"| PG
        API -->|"REPEATABLE READ"| PG
        MonData -.->|"Montage RO"| Replay
    end

    LLM["LLM externe optionnel (Ollama / Groq — repli règles)"]
    CI["Qualité & CI (.github/workflows/ci.yml · tests/ · frontend/e2e/)"]
    Docs["Livrables (docs/rapport · docs/presentation · docs/fiche-de-suivi.md)"]

    User --> UI
    Agent -.->|"JSON + 3 outils RO"| LLM
    CI -.->|"85 tests Py/PG + 10 E2E"| Back
    CI -.->|"Typecheck + Audit + E2E"| Front
```

## Explication en bref

1. **Chaîne hors ligne (`scripts/`, `config/`, `reports/`)** : télécharge et vérifie SMD (SHA-256), convertit les séries en Parquet dans `data/monitoring-smd`, et isole physiquement les labels dans `data/evaluation-smd` (jamais montés dans Docker) pour évaluer MAD, PCA, TSPulse et les incidents sans fuite de données.
2. **Interface (`frontend/`)** : console Next.js 16 / ECharts affichant les courbes, alertes et incidents en temps réel via SSE, protégée par un proxy interne restreint à `/api/v1`.
3. **Cœur applicatif (`src/smartops/`)** : API FastAPI exécutant la relecture causale (`replay.py`), les trois détecteurs (`MAD`, `PCA`, `TSPulse`), le regroupement en incidents corroborés (`incidents.py`) et l'agent de diagnostic (`agent.py`) à 3 outils en lecture seule, relié en option à un LLM externe (Ollama/Groq) avec repli automatique par règles.
4. **Stockage & qualité (`migrations/`, `tests/`, `.github/workflows/ci.yml`, `docs/`)** : PostgreSQL 18 gère la persistance et les lectures concurrentes `REPEATABLE READ` ; la CI vérifie automatiquement Ruff, TypeScript, `npm audit`, Docker, 85 tests Python/PG et 10 tests E2E Playwright.
