# Dépannage

Pour diagnostiquer un problème, commencez par vérifier l'état des services :

```bash
docker compose exec rag-api kiro-local-rag statut
```

La commande affiche l'état de PostgreSQL, la joignabilité d'Ollama, les modèles disponibles et le nombre de documents et d'extraits par corpus.

## 1. Ollama natif détecté mais bloqué depuis Docker

Par défaut, Ollama installé sur Windows ou Linux écoute uniquement sur `127.0.0.1:11434`. Un conteneur Docker qui tente de le joindre via `host.docker.internal:11434` reçoit alors un refus de connexion.

Deux options :

- Garder votre poste tel quel : choisissez `[1]` dans `installer.bat` ou `./installer.sh` pour lancer Ollama dans Docker (le port `11434` n'est pas publié sur l'hôte).
- Autoriser l'accès local à votre Ollama natif :
  - Windows / macOS (Ollama Desktop) : dans les réglages d'Ollama, activez `Expose Ollama to the network` puis redémarrez Ollama.
  - Windows (PowerShell) : `setx OLLAMA_HOST "0.0.0.0:11434"` puis redémarrez Ollama.
  - macOS (Terminal) : `launchctl setenv OLLAMA_HOST 0.0.0.0:11434` puis redémarrez Ollama.
  - Linux (systemd) : créez `/etc/systemd/system/ollama.service.d/override.conf` avec :
    ```ini
    [Service]
    Environment="OLLAMA_HOST=0.0.0.0:11434"
    ```
    puis exécutez `sudo systemctl daemon-reload && sudo systemctl restart ollama`.

Relancez ensuite `installer.bat` ou `./installer.sh`.

## 2. Windows : mémoire Docker / WSL2 trop faible

Sous Windows, Docker Desktop (WSL2) limite par défaut la mémoire à la moitié de la RAM du PC. Si WSL2 plafonne à 8 ou 12 Go sur une machine de 32 Go, l'assistant descend automatiquement de profil pour éviter les plantages.

Pour allouer plus de mémoire à Docker :

1. Créez ou modifiez `%USERPROFILE%\.wslconfig` :
   ```ini
   [wsl2]
   memory=20GB
   ```
2. Exécutez `wsl --shutdown` dans PowerShell puis relancez Docker Desktop.
3. Relancez `installer.bat`.

## 3. macOS Apple Silicon : réponses lentes dans Docker

Docker sur macOS tourne dans une VM Linux sans accès au GPU Metal. Sur Mac M1 à M4, installez Ollama nativement sur macOS, démarrez-le puis relancez `./installer.sh` : l'assistant passe automatiquement en mode natif (`apple-16` ou `apple-32`).

## 4. Temps de réponse trop long sur CPU

Si les réponses dépassent 25 à 30 secondes sans GPU :

1. Relancez `installer.bat` ou `./installer.sh`, tapez `p` et choisissez `cpu-eco` (`qwen3:1.7b`, contexte `4096`) ou `cpu-equilibre` (`qwen3:4b`).
2. Vérifiez dans `.env` que `RAG_ENABLE_RERANK=false` (le reranking séquentiel rallonge nettement les réponses sur CPU).
3. Évitez de lancer une grosse indexation en même temps qu'une session Kiro.

## 5. PDF ignoré ou en erreur

- PDF scanné (image uniquement) : l'indexation affiche `aucun texte extractible (PDF scanné ?) (ignoré)`. Passez le document dans un outil d'OCR avant de le déposer dans `donnees/`.
- PDF protégé par mot de passe : signalé en erreur dans le rapport sans bloquer le reste des fichiers.

## 6. Conflit de ports locaux (`11435` ou `5433`)

Si `11435` ou `5433` est déjà utilisé sur le poste :

1. Changez `RAG_API_PORT` ou `RAG_PG_PORT` dans `.env`.
2. Lancez `docker compose up -d`.
3. Reportez le nouveau port dans Kiro v4.0 si vous avez changé `RAG_API_PORT`.

## 7. Windows : Docker Desktop bloqué après mise en veille

`kiro-local-rag` n'utilise pas de bind-mount Windows (le schéma SQL et les documents passent par des volumes nommés). Si Docker Desktop ne répond plus après une mise en veille :

1. Fermez Docker Desktop (`Quit Docker Desktop`).
2. Exécutez `wsl --shutdown` dans PowerShell.
3. Relancez Docker Desktop puis `docker compose up -d`.

## 8. Remettre la base vectorielle à zéro

Pour réinitialiser uniquement PostgreSQL sans effacer les modèles Ollama téléchargés dans Docker (les fichiers de `donnees/` ne sont pas touchés) :

```bash
docker compose stop rag-api rag-db
docker compose rm -f rag-db
docker volume rm kiro-local-rag_rag_pgdata
docker compose up -d --wait
```

Relancez ensuite `indexer.bat` ou `./indexer.sh`.

Pour supprimer tous les volumes Docker (base vectorielle et modèles Ollama Docker) :

```bash
docker compose down -v
```
