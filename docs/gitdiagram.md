# GitDiagram — Architecture du dépôt AnomalIA

Lien interactif GitDiagram : <https://gitdiagram.com/RayaneRZ24/AnomalIA>

![GitDiagram du dépôt AnomalIA](rapport/figures/gitdiagram.png)

## Explication en bref

1. **Chaîne hors ligne (`scripts/`, `config/`, `reports/`)** : télécharge et vérifie SMD (SHA-256), convertit les séries en Parquet dans `data/monitoring-smd`, et isole physiquement les labels dans `data/evaluation-smd` (jamais montés dans Docker) pour évaluer MAD, PCA, TSPulse et les incidents sans fuite de données.
2. **Interface (`frontend/`)** : console Next.js 16 / ECharts affichant les courbes, alertes et incidents en temps réel via SSE, protégée par un proxy interne restreint à `/api/v1`.
3. **Cœur applicatif (`src/smartops/`)** : API FastAPI exécutant la relecture causale (`replay.py`), les trois détecteurs (`MAD`, `PCA`, `TSPulse`), le regroupement en incidents corroborés (`incidents.py`) et l'agent de diagnostic (`agent.py`) à 3 outils en lecture seule, relié en option à un LLM externe (Ollama/Groq) avec repli automatique par règles.
4. **Stockage & qualité (`migrations/`, `tests/`, `.github/workflows/ci.yml`, `docs/`)** : PostgreSQL 18 gère la persistance et les lectures concurrentes `REPEATABLE READ` ; la CI vérifie automatiquement Ruff, TypeScript, `npm audit`, Docker, 85 tests Python/PG et 10 tests E2E Playwright.
