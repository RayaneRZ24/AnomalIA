# Compte rendu de validation technique

Date : 30 novembre 2026. Base du travail : `main` à `c6546fd`, puis corrections
locales décrites ci-dessous. Ce document distingue les essais techniques des mesures
scientifiques et de la recette que le binôme doit encore effectuer.

## Contrôles réalisés

| Contrôle | Résultat | Portée |
|---|---|---|
| Suite Python hors poids réels TSPulse | 51 tests réussis, 1 test modèle exclu | API, PostgreSQL réel avec schémas isolés, relecture, causalité, détecteurs, incidents, agent |
| Incidents après correction du cache | 17 tests réussis | Changement de preuves à état identique et nouvelle tentative après panne du modèle |
| Validation des limites du texte | 16 tests sans intégration réussis | Le rappel « sans journaux ni processus observés » est imposé même si le modèle l'oublie |
| TypeScript et compilation Next.js | Réussite | Compilation locale de production |
| Images Docker backend et frontend | Constructions réussies, séquentiellement | Dépendances verrouillées, Python Linux 3.13 et serveur Next.js autonome |
| Playwright avec Edge, un seul worker | 9 tests réussis, 1 essai réel TSPulse non activé | Réussite avec les serveurs locaux, puis avec les images Docker finales (45,3 s) ; SMD préparé et cas simulés explicitement |
| Diagnostic lent derrière le relais | HTTP 200 après au moins 9 s | Serveur amont simulé ; régression du délai de 8 s, aucune mesure de qualité LLM |
| Modèle local sur GPU | Repli par règles, HTTP 200, 50,39 s | Appel de l'API sur un incident SMD enregistré ; le modèle n'a pas répondu dans le délai |
| Modèle local sur CPU | Mode `agent`, `llama3.2:3b`, 57,3 s | Un seul incident de machine-1-1, outil `lire_mesures` effectivement appelé |

Les tests navigateur couvrent lecture/pause/reprise/arrêt, accès aux mesures borné au
curseur, filtrage des composants et incidents, vérifications, diagnostic par règles,
retour au graphique, petite largeur, registre vide, panne du service incidents,
constitution du contexte TSPulse simulée et réponse de transport lente.

Le démarrage final confirme PostgreSQL, backend et frontend sains, et la migration
terminée avec le code 0. L'application Docker est disponible sur
<http://localhost:3000>, sans lecture laissée active par les essais. Ollama est arrêté.
Le diagnostic par règles reste le mode configuré par défaut ; le modèle CPU n'a pas
été activé durablement dans `.env`.

Les essais CPU utilisent uniquement les 300 premières observations d'une machine,
avec la référence d'apprentissage habituelle. Aucun seuil n'a été réglé, aucun nouveau
benchmark sur les 28 machines n'a été lancé, aucune annotation n'a été donnée au modèle.
Le diagnostic CPU teste le moteur de production et ses outils ; le parcours navigateur
complet a été exécuté en mode règles. Aucun succès LLM dans le navigateur n'est revendiqué.

## Corrections apportées

- Le diagnostic partage un budget de 60 s entre les étapes. Le délai par appel est
  validé dans la configuration et transmis à Docker. Le relais attend 75 s, le navigateur 90 s.
- Les sorties sont limitées à 768 jetons. Les réponses mal formées, délais et erreurs
  réseau produisent un repli explicite par règles.
- Le cache prend en compte toutes les preuves de l'incident, et non seulement sa fin,
  son statut et son nombre d'alertes. Un échec temporaire du modèle n'est pas mis en cache.
- L'interface cesse d'afficher un ancien diagnostic quand les preuves changent ou
  quand une autre lecture est sélectionnée.
- Les erreurs du service incidents deviennent visibles dans la bannière.
- La réponse affiche toujours une limite factuelle : mesures normalisées, absence
  de journaux et de processus observés, hypothèses à confirmer.
- Les parcours navigateur utilisent un seul worker, car ils partagent l'application.
  Les cas simulés existants fournissent désormais une réponse incidents explicite.
- La construction Docker limite les téléchargements à deux et augmente leurs délais.
  Le paquet CPU Linux CPython 3.13 de PyTorch utilise l'autre adresse officielle,
  avec la même version et la même empreinte SHA-256 du fichier verrouillé.

## Essais de modèle local et ressources

Le modèle était déjà installé ; aucun poids LLM supplémentaire n'a été téléchargé.
Le chargement GPU a demandé environ 56 s et l'appel suivant a encore dépassé 50 s.
Cela ne permet pas d'identifier à lui seul la cause matérielle ou logicielle du délai.
Le repli par règles a correctement préservé une réponse HTTP utilisable.

L'essai CPU isolé a réussi après arrêt de Docker et des services temporaires, avec
plus de 5 Go de mémoire libre observés pendant l'essai. Le résultat est conservé dans
[le rapport CPU](../reports/diagnostic_llm_cpu_local.json). L'essai GPU et son repli sont
dans [le rapport de l'API](../reports/diagnostic_llm_local.json).

La réponse CPU propose une surcharge de processus avec confiance faible. Elle reste
peu détaillée et ne démontre aucune cause. Son champ de limites était insuffisant :
le rappel factuel obligatoire a donc été ajouté au validateur et vérifié séparément.
Une seule réponse valide, proche du budget maximal, ne permet pas de conclure à une
bonne qualité diagnostique ni à un délai fiable. Les niveaux de confiance sont
qualitatifs, pas des probabilités calibrées.

Une construction Docker a fait descendre la mémoire libre sous 0,5 Go ; les processus
temporaires ont été arrêtés et Docker Desktop redémarré après récupération de plus
de 6 Go libres. Ne pas cumuler construction, étude globale, TSPulse et Ollama sur ce poste.

## Ce que le binôme doit encore valider

Effectuer et cocher [la recette manuelle](recette_finale.md), préparer les captures et
répéter le déroulé de cinq minutes. Vérifier les exigences exactes de l'enseignant
concernant rapport, soutenance et hébergement : les tests locaux ne valident pas ces livrables.

Le prototype rejoue SMD, ne surveille pas une infrastructure en direct et ne dispose
pas de journaux. Les recommandations ne sont pas exécutées automatiquement. Les
résultats de détection restent ceux des études exploratoires déjà publiées ; la
réussite des tests logiciels ne les améliore pas et ne mesure pas la qualité du LLM.

## Maintenance de l'audit — 9 décembre 2026

La série de maintenance complète l'état historique ci-dessus. Le détail des points
traités est dans [le suivi de l'audit](audit_ameliorations.md).

- Suite Python hors poids réels TSPulse : **85 tests réussis, 1 exclu**, PostgreSQL compris.
- Playwright sur les images Docker finales : **10 réussis, 1 essai réel TSPulse non activé** (34,8 s).
- Ruff (règles E4/E7/E9/F), TypeScript, compilation locale et constructions Docker : réussite.
- Next.js : **16.5.1** ; audit npm des dépendances de production : **0 vulnérabilité connue** au contrôle.
- Vérification Linux réelle : cache de profils inscriptible par UID 10001, poids en lecture seule.
- Lectures concurrentes et cohérence du curseur/preuves vérifiées avec PostgreSQL pendant
  un calcul simulé bloqué ; clé de pagination persistante et migration d'index réversible testées.
- Les captures automatiques et traces sont désormais sous `frontend/test-results/` ;
  les captures et rapports LLM de novembre conservés sous `reports/` restent des archives.

Aucun modèle réel ni benchmark global n'a été relancé pour cette maintenance. La qualité
des détecteurs et des hypothèses LLM reste soumise aux limites expérimentales précédentes.
Les correctifs coordonnés Next.js annoncés pour le 15 décembre ne sont pas encore publiés
au 9 décembre et devront faire l'objet d'une nouvelle mise à jour et validation.
