# Validation des prochaines expériences

## État des données au 12 novembre 2026

SMD reste le seul dataset retenu. Les séries de test des 28 machines ont déjà
servi à la comparaison MAD/PCA et au diagnostic d’erreurs. Aucun sous-ensemble
de ces tests ne peut désormais être présenté comme un test final jamais consulté.
Un nouveau découpage ne supprime pas cette exposition préalable.

Le train publié n’a pas de labels d’anomalie. On ne peut donc pas fabriquer un
jeu de validation annoté en considérant tous ses points comme certainement normaux.
Des anomalies injectées peuvent vérifier un comportement, mais elles ne remplacent
pas une validation sur des incidents réels.

## Séparation à fixer avant de développer un nouveau candidat

Pour une prochaine étude interne SMD, enregistrer dans un nouveau protocole :

1. Une liste de machines de développement pour construire le candidat.
2. Une liste distincte de machines de validation pour choisir les paramètres parmi
   un petit nombre de variantes déclaré avant les mesures.
3. Une liste distincte de machines de confirmation interne, non utilisée pour
   régler ces nouvelles variantes. Après cette confirmation, ne pas modifier le
   candidat et republier le même score comme une nouvelle confirmation.

Les listes doivent être déterminées de façon reproductible sans utiliser les
scores du diagnostic, avec les mêmes rôles pour les méthodes comparées. Cette
séparation évite de régler et de comparer une variante sur les mêmes machines.
Elle reste **une confirmation interne sur des données déjà examinées**, pas une
preuve indépendante de généralisation. La première étude suivant le diagnostic
fixe les listes et les paramètres dans [le protocole de calibration](../config/calibration_study_protocol.json) :
14 machines de développement, 7 de validation, 7 de confirmation interne et un
rappel minimal de 50 %. Voir [l’étude](etude_calibration.md) pour les règles
exactes et les limites de cette séparation.

## Référence et causalité

Pour chaque machine, préserver l’ordre temporel du train : première partie pour
l’apprentissage, dernière partie pour la calibration des seuils. La référence
actuelle utilise 80 % / 20 % ; un autre découpage doit appartenir au nouveau
protocole. Les labels de test restent exclus du calcul des profils et des scores.

Les décisions sur le test ne peuvent utiliser que les observations déjà lues.
Les fenêtres temporelles et éventuelles mises à jour de référence doivent être
causales, avec une politique de mise à jour explicitée avant l’évaluation.
Les données annotées normales du test ne constituent pas une nouvelle référence.

## Critères à préenregistrer

- Versions des méthodes, paramètres, listes de machines et empreintes des sources.
- Objectif de sélection et rappel minimal, choisis avant de mesurer les variantes.
- Précision, rappel, F1, taux de points normaux signalés à tort, résultats micro
  et par machine ; aucune correction des prédictions à partir des labels.
- Segments entièrement manqués, couverture et alertes déjà actives avant incident.
- Nombre d’objets et durée des alertes, en distinguant les recouvrements.
- Règle d’arrêt des essais : pas de réglage répété sur la confirmation interne.

Une validation indépendante exige ultérieurement des observations réellement
nouvelles et annotées sans être choisies d’après les résultats des candidats.
Ce document n’introduit aucun autre dataset dans le projet. En restant uniquement
sur les données SMD déjà examinées, les conclusions resteront explicitement
exploratoires.
