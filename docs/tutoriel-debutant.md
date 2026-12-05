# Installation et utilisation

Guide détaillé pour installer `kiro-local-rag` et l'utiliser au quotidien avec Kiro v4.0, sans avoir besoin de Python, `uv` ou `make` sur le poste.

## 1. Installer Docker

`kiro-local-rag` fait tourner PostgreSQL, l'API RAG et, si besoin, Ollama dans Docker.

- Sur Windows, installez Docker Desktop (`https://www.docker.com/products/docker-desktop/`), redémarrez si demandé, puis ouvrez Docker Desktop et attendez le statut `Engine running` en bas à gauche.
- Sur macOS, installez Docker Desktop et attendez `Engine running`. Sur Mac Apple Silicon (M1 à M4), installez aussi Ollama pour macOS (`https://ollama.com/download`) et laissez-le ouvert : l'assistant le détecte automatiquement pour utiliser le GPU Metal (nettement plus rapide que le mode CPU dans Docker).
- Sur Linux, installez Docker Engine avec le plugin Compose v2, puis vérifiez que `docker info` et `docker compose version` répondent sans erreur.

## 2. Récupérer le projet

### Sans Git

1. Sur GitHub (`k2000vi/kiro-local-rag`), cliquez sur `Code` puis `Download ZIP`.
2. Décompressez l'archive dans un dossier simple sans caractères spéciaux (par exemple `Projets/kiro-local-rag`).
3. Sur macOS ou Linux, si un message `Permission denied` apparaît au lancement d'un script après décompression ZIP, rendez les scripts exécutables une seule fois :
   ```bash
   chmod +x installer.sh indexer.sh scripts/detect_host.sh
   ```

### Avec Git

```bash
git clone https://github.com/k2000vi/kiro-local-rag.git
cd kiro-local-rag
```

## 3. Lancer l'assistant d'installation

Une fois Docker démarré (`Engine running`), lancez le script adapté à votre système :

- Sous Windows : double-cliquez sur `installer.bat` (ou exécutez `installer.bat` dans un terminal).
- Sous macOS / Linux : exécutez `./installer.sh` depuis le dossier du projet.

Le script enchaîne 5 étapes :

1. `[1/5]` Détection du matériel (CPU, RAM, GPU NVIDIA ou Apple Silicon, présence d'un Ollama local).
2. `[2/5]` Build de l'image Docker `kiro-local-rag-api` (20 à 40 secondes au premier lancement).
3. `[3/5]` Choix du profil et création du fichier `.env` avec un mot de passe PostgreSQL aléatoire.
4. `[4/5]` Démarrage de PostgreSQL (pgvector), d'Ollama (si mode Docker) et de l'API RAG.
5. `[5/5]` Téléchargement des modèles manquants et indexation du corpus d'exemple `donnees/exemple_demarrage/`.

### Exemple de sortie à l'étape 3

```text
Diagnostic matériel détecté :
  Système      : windows (x86_64)
  Processeur   : 8 coeurs physiques / 16 logiques
  Mémoire RAM  : 16.0 Go (Docker/WSL2 : 12.0 Go)
  GPU          : aucun GPU dédié détecté (mode CPU)
  Ollama natif : non détecté sur le port 11434

Configuration recommandée :
  Profil       : cpu-equilibre (CPU Équilibré (16 Go RAM))
  Moteur Ollama: ollama-cpu (http://ollama:11434)
  Modèle LLM   : qwen3:4b
  Embedding    : bge-m3
  Reranking    : désactivé
  Réglages     : top_k=3, chunk=1500, ctx=4096, num_thread=8
  Latence visée: 10 à 20 s

Appuyez sur Entrée pour accepter cette configuration, ou tapez 'p' pour choisir un autre profil.
Validation [Entrée / p / q pour annuler] :
```

### Questions possibles pendant l'étape 3

Si un serveur Ollama tourne déjà sur le poste mais refuse les connexions depuis Docker, l'assistant propose deux options : tapez `1` (ou Entrée) pour lancer Ollama dans Docker sans modifier votre poste, ou `2` pour afficher les commandes nécessaires au partage de votre Ollama natif avec Docker.

Pour le profil matériel, appuyez sur Entrée pour valider la proposition, ou tapez `p` pour en sélectionner un autre dans la liste. En mode Ollama natif, si des modèles de génération sont déjà présents, vous pouvez en réutiliser un directement au lieu d'en télécharger un nouveau.

### Premier téléchargement

À l'étape `[5/5]`, Ollama télécharge `bge-m3` (~1,2 Go) et le modèle LLM du profil (1,4 à 6 Go). Selon la connexion, comptez 2 à 10 minutes la première fois ; les modèles restent ensuite en cache local.

En fin d'installation, l'assistant affiche :

```text
Installation terminée.
URL à renseigner dans Kiro v4.0 (connecteur LM Studio) : http://127.0.0.1:11435
```

## 4. Brancher Kiro v4.0

1. Ouvrez `http://127.0.0.1:11435/health` dans un navigateur et vérifiez la présence de `"status": "ok"`.
2. Ouvrez Kiro v4.0 puis les paramètres des modèles locaux.
3. Laissez votre serveur Ollama habituel sur `http://127.0.0.1:11434`.
4. Dans le connecteur LM Studio, renseignez :
   ```text
   http://127.0.0.1:11435
   ```
5. Actualisez la liste des modèles, choisissez `rag:exemple_demarrage` et testez avec :
   `"Quel port est utilisé par l'API RAG pour Kiro v4.0 et pourquoi cela n'entre pas en conflit avec Ollama ?"`

La réponse s'affiche en streaming et se termine par le bloc `Sources consultées` (`01_demarrage_rapide.md:5`). Chaque citation est cliquable : un clic ouvre le document local dans un nouvel onglet (Markdown mis en page avec la section surlignée, ou PDF ouvert directement à la bonne page). Vous pouvez aussi importer les 5 prompts prêts à l'emploi du dossier `prompts-kiro/` depuis le gestionnaire de prompts de Kiro v4.0. Pour le détail des endpoints Kiro v4.0, voir [docs/guide-kiro-v4.md](./guide-kiro-v4.md).

## 5. Indexer vos propres documents

Chaque sous-dossier de `donnees/` devient un modèle `rag:<nom_du_dossier>` dans Kiro v4.0.

1. Créez un sous-dossier dans `donnees/` avec un nom simple en minuscules sans accents ni espaces (ex. `donnees/mes_notes/`).
2. Copiez-y vos fichiers `.md`, `.markdown`, `.txt` ou `.pdf` (les PDF doivent contenir du texte sélectionnable).
3. Lancez `indexer.bat` sous Windows ou `./indexer.sh` sous macOS / Linux.
4. Dans Kiro v4.0, choisissez `rag:mes_notes` ou `rag:tous`.

Seul `donnees/exemple_demarrage/` est suivi par Git ; les sous-dossiers que vous ajoutez sont ignorés par `.gitignore`.

## 6. Usage quotidien

### Après redémarrage du PC

Il suffit de lancer Docker Desktop : les conteneurs redémarrent automatiquement (`restart: unless-stopped`). S'ils ont été arrêtés manuellement, relancez `docker compose up -d`.

### Mettre à jour ou supprimer des fichiers

Ajoutez, modifiez ou supprimez vos fichiers dans `donnees/<nom_corpus>/`, puis relancez `indexer.bat` ou `./indexer.sh`. Les fichiers inchangés sont ignorés (SHA-256), les fichiers modifiés sont réindexés et les fichiers supprimés sont retirés de la base.

### Changer de profil

Relancez `installer.bat` ou `./installer.sh`, tapez `p` à l'étape 3 et choisissez un autre profil (par exemple `cpu-eco` si les réponses sont trop lentes). La base indexée et le mot de passe PostgreSQL existant sont conservés.

### Arrêter temporairement

```bash
docker compose down
```

Les documents, la base PostgreSQL et les modèles téléchargés sont conservés.

### Supprimer complètement

```bash
docker compose down -v
```

Cette commande supprime les conteneurs et les volumes Docker (base vectorielle et modèles Ollama Docker). Vous pouvez ensuite effacer le dossier du projet. En cas de blocage, voir [docs/depannage.md](./depannage.md).
