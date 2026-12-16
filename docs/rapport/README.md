# Gabarit du rapport final du PFA

Module « Développement et déploiement d'applications intelligentes ».

## Contenu

| Fichier | Rôle |
|---|---|
| `rapport-final.tex` | Gabarit à remplir (page de titre, 10 sections, références, 3 annexes, liste de vérification, photo de l'équipe en dernière page) |
| `figures/` | Logo, photo de l'équipe, schéma d'architecture et captures d'écran (voir `figures/LISEZ-MOI.txt`) |
| `rapport-final.pdf` | Aperçu du gabarit vide, consignes visibles |

## Compiler

- **Overleaf** : Nouveau projet, Importer un projet, choisir ce fichier zip. Compilateur : pdfLaTeX.
- **Sur votre poste** : `pdflatex rapport-final.tex`, deux fois (les renvois et le compteur de champs se mettent à jour à la deuxième passe).

## Remplir

1. Renseignez les **paramètres du projet** en tête du fichier (établissement, titre, titre court, numéro d'équipe, date, dépôt, tag).
2. Déposez le **logo** dans `figures/logo.png` (ou `.jpg`, `.jpeg`, `.pdf`). Il apparaît sur la page de titre et dans l'en-tête. Sans fichier, un cadre « LOGO » s'affiche.
3. Remplacez chaque champ rouge `\aremplir{...}` par votre texte. Le nombre de champs restants s'affiche dans la page de vérification (fin du document) et dans le journal de compilation.
4. Déposez votre schéma dans `figures/architecture.png` (ou `.pdf`) : il remplace automatiquement le squelette de la figure 1. Même principe pour `capture-interface.png`, `capture-1.png`, `capture-2.png`.
5. Déposez la **photo de l'équipe** dans `figures/photo-equipe.jpg` (ou `.jpeg`, `.png`), format paysage de préférence. Elle occupe la dernière page, avec les noms de gauche à droite. Chaque membre doit avoir donné son accord.

## Produire la version rendue

Décommentez la ligne `\consignesfalse` en tête du fichier, puis compilez deux fois. Les encadrés « Consigne », l'encadré « À lire avant de commencer » et la liste de vérification disparaissent. La photo de l'équipe reste en dernière page.

## Remarques

- **Longueur : 20 pages au maximum hors annexes**, page de titre non comptée. Concrètement, le numéro de page des Références ne dépasse pas 20 dans la version rendue. La page de vérification affiche ce nombre, et le journal de compilation avertit en cas de dépassement. La page de la photo n'entre pas dans le décompte.
- La limite se règle à un seul endroit : `\newcommand{\PagesMax}{20}`.
- Le français de `babel` est utilisé s'il est installé ; sinon, les noms (Table des matières, Tableau, Références, Annexe) sont fixés à la main.
- Les commandes de l'annexe A sont écrites pour PowerShell.
