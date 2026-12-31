# Importer la compatibilité depuis un fichier
last-checked: 2026-12-31

Téléversez un fichier CSV pour déclarer en une seule fois avec quoi de nombreux produits sont compatibles.

## Comment cela fonctionne
- **Vérifier le fichier** : le fichier est lu et chaque ligne est associée à l'un de vos produits par son SKU et aux articles de l'arbre de compatibilité. Rien n'atteint encore vos produits.
- La vérification s'exécute en arrière-plan : rechargez la page pour voir le rapport.
- Lire le rapport : il liste les lignes refusées par le fichier, les lignes à revoir et les produits que l'application modifierait ou ignorerait.
- **Appliquer le fichier** : c'est seulement alors que la compatibilité des produits est écrite. Un produit avec une ligne à revoir est ignoré en entier.

## Bon à savoir
- Remplacer remplace la compatibilité de chaque produit du fichier ; Ajouter conserve l'existant et ajoute les nouvelles lignes.
- Un gros fichier est appliqué en arrière-plan : rechargez la page pour voir le résultat.
- Un fichier ne peut être appliqué qu'une seule fois.
