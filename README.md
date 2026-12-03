# kiro-local-rag

Système RAG hybride 100 % local, conteneurisé et clé en main pour Kiro v4.0.

Il indexe vos documents locaux (`.md`, `.txt`, `.pdf`) dans PostgreSQL avec pgvector et expose une API compatible OpenAI sur `http://127.0.0.1:11435`. Cette URL se branche directement dans le connecteur LM Studio de Kiro v4.0, sans modifier Kiro et sans toucher au port Ollama `11434`.

## Ce que vous obtenez

- Zéro dépendance sur le poste hors Docker : pas besoin d'installer Python, `uv` ou `make`.
- Détection matérielle automatique : l'assistant analyse votre CPU, votre RAM, votre GPU NVIDIA ou votre puce Apple Silicon, repère un serveur Ollama déjà présent sur le PC et calibre les modèles pour garantir un temps de réponse fluide.
- Recherche hybride RRF en français : combine la recherche vectorielle `bge-m3` (1024 dimensions, index HNSW) et le plein texte français sans accents, avec reranking optionnel sur GPU ou Apple Silicon.
- Multi-corpus dynamique : chaque dossier `donnees/<nom_corpus>/` devient un modèle `rag:<nom_corpus>` dans Kiro, complété par `rag:tous` pour interroger tous vos corpus à la fois.
- Idempotence SHA-256 : seuls les fichiers ajoutés ou modifiés sont révectorisés ; les fichiers supprimés sont retirés de la base.
- Sécurité locale : tous les ports sont limités à `127.0.0.1`, aucun secret n'est présent dans le dépôt et un mot de passe PostgreSQL aléatoire est généré dans `.env` lors de l'installation.

## Prérequis

- Docker Desktop (Windows / macOS) ou Docker Engine avec Compose v2 (Linux).
- Facultatif (recommandé sur Mac Apple Silicon) : un serveur Ollama déjà installé sur le poste. L'assistant le détecte automatiquement pour réutiliser vos modèles et l'accélération Metal ou GPU.

## Démarrage en 3 étapes

Première utilisation de Docker ou besoin d'un accompagnement écran par écran ? Suivez le [tutoriel complet pas à pas](./docs/tutoriel-debutant.md).

### 1. Récupérer le projet

Téléchargez l'archive depuis GitHub (`Code` puis `Download ZIP`) et décompressez-la, ou clonez le dépôt si vous avez Git :

```bash
git clone https://github.com/k2000vi/kiro-local-rag.git
cd kiro-local-rag
```

### 2. Lancer l'assistant d'installation

- Windows : double-cliquez sur `installer.bat` (ou exécutez `installer.bat` dans un terminal).
- macOS / Linux : exécutez `./installer.sh`.

L'assistant analyse le matériel, propose le profil optimal (validable avec la touche Entrée), génère `.env`, démarre les conteneurs Docker, télécharge les modèles manquants et indexe automatiquement le corpus de démonstration `donnees/exemple_demarrage/`.

### 3. Brancher Kiro v4.0

1. Ouvrez les réglages de Kiro v4.0.
2. Dans le connecteur LM Studio, renseignez l'URL : `http://127.0.0.1:11435`.
3. Choisissez le modèle `rag:exemple_demarrage` (ou `rag:tous`) et posez une question de test.

Le guide détaillé est disponible dans [docs/guide-kiro-v4.md](./docs/guide-kiro-v4.md).

## Ajouter vos propres documents

Déposez vos fichiers `.md`, `.txt` ou `.pdf` dans un ou plusieurs sous-dossiers de `donnees/` :

```text
donnees/
  exemple_demarrage/     -> rag:exemple_demarrage
  mes_notes/             -> rag:mes_notes
  documentation_projet/  -> rag:documentation_projet
```

Puis lancez l'indexation incrémentale :

- Windows : `indexer.bat`
- macOS / Linux : `./indexer.sh`

Vos nouveaux corpus apparaissent immédiatement dans Kiro v4.0 sous la forme `rag:<nom_du_dossier>`. Par défaut, `.gitignore` exclut tous les sous-dossiers ajoutés dans `donnees/` afin de garder vos documents strictement locaux.

## Matrice des profils matériels

L'assistant sélectionne automatiquement le profil adapté à votre machine (modifiable à tout moment en relançant `installer.bat` ou `./installer.sh` puis en tapant `p`). Tous les profils utilisent `bge-m3` pour les embeddings afin de conserver un schéma unique `vector(1024)`.

| Profil | Matériel cible | Moteur Ollama | Modèle LLM | Reranking | Contexte | Latence visée |
|---|---|---|---|---|---|---|
| `cpu-eco` | CPU seul, 8 Go RAM | Docker CPU ou natif | `qwen3:1.7b` | Désactivé | 4096 | 5 à 15 s |
| `cpu-equilibre` | CPU seul, 16 Go RAM | Docker CPU ou natif | `qwen3:4b` | Désactivé | 4096 | 10 à 20 s |
| `cpu-confort` | CPU seul, 32 Go+ RAM | Docker CPU ou natif | `qwen3:8b` | Désactivé | 8192 | 15 à 25 s |
| `apple-16` | Mac Apple Silicon 16 Go | Natif Metal (recommandé) | `qwen3:8b` | Activé (`qwen3:1.7b`) | 8192 | 3 à 8 s |
| `apple-32` | Mac Apple Silicon 24-32 Go+ | Natif Metal (recommandé) | `qwen3.5:9b` | Activé (`qwen3:1.7b`) | 8192 | 3 à 10 s |
| `gpu-8g` | NVIDIA 6 à 8 Go VRAM | Docker GPU ou natif | `qwen3:4b` / `qwen3:8b` | Désactivé | 8192 | 2 à 5 s |
| `gpu-12g` | NVIDIA 12 Go+ VRAM | Docker GPU ou natif | `qwen3.5:9b` / `qwen3:14b` | Activé (`qwen3:1.7b`) | 8192 | 2 à 6 s |

## Architecture locale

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

En mode Ollama Docker (`ollama-cpu` ou `ollama-gpu`), aucun port `11434` n'est publié sur le poste hôte. Votre slot Ollama natif dans Kiro v4.0 reste donc toujours libre.

## Commandes utiles

```bash
# Vérifier l'état de PostgreSQL, Ollama et des corpus indexés
docker compose exec rag-api kiro-local-rag statut

# Poser une question rapide depuis le terminal
docker compose exec rag-api kiro-local-rag question --corpus exemple_demarrage "Quel port utilise l'API RAG ?"

# Forcer la réindexation complète d'un corpus précis (avec synchronisation de donnees/)
./indexer.sh --corpus exemple_demarrage --forcer
# Sous Windows : indexer.bat --corpus exemple_demarrage --forcer

# Arrêter les conteneurs (les données et modèles téléchargés sont conservés)
docker compose down

# Redémarrer ultérieurement
docker compose up -d
```

## Documentation complémentaire

- [Tutoriel complet (de zéro à l'utilisation quotidienne)](./docs/tutoriel-debutant.md)
- [Guide de branchement Kiro v4.0](./docs/guide-kiro-v4.md)
- [Guide de dépannage (Ollama natif, WSL2, latence, PDF)](./docs/depannage.md)
- [Organisation du dossier donnees/](./donnees/README.md)

## Contribution et vérifications

Pour contribuer au code Python :

```bash
ruff check .
ruff format --check .
pytest -q
```

## Licence

Distribué sous licence [MIT](./LICENSE).
