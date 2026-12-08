# kiro-local-rag

[![CI](https://github.com/k2000vi/kiro-local-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/k2000vi/kiro-local-rag/actions/workflows/ci.yml)
[![Licence PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/licence-PolyForm_Noncommercial_1.0.0-orange)](./LICENSE)

RAG hybride local et conteneurisé pour Kiro v4.0.

Le service indexe des documents locaux (`.md`, `.txt`, `.pdf`) dans PostgreSQL avec pgvector et expose une API compatible OpenAI sur `http://127.0.0.1:11435`. Cette adresse se configure dans le connecteur LM Studio de Kiro v4.0 pour laisser le port Ollama `11434` libre.

## À propos de Kiro

`kiro-local-rag` est un projet communautaire indépendant conçu pour fonctionner avec Kiro v4.0, développé par Renaud Dékode. Ce dépôt ne contient aucun fichier de Kiro et ne modifie pas son code source.

- Télécharger Kiro et consulter ses conditions d'utilisation : https://www.renaud-dekode.fr/c/kiro
- Présentation vidéo de Kiro v4 : https://www.youtube.com/watch?v=68tfSHwHSkk
- Chaîne YouTube de Renaud Dékode : https://www.youtube.com/@RenaudDekode

![Aperçu de kiro-local-rag dans Kiro v4.0](./docs/images/demo-kiro-v4.png)

## Prérequis

- Docker Desktop (Windows ou macOS) ou Docker Engine avec Compose v2 (Linux).
- Sur Mac Apple Silicon : Ollama natif installé et lancé sur macOS pour utiliser l'accélération Metal.

## Installation et branchement dans Kiro v4.0

1. Clonez le dépôt ou téléchargez l'archive ZIP (`git clone https://github.com/k2000vi/kiro-local-rag.git`). Après extraction ZIP sous macOS ou Linux, exécutez `chmod +x installer.sh indexer.sh scripts/detect_host.sh`.
2. Lancez `installer.bat` (Windows) ou `./installer.sh` (macOS/Linux). L'assistant détecte le matériel, génère `.env`, démarre les conteneurs et indexe `donnees/exemple_demarrage/`.
3. Dans les réglages de Kiro v4.0, renseignez `http://127.0.0.1:11435` dans le connecteur LM Studio sans activer de rôle système particulier.
4. Sélectionnez `rag:exemple_demarrage` ou `rag:tous` pour tester. Cinq prompts prêts à importer sont disponibles dans `prompts-kiro/`.

## Corpus et commandes courantes

Ajoutez vos fichiers dans un sous-dossier `donnees/<nom_corpus>/` puis lancez `indexer.bat` (Windows) ou `./indexer.sh` (macOS/Linux) pour exposer le modèle `rag:<nom_corpus>`. Seul `donnees/exemple_demarrage/` est suivi par Git ; les autres sous-dossiers restent locaux via `.gitignore`.

```bash
docker compose exec rag-api kiro-local-rag statut
docker compose down
docker compose up -d
```

## Limites et dépannage

- Les PDF purement scannés (sans couche texte OCR) et les PDF protégés par mot de passe sont ignorés à l'indexation.
- Tous les ports publiés restent limités à `127.0.0.1` (`11435` pour l'API, `5433` pour PostgreSQL) et sont réglables dans `.env`.
- Sous Windows (WSL2), une limite RAM par défaut de Docker Desktop peut imposer un profil plus léger (ajustable dans `%USERPROFILE%\.wslconfig`) et une mise en veille peut bloquer Docker (`wsl --shutdown` puis relance).
- Pour supprimer complètement les conteneurs et les volumes (base et modèles Docker), exécutez `docker compose down -v`.

## Licence

`kiro-local-rag` (Copyright 2026 `k2000vi`) est distribué sous licence [PolyForm Noncommercial 1.0.0](./LICENSE) : usage non commercial uniquement. Kiro v4.0 reste régi par ses propres conditions d'utilisation.
