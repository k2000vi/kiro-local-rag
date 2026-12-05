# kiro-local-rag

[![CI](https://github.com/k2000vi/kiro-local-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/k2000vi/kiro-local-rag/actions/workflows/ci.yml)
[![Licence PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/licence-PolyForm_Noncommercial_1.0.0-orange)](./LICENSE)

RAG hybride local et conteneurisé pour Kiro v4.0.

Le projet indexe des dossiers de documents locaux (`.md`, `.txt`, `.pdf`) dans PostgreSQL avec pgvector et expose une API compatible OpenAI sur `http://127.0.0.1:11435`. Cette adresse se configure dans le connecteur LM Studio de Kiro v4.0, sans modifier Kiro et sans occuper le port Ollama `11434`.

## À propos de Kiro

`kiro-local-rag` est un projet communautaire indépendant conçu pour fonctionner avec Kiro v4.0, développé par Renaud Dékode. Ce dépôt ne contient aucun fichier de Kiro et ne modifie pas son code source.

- Télécharger Kiro et consulter ses conditions d'utilisation : https://www.renaud-dekode.fr/c/kiro
- Présentation vidéo de Kiro v4 : https://www.youtube.com/watch?v=68tfSHwHSkk
- Chaîne YouTube de Renaud Dékode : https://www.youtube.com/@RenaudDekode

![Aperçu de kiro-local-rag dans Kiro v4.0 avec ouverture directe d'une source Markdown surlignée](./docs/images/demo-kiro-v4.png)

## Fonctionnement

- Tout tourne dans Docker : pas besoin d'installer Python, `uv` ou `make` sur le poste.
- Un assistant détecte le matériel (CPU, RAM, GPU NVIDIA ou Apple Silicon) ainsi qu'un éventuel serveur Ollama déjà lancé, puis génère un fichier `.env` adapté avec un mot de passe PostgreSQL aléatoire.
- La recherche combine vecteurs `bge-m3` (1024 dimensions, index HNSW) et plein texte français sans accents via fusion RRF, avec reranking optionnel sur GPU ou Apple Silicon.
- Chaque dossier `donnees/<nom_corpus>/` apparaît dans Kiro comme modèle `rag:<nom_corpus>`, avec `rag:tous` pour interroger l'ensemble des corpus.
- Les citations affichées sous `Sources consultées` sont cliquables : elles ouvrent directement le document local dans le navigateur (Markdown mis en page avec la section surlignée, ou PDF ouvert à la bonne page).
- L'indexation est incrémentale (empreinte SHA-256) : seuls les fichiers ajoutés ou modifiés sont traités, et les fichiers supprimés sont retirés de la base.
- Tous les ports publiés restent limités à `127.0.0.1`.

## Prérequis

- Docker Desktop (Windows / macOS) ou Docker Engine avec Compose v2 (Linux).
- Optionnel (recommandé sur Mac Apple Silicon) : Ollama déjà installé sur le poste. L'assistant le détecte automatiquement pour utiliser l'accélération Metal ou GPU et réutiliser vos modèles existants.

## Démarrage rapide

Pour un guide détaillé étape par étape (installation de Docker, exemples d'écran, usage quotidien), voir [docs/tutoriel-debutant.md](./docs/tutoriel-debutant.md).

### 1. Récupérer le projet

Téléchargez l'archive depuis GitHub (`Code` puis `Download ZIP`) et décompressez-la, ou clonez le dépôt :

```bash
git clone https://github.com/k2000vi/kiro-local-rag.git
cd kiro-local-rag
```

### 2. Lancer l'assistant d'installation

- Windows : double-cliquez sur `installer.bat` (ou lancez `installer.bat` dans un terminal).
- macOS / Linux : lancez `./installer.sh`.

L'assistant analyse le matériel, propose un profil (Entrée pour valider), génère `.env`, démarre les conteneurs, télécharge les modèles manquants et indexe le corpus d'exemple `donnees/exemple_demarrage/`.

### 3. Brancher Kiro v4.0

1. Ouvrez les réglages de Kiro v4.0.
2. Dans le connecteur LM Studio, renseignez `http://127.0.0.1:11435`.
3. Sélectionnez `rag:exemple_demarrage` ou `rag:tous` et posez une question de test.

Le dossier `prompts-kiro/` contient cinq prompts JSON prêts à importer directement dans le gestionnaire de prompts de Kiro v4.0 (test de démarrage, synthèse documentaire, extraction de procédure, comparaison et création d'un document collaboratif dans le Canvas). Détails de configuration dans [docs/guide-kiro-v4.md](./docs/guide-kiro-v4.md).

## Ajouter vos propres documents

Placez vos fichiers `.md`, `.txt` ou `.pdf` dans des sous-dossiers de `donnees/` :

```text
donnees/
  exemple_demarrage/     -> rag:exemple_demarrage
  mes_notes/             -> rag:mes_notes
  documentation_projet/  -> rag:documentation_projet
```

Puis lancez l'indexation :

- Windows : `indexer.bat`
- macOS / Linux : `./indexer.sh`

Les nouveaux corpus apparaissent dans Kiro v4.0 sous la forme `rag:<nom_du_dossier>`. Par défaut, `.gitignore` ignore tous les sous-dossiers ajoutés dans `donnees/` afin que vos documents restent locaux.

## Profils matériels

L'assistant choisit automatiquement l'un des profils suivants (modifiable en relançant `installer.bat` ou `./installer.sh` puis en tapant `p`). Tous les profils utilisent `bge-m3` pour garder un schéma unique `vector(1024)`.

| Profil | Matériel cible | Moteur Ollama | Modèle LLM | Reranking | Contexte | Latence visée |
|---|---|---|---|---|---|---|
| `cpu-eco` | CPU seul, 8 Go RAM | Docker CPU ou natif | `qwen3:1.7b` | Désactivé | 4096 | 5 à 15 s |
| `cpu-equilibre` | CPU seul, 16 Go RAM | Docker CPU ou natif | `qwen3:4b` | Désactivé | 4096 | 10 à 20 s |
| `cpu-confort` | CPU seul, 32 Go+ RAM | Docker CPU ou natif | `qwen3:8b` | Désactivé | 8192 | 15 à 25 s |
| `apple-16` | Mac Apple Silicon 16 Go | Natif Metal (recommandé) | `qwen3:8b` | Activé (`qwen3:1.7b`) | 8192 | 3 à 8 s |
| `apple-32` | Mac Apple Silicon 24-32 Go+ | Natif Metal (recommandé) | `qwen3.5:9b` | Activé (`qwen3:1.7b`) | 8192 | 3 à 10 s |
| `gpu-8g` | NVIDIA 6 à 8 Go VRAM | Docker GPU ou natif | `qwen3:4b` / `qwen3:8b` | Désactivé | 8192 | 2 à 5 s |
| `gpu-12g` | NVIDIA 12 Go+ VRAM | Docker GPU ou natif | `qwen3.5:9b` / `qwen3:14b` | Activé (`qwen3:1.7b`) | 8192 | 2 à 6 s |

## Architecture

```text
Kiro v4.0 (connecteur LM Studio)
        | http://127.0.0.1:11435
        v
+-------------------------------------------------------------+
| Docker Compose (réseau privé kiro-rag-net)                  |
|                                                             |
|  [rag-api : FastAPI + CLI] -----> [rag-db : PG16 + pgvector]|
|    volume: rag_donnees              127.0.0.1:5433          |
|         |                                                   |
|         +--> Mode natif  : host.docker.internal:11434       |
|         +--> Mode Docker : ollama:11434 (port hôte fermé)   |
+-------------------------------------------------------------+
```

En mode Ollama Docker (`ollama-cpu` ou `ollama-gpu`), le port `11434` n'est pas publié sur l'hôte : le slot Ollama de Kiro v4.0 reste disponible.

## Commandes utiles

```bash
# État de PostgreSQL, d'Ollama et des corpus indexés
docker compose exec rag-api kiro-local-rag statut

# Question rapide depuis le terminal
docker compose exec rag-api kiro-local-rag question --corpus exemple_demarrage "Quel port utilise l'API RAG ?"

# Réindexation forcée d'un corpus (avec synchronisation de donnees/)
./indexer.sh --corpus exemple_demarrage --forcer
# Sous Windows : indexer.bat --corpus exemple_demarrage --forcer

# Arrêter les conteneurs sans supprimer les données ni les modèles
docker compose down

# Redémarrer
docker compose up -d
```

## Documentation

- [Installation et utilisation](./docs/tutoriel-debutant.md)
- [Branchement sur Kiro v4.0](./docs/guide-kiro-v4.md)
- [Dépannage](./docs/depannage.md)
- [Organisation du dossier donnees/](./donnees/README.md)

## Développement

```bash
ruff check .
ruff format --check .
pytest -q
```

## Licence

`kiro-local-rag` (Copyright 2026 `k2000vi`) est distribué sous licence [PolyForm Noncommercial 1.0.0](./LICENSE) : utilisation, modification et partage gratuits pour tout usage non commercial (personnel, communautaire, éducatif ou associatif), sans utilisation commerciale ni revente.

Kiro v4.0 est un logiciel tiers développé par Renaud Dékode et reste régi par ses propres conditions d'utilisation : https://www.renaud-dekode.fr/c/kiro
