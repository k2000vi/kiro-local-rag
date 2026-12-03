# Démarrage rapide avec kiro-local-rag

Ce document de démonstration permet de vérifier en quelques secondes que l'indexation locale et la connexion à Kiro v4.0 fonctionnent correctement.

## Architecture locale et ports utilisés

`kiro-local-rag` repose sur trois composants isolés dans Docker et exposés uniquement sur la machine locale (`127.0.0.1`) :

- API RAG compatible OpenAI : `http://127.0.0.1:11435` (à renseigner dans le connecteur LM Studio de Kiro v4.0).
- Base vectorielle PostgreSQL 16 avec pgvector : `127.0.0.1:5433` (port dédié pour éviter tout conflit avec un PostgreSQL local sur `5432`).
- Moteur Ollama : soit votre serveur Ollama déjà installé sur le poste (`http://host.docker.internal:11434`), soit un conteneur Ollama privé sur le réseau interne Docker sans publier le port `11434` sur l'hôte.

Le slot Ollama natif de Kiro sur `http://127.0.0.1:11434` reste donc entièrement libre et utilisable en parallèle.

## Modèles virtuels exposés dans Kiro v4.0

Une fois `http://127.0.0.1:11435` configuré dans Kiro v4.0, les corpus indexés apparaissent automatiquement dans le sélecteur de modèles :

- `rag:exemple_demarrage` : recherche ciblée uniquement sur ce corpus de démonstration.
- `rag:<nom_du_dossier>` : recherche ciblée sur chacun de vos propres dossiers déposés dans `donnees/`.
- `rag:tous` : recherche transversale sur l'ensemble des corpus indexés simultanément.

## Indexation incrémentale SHA-256

Chaque fichier `.md`, `.txt` ou `.pdf` fait l'objet d'une empreinte SHA-256 calculée sur son contenu brut avant toute vectorisation :

1. Si le fichier n'a pas changé depuis la dernière exécution de `indexer.bat` ou `./indexer.sh`, il est ignoré instantanément sans solliciter Ollama.
2. Si le fichier a été modifié, ses anciens extraits sont remplacés atomiquement dans PostgreSQL.
3. Si le fichier a été supprimé du dossier, ses extraits sont purgés de la base pour éviter les citations obsolètes.
