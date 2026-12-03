# Dossier des corpus locaux

Chaque sous-dossier placé directement dans `donnees/` devient automatiquement un corpus interrogeable dans Kiro v4.0.

## Exemple d'organisation

```text
donnees/
  exemple_demarrage/     -> accessible dans Kiro sous le nom rag:exemple_demarrage
  mes_procedures/        -> accessible dans Kiro sous le nom rag:mes_procedures
  documentation_projet/  -> accessible dans Kiro sous le nom rag:documentation_projet
```

Le modèle virtuel `rag:tous` interroge simultanément l'ensemble des corpus indexés.

## Formats pris en charge

- Markdown (`.md`, `.markdown`) : découpage par titres (`#` à `######`) avec conservation du numéro de ligne et des blocs de code.
- Texte brut (`.txt`) : découpage par paragraphes.
- PDF (`.pdf`) : extraction page par page avec conservation du numéro de page dans les citations (les PDF purement scannés sans couche texte sont ignorés).

## Indexation et mise à jour

Après avoir ajouté, modifié ou supprimé des fichiers :

- Windows : double-cliquez sur `indexer.bat` (ou lancez `indexer.bat` dans un terminal).
- macOS / Linux : lancez `./indexer.sh`.

Seuls les fichiers nouveaux ou modifiés (empreinte SHA-256) sont révectorisés ; les fichiers supprimés du disque sont retirés de la base.

## Confidentialité

Par défaut, `.gitignore` ignore tous les sous-dossiers ajoutés dans `donnees/` afin d'éviter toute publication accidentelle de vos documents personnels. Seul `donnees/exemple_demarrage/` est suivi dans le dépôt.
