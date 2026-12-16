# Fiche de suivi du projet — AnomalIA

- **Module** : Développement et déploiement d'applications intelligentes (A. Larhlimi)
- **Projet** : AnomalIA — Agent de supervision intelligente d'infrastructures serveurs
- **Équipe (binôme)** : Ahmed Rayane Ramzi (`@RayaneRZ24`) & Othmane Moussawi (`@OthmaneW`)
- **Dépôt GitHub** : <https://github.com/RayaneRZ24/AnomalIA>
- **Version de référence** : tag `v1.0` / branche `main`

---

## Tableau de suivi par jalon (L1, L2, L3)

| Jalon / Semaine | Livrable attendu et état | Écarts et blocages rencontrés (et résolutions) | Contribution par membre (alignée sur les commits GitHub) |
| :--- | :--- | :--- | :--- |
| **L1 — Cadrage et squelette qui tourne** *(21/10 – 11/11)* | **Livré et vérifié** : conception préliminaire, audit complet SMD (113 fichiers, SHA-256), socle Next.js / FastAPI / PostgreSQL / Docker Compose, relecture causale, premiers détecteurs MAD/PCA, durcissement worker/proxy et CI Docker. | **Écart** : abandon du jeu de données e-commerce initial dès le cadrage au profit exclusif de **SMD** (28 machines, 38 variables serveurs, sans labels dans le backend).<br>**Blocages** : risques de coupure de lecture sur erreur de consultation et d'abus d'API → bornes strictes (`offset`, `Last-Event-ID`), proxy restreint et conteneur non-root (`UID 10001`). | **`@RayaneRZ24`** (`79f6411`, `9fdd213`, `b9d93ca`) : audit SMD, conception préliminaire, socle applicatif et UI, intégration SMD, détecteurs MAD/PCA et navigation des alertes.<br>**`@OthmaneW`** (`d644674` → `6627e91`, 6 commits) : résilience worker et journalisation, bornage API, restriction du proxy Next.js, backend non-root, CI Docker anti-doublons et tests de robustesse. |
| **L2 — MVP mesuré** *(15/11 – 06/12)* | **Livré et mesuré** : intégration du modèle préentraîné **TSPulse** (causal CPU) + pilote 3 machines (PCA 55,88 % F1 > MAD 30,49 % > TSPulse 26,30 %) ; évaluation 28 machines (MAD vs PCA) + études hors ligne ; regroupement en **incidents corroborés** (-93 % volume, 37,7 % corrects, 71,6 % HitRate@1) ; **agent de diagnostic LLM** (3 outils en lecture seule, Groq/Ollama, repli règles) ; interface incidents & E2E Playwright. | **Écarts** : ajout de TSPulse en méthode optionnelle (sans remplacer MAD par défaut) ; 2 variantes hors ligne (calibration globale, référence protégée EWMA) non promues car échec sur le jeu de confirmation interne.<br>**Blocages** : (1) pression mémoire RAM (< 500 Mo) en cumulant Docker + PyTorch CPU + Ollama → lots TSPulse à 16 canaux, `SMARTOPS_TORCH_THREADS=1`, cache profils ; (2) timeout proxy Next.js à 8 s coupant l'agent → porté à 120 s ; (3) modèle Groq retiré → remplacé par `openai/gpt-oss-120b`. | **`@RayaneRZ24`** (`73b92e9`, `6f0eae9`) : intégration causale TSPulse, évaluation 28 machines et pilote 3 machines, diagnostic des erreurs et études exploratoires hors ligne, fusion avec la robustesse.<br>**`@OthmaneW`** (`0bcca05` → `1eea7f0`, 13 commits) : regroupement en incidents, explications et vérifications, routes API et panneau UI incidents, agent de diagnostic LLM (3 outils + Groq + repli règles), évaluation 28 machines des incidents et réparation des tests E2E Playwright. |
| **L3 — Version déployée, évaluée et soutenue** *(09/12 – 16/12)* | **Livré et validé en CI** : audit complet traité en 8 commits thématiques (`REPEATABLE READ`, curseurs HMAC, index 0006, Next.js 16.5.1, 85 tests Python/PG + 10 E2E Playwright, CI verte) ; rapport LaTeX final ([rapport-final.pdf](rapport/rapport-final.pdf)), diapositives ([AnomalIA-soutenance.pdf](presentation/AnomalIA-soutenance.pdf)) et README à jour. | **Écart** : renommage visible en **AnomalIA** tout en conservant `smartops` / `SMARTOPS_*` en interne pour la compatibilité des migrations et protocoles.<br>**Blocages** : verrou global bloquant les lectures UI pendant un calcul lourd → isolation par transactions PostgreSQL `REPEATABLE READ` ; absence de rappel « sans journaux » sur certains petits modèles CPU → règle imposée dans le validateur `agent.py`.<br>**Reste avant soutenance** : recette manuelle finale en direct sur `docker compose up` et préparation des questions individuelles. | **`@OthmaneW`** (`a46f4c2`) : audit initial et documentation des pistes d'amélioration (`audit_ameliorations.md`), co-rédaction du rapport (sections 1, 5, 7, 8, 9, 10, annexes) et préparation soutenance.<br>**`@RayaneRZ24`** (`66983db` → `2fce70a`, `346c245`, `d5358d2`) : 8 commits d'audit (agent/cache FIFO, concurrence `REPEATABLE READ`, HMAC, Docker/migrations, UI AnomalIA, Next.js 16.5.1, E2E incidents, CI complète), co-rédaction et compilation LaTeX du rapport, dépôt des slides et mise à jour du README. |

---

## Récapitulatif des contributions (répartition 50 % / 50 %)

| Membre | Compte GitHub | Commits sur `main` | Domaines principaux |
| :--- | :--- | :---: | :--- |
| **Ahmed Rayane Ramzi** | `@RayaneRZ24` | 18 | Cadrage/SMD, socle initial, MAD & PCA, intégration TSPulse et pilote, concurrence `REPEATABLE READ` / HMAC, durcissement Docker/CI, mise à jour Next.js, compilation du rapport et livrables finaux |
| **Othmane Moussawi** | `@OthmaneW` | 20 | Résilience worker/proxy et conteneur non-root, regroupement en incidents, explications et vérifications, agent de diagnostic LLM (3 outils, Groq/Ollama), évaluation 28 machines des incidents, tests E2E Playwright et audit initial |

*Total : 38 commits (hors présent fichier), avec revues croisées et intégration continue verte (`pytest` + PostgreSQL 18 + Ruff + TypeScript + `npm audit` + Docker + Playwright).*
