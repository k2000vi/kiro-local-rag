# Dossier des corpus locaux

Chaque sous-dossier placé dans `donnees/` devient un modèle `rag:<nom_du_dossier>` dans Kiro v4.0, avec `rag:tous` pour interroger l'ensemble.

- Formats acceptés : `.md`, `.markdown`, `.txt` et `.pdf` contenant du texte extractible.
- Mise à jour : lancez `indexer.bat` (Windows) ou `./indexer.sh` (macOS/Linux) après ajout, modification ou suppression de fichiers.
- Confidentialité : `.gitignore` ignore tous les sous-dossiers ajoutés dans `donnees/` hors `exemple_demarrage/`.
