# Audit technique — Suivi des améliorations AnomalIA

État au **9 décembre 2026**, après comparaison avec le code, corrections et tests.
Les résultats expérimentaux SMD et les paramètres des détecteurs restent ceux des
études publiées ; cette maintenance ne constitue pas une nouvelle évaluation ML.

## Agent de diagnostic

- [x] Ne pas conserver un repli temporaire vers les règles lorsqu'un LLM est configuré.
- [x] Remplacer la vidange complète du cache par une éviction FIFO à capacité fixe (256).
  Le cache protège ses accès concurrents ; les appels réseau sont réalisés hors verrou.
- [x] Aligner les délais : budget agent partagé de 60 s, proxy 120 s, navigateur 150 s.
  Les attentes de quota et les nouvelles tentatives consomment le même budget.
- [x] Vérifier les arguments des outils. Une valeur `null`, une liste, un JSON invalide
  ou une fenêtre non numérique produit une erreur explicite que le modèle peut corriger.
- [x] Extraire le dernier objet de diagnostic JSON valide, même après des accolades
  de raisonnement, et valider la structure des hypothèses et vérifications.
- [x] Transmettre le seuil global TSPulse avec la définition du score et l'échelle
  d'erreur, sans le confondre avec un seuil MAD par indicateur.
- [x] Toujours afficher les limites liées aux mesures normalisées et à l'absence de journaux.

Code : `agent.py`, `diagnosis_cache.py`, `replay_api.py`, `replay.py`.
Tests : `test_agent_parsing.py`, `test_agent_client.py`, `test_incidents.py`, `test_tspulse.py`.

## Relecture, concurrence et PostgreSQL

- [x] Libérer les lecteurs du verrou global du worker. Les lectures utilisent des
  transactions PostgreSQL `REPEATABLE READ` en lecture seule : curseur et preuves
  proviennent du même état validé. Les commandes et calculs restent sérialisés.
- [x] Protéger la sélection du cache de télémétrie contre un changement concurrent de machine.
- [x] Ajouter les index `(run_id, detected_index)` et `(run_id, status)` par la migration `0006`.
- [x] Permettre une clé `CURSOR_SIGNING_KEY` persistante, secrète et validée (32 caractères minimum).
  Sans configuration, la clé reste éphémère ; les curseurs antérieurs expirent alors au redémarrage.

Tests PostgreSQL : lectures disponibles pendant un calcul bloqué, instantané stable
malgré une mise à jour concurrente, pagination après redémarrage, migration réversible.
Ils sont regroupés dans `tests/test_replay_concurrency.py` et ne chargent aucun modèle.

## Déploiement Docker et TSPulse

- [x] Déclarer `build: .` sur `migrate`, pour construire l'image partagée sur une installation neuve.
- [x] Monter les poids TSPulse en lecture seule.
- [x] Séparer les profils générés dans un volume nommé inscriptible par UID 10001.
  Le test Linux a confirmé l'écriture sous cet UID et la lecture seule des poids.
- [x] Réutiliser les profils préparés près des poids sans recalibration ni modification.
  `SMARTOPS_TSPULSE_PROFILES_DIR` permet de choisir le cache de profils générés.
- [x] Conserver les téléchargements et constructions séquentiels dans les consignes,
  avec les délais réseau adaptés et le miroir npm facultatif du binôme.

## Interface, tests et CI

- [x] Afficher les erreurs de récupération des incidents dans la bannière.
- [x] Masquer un diagnostic devenu périmé lorsque les preuves ou la lecture changent.
- [x] Tester les filtres d'incidents, les vérifications, le diagnostic et le focus graphique.
- [x] Tester une réponse incidents sans `items` et une panne du service.
- [x] Écrire les captures et traces sous `frontend/test-results/`, ignoré par Git.
- [x] Centraliser la fixture PostgreSQL dans `tests/conftest.py`.
- [x] Vérifier Ruff, TypeScript et l'audit npm de production avant les constructions Docker en CI.
- [x] Retirer le composant `latency-chart` inutilisé et la dépendance `cn` après
  remplacement de son import dans `button.tsx` par l'utilitaire local `@/lib/utils`.
- [x] Actualiser le README (trois méthodes), les huit étapes par tentative et les guides.

### Correction d'une recommandation initiale

**Conserver `httpx2`** : Starlette 1.9 utilise `httpx2` pour `TestClient` et marque
l'ancien `httpx` comme obsolète pour cet usage. Le remplacement proposé dans l'audit
initial ne correspondait pas aux dépendances réellement installées.

## Sécurité des dépendances

- [x] Mettre Next.js à jour vers **16.5.1**, stable disponible au 9 décembre.
  L'audit npm des dépendances de production ne signale aucune vulnérabilité connue
  lors du contrôle local ; il ne garantit pas l'absence de défaut inconnu.
- [ ] Appliquer et tester les correctifs coordonnés annoncés pour le **15 décembre 2026**
  lorsqu'ils seront publiés. Ils ne sont pas encore disponibles au 9 décembre.
  [Annonce officielle Next.js](https://nextjs.org/blog/upcoming-nextjs-security-release-december-2026).

## Vérification

Les commandes reproductibles sont dans `docs_informatifs/demarrage.md` et
`docs_informatifs/recette_finale.md`. Les tests PostgreSQL utilisent uniquement des
schémas temporaires isolés via `TEST_DATABASE_URL`. Les essais du modèle réel sont
séparés des contrôles logiciels ; aucune étude complète sur 28 machines n'est nécessaire
pour vérifier ces changements.
