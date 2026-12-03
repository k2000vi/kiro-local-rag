# Dépannage et optimisation

En cas de comportement inattendu, commencez toujours par exécuter le diagnostic intégré :

```bash
docker compose exec rag-api kiro-local-rag statut
```

Cette commande affiche l'état de PostgreSQL, la joignabilité d'Ollama, les modèles disponibles et le nombre de documents et d'extraits indexés par corpus.

## 1. Ollama natif détecté mais bloqué depuis Docker

Par défaut, Ollama installé directement sur Windows ou Linux écoute uniquement sur `127.0.0.1:11434`. Un conteneur Docker qui tente de le joindre via `host.docker.internal:11434` peut alors recevoir un refus de connexion.

Vous avez deux solutions :

- Solution la plus rapide (aucune modification du poste) : lors de l'exécution de `installer.bat` ou `./installer.sh`, choisissez l'option `[1]` pour utiliser Ollama dans Docker. Aucun port `11434` n'est publié sur l'hôte, donc il n'y a aucun conflit.
- Solution pour réutiliser votre Ollama natif :
  - Windows / macOS (Ollama Desktop) : ouvrez les réglages d'Ollama, activez `Expose Ollama to the network`, puis redémarrez Ollama.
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

Sous Windows, Docker Desktop (backend WSL2) limite par défaut la mémoire disponible à la moitié de la RAM du PC. Si vous avez 32 Go de RAM mais que WSL2 plafonne à 8 ou 12 Go, l'assistant bascule automatiquement sur un profil plus léger pour éviter les plantages.

Pour allouer davantage de mémoire à Docker sous Windows :

1. Créez ou modifiez le fichier `%USERPROFILE%\.wslconfig` avec par exemple :
   ```ini
   [wsl2]
   memory=20GB
   ```
2. Dans un terminal PowerShell, exécutez `wsl --shutdown` puis relancez Docker Desktop.
3. Relancez `installer.bat` pour profiter d'un profil supérieur.

## 3. macOS Apple Silicon : réponses lentes dans Docker

Docker sur macOS s'exécute dans une machine virtuelle Linux sans accès au GPU Metal d'Apple. Pour diviser les temps de réponse par 5 à 10 sur Mac M1, M2, M3 ou M4 :

1. Installez Ollama nativement sur macOS.
2. Démarrez Ollama et relancez `./installer.sh`.
3. L'assistant détecte automatiquement Ollama Mac natif et active le profil `apple-16` ou `apple-32`.

## 4. Temps de réponse trop long sur CPU

Si les réponses dépassent 25 à 30 secondes sur un PC sans GPU :

1. Relancez `installer.bat` ou `./installer.sh`, tapez `p` et sélectionnez `cpu-eco` (`qwen3:1.7b`, contexte `4096`) ou `cpu-equilibre` (`qwen3:4b`).
2. Vérifiez dans `.env` que `RAG_ENABLE_RERANK=false` (le reranking séquentiel ajoute beaucoup de latence sur CPU).
3. Vérifiez qu'aucune indexation lourde (`indexer.bat` / `./indexer.sh`) ne tourne en parallèle d'une question dans Kiro.

## 5. Un fichier PDF est ignoré ou en erreur

- PDF scanné (image uniquement) : le rapport d'indexation affiche `aucun texte extractible (PDF scanné ?) (ignoré)`. Il faut appliquer un outil d'OCR au fichier avant de le déposer dans `donnees/`.
- PDF protégé par mot de passe : le fichier est signalé en erreur dans le rapport sans interrompre l'indexation des autres documents.

## 6. Conflit de ports locaux (`11435` ou `5433`)

Si un autre logiciel occupe déjà `11435` ou `5433` sur votre poste :

1. Modifiez `RAG_API_PORT` ou `RAG_PG_PORT` dans `.env`.
2. Exécutez `docker compose up -d`.
3. Reportez le nouveau port dans Kiro v4.0 si vous avez changé `RAG_API_PORT`.

## 7. Windows : Docker Desktop bloqué après mise en veille

`kiro-local-rag` n'utilise aucun bind-mount Windows (les corpus et le schéma SQL sont copiés via Docker dans des volumes nommés afin d'éviter les erreurs de partage de fichiers WSL2).

Si toutefois Docker Desktop ne répond plus après une mise en veille prolongée :

1. Fermez Docker Desktop (clic droit sur l'icône dans la barre des tâches puis `Quit Docker Desktop`).
2. Dans un terminal PowerShell, exécutez `wsl --shutdown`.
3. Relancez Docker Desktop, attendez qu'il soit prêt, puis relancez `docker compose up -d`.

## 8. Remettre la base vectorielle à zéro

Pour effacer uniquement l'index PostgreSQL sans supprimer les modèles Ollama déjà téléchargés dans Docker (les fichiers dans `donnees/` ne sont jamais modifiés) :

```bash
docker compose stop rag-api rag-db
docker compose rm -f rag-db
docker volume rm kiro-local-rag_rag_pgdata
docker compose up -d --wait
```

Relancez ensuite `indexer.bat` ou `./indexer.sh` pour reconstruire l'index.

Pour une suppression complète de tous les volumes Docker (base vectorielle et modèles Ollama Docker inclus) :

```bash
docker compose down -v
```
