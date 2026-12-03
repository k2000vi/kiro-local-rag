# kiro-local-rag

RAG hybride 100 % local, conteneurisé et prêt à l'emploi pour Kiro v4.0.

## Ce que fait le projet

`kiro-local-rag` indexe vos dossiers de documents locaux dans PostgreSQL (pgvector) et expose une API compatible OpenAI sur `http://127.0.0.1:11435`. Elle se branche directement dans Kiro v4.0 via le connecteur LM Studio, sans modifier Kiro et sans toucher au port Ollama `11434`.

Chaque sous-dossier placé dans `donnees/<nom_corpus>/` devient un modèle interrogeable dans Kiro (`rag:<nom_corpus>`), en complément d'une recherche transversale (`rag:tous`).

## Prérequis

- Docker (Docker Desktop sur Windows/macOS ou Docker Engine + Compose sur Linux).
- Aucune installation locale de Python, `uv` ou `make` n'est requise.

## Statut

Dépôt initialisé. Les services Docker, l'API RAG, l'assistant de détection matérielle et le guide Kiro v4.0 seront ajoutés dans les prochaines étapes.

## Licence

Distribué sous licence [MIT](./LICENSE).
