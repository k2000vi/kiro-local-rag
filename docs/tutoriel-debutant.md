# Tutoriel complet : de zéro à l'utilisation quotidienne

Ce guide accompagne pas à pas une première installation de `kiro-local-rag`, y compris si vous n'avez jamais utilisé Docker. Aucune installation de Python, `uv` ou `make` n'est nécessaire sur votre ordinateur.

## 1. Installer Docker (prérequis unique)

`kiro-local-rag` exécute PostgreSQL, l'API RAG et, si besoin, Ollama dans des conteneurs isolés.

- Windows : téléchargez et installez Docker Desktop depuis `https://www.docker.com/products/docker-desktop/`. Redémarrez le PC si demandé, puis lancez Docker Desktop et attendez que le statut en bas à gauche affiche `Engine running`.
- macOS : installez Docker Desktop, lancez-le et attendez `Engine running`. Si votre Mac possède une puce Apple Silicon (M1, M2, M3 ou M4), installez également Ollama pour macOS (`https://ollama.com/download`) et laissez-le ouvert : l'assistant le détectera automatiquement pour activer l'accélération GPU Metal (5 à 10 fois plus rapide que le mode CPU dans Docker).
- Linux : installez Docker Engine et le plugin Docker Compose v2 selon votre distribution, puis vérifiez que `docker info` et `docker compose version` répondent sans erreur.

## 2. Récupérer le projet

### Méthode sans Git (la plus simple)

1. Sur la page GitHub du dépôt `k2000vi/kiro-local-rag`, cliquez sur le bouton vert `Code` puis sur `Download ZIP`.
2. Décompressez l'archive dans un dossier simple sans caractères spéciaux (par exemple dans vos documents ou dans un dossier `Projets/kiro-local-rag`).
3. Sur macOS ou Linux, si un message `Permission denied` apparaît au lancement d'un script après décompression ZIP, rendez les scripts exécutables une seule fois avec :
   ```bash
   chmod +x installer.sh indexer.sh scripts/detect_host.sh
   ```

### Méthode avec Git

```bash
git clone https://github.com/k2000vi/kiro-local-rag.git
cd kiro-local-rag
```

## 3. Lancer l'assistant d'installation

Vérifiez que Docker Desktop est bien démarré (`Engine running`), puis lancez le script correspondant à votre système :

- Windows : double-cliquez sur `installer.bat` (ou exécutez `installer.bat` dans un terminal).
- macOS / Linux : ouvrez un terminal dans le dossier du projet et exécutez `./installer.sh`.

L'assistant déroule 5 étapes automatiques :

1. `[1/5]` Analyse du matériel local (processeur, mémoire RAM, carte graphique NVIDIA ou puce Apple Silicon, détection d'un éventuel serveur Ollama déjà lancé).
2. `[2/5]` Construction de l'image Docker `kiro-local-rag-api` (environ 20 à 40 secondes la première fois).
3. `[3/5]` Proposition du profil optimal et création du fichier `.env` avec un mot de passe PostgreSQL généré aléatoirement.
4. `[4/5]` Démarrage de la base PostgreSQL (pgvector), d'Ollama (si mode Docker) et de l'API RAG.
5. `[5/5]` Téléchargement des modèles manquants et indexation automatique du corpus de démonstration `donnees/exemple_demarrage/`.

### Exemple d'écran affiché à l'étape 3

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

### Que répondre aux questions de l'assistant ?

- Si un serveur Ollama natif tourne déjà sur votre PC mais est bloqué depuis Docker : l'assistant vous propose deux choix. Tapez `1` (ou `Entrée`) pour tout faire tourner dans Docker sans rien modifier sur votre poste (aucun conflit avec le port `11434`). Tapez `2` uniquement si vous souhaitez afficher les deux lignes permettant de partager votre Ollama natif avec Docker.
- Validation du profil : appuyez simplement sur `Entrée` pour accepter le profil calculé pour votre PC. Vous pouvez aussi taper `p` pour choisir manuellement un profil plus léger ou plus puissant.
- Modèles déjà présents (en mode Ollama natif) : si votre Ollama contient déjà des modèles de génération, l'assistant vous permet soit de réutiliser l'un d'eux, soit d'appuyer sur `Entrée` pour télécharger le modèle recommandé.

### Temps d'attente lors de la première installation

À l'étape `[5/5]`, Ollama télécharge `bge-m3` (environ 1,2 Go) et le modèle de génération de votre profil (entre 1,4 Go pour `qwen3:1.7b` et 6 Go pour `qwen3.5:9b`). Selon votre connexion Internet, cette première étape prend entre 2 et 10 minutes. Les modèles sont ensuite conservés localement et ne seront plus retéléchargés.

À la fin, le message suivant confirme que tout est prêt :

```text
Installation terminée.
URL à renseigner dans Kiro v4.0 (connecteur LM Studio) : http://127.0.0.1:11435
```

## 4. Brancher Kiro v4.0 et faire le premier test

1. Vérifiez dans votre navigateur que `http://127.0.0.1:11435/health` affiche `"status": "ok"`.
2. Ouvrez Kiro v4.0 puis accédez aux paramètres des modèles locaux.
3. Laissez votre configuration Ollama habituelle intacte (`http://127.0.0.1:11434`).
4. Dans le champ du connecteur LM Studio, renseignez :
   ```text
   http://127.0.0.1:11435
   ```
5. Actualisez la liste des modèles et sélectionnez `rag:exemple_demarrage`.
6. Posez une question de test, par exemple :
   `Quel port est utilisé par l'API RAG pour Kiro v4.0 et pourquoi cela n'entre pas en conflit avec Ollama ?`

La réponse s'affiche en streaming et se termine par un bloc `Sources consultées` indiquant le fichier et la ligne exacts (`01_demarrage_rapide.md:5`).

Pour les détails techniques des endpoints Kiro v4.0, consultez [docs/guide-kiro-v4.md](./guide-kiro-v4.md).

## 5. Indexer vos propres documents

Chaque sous-dossier créé dans `donnees/` devient automatiquement un modèle `rag:<nom_du_dossier>` dans Kiro v4.0.

1. Ouvrez le dossier `donnees/` à la racine du projet.
2. Créez un nouveau sous-dossier avec un nom simple en minuscules sans accents ni espaces, par exemple `donnees/mes_notes/`.
3. Copiez-y vos fichiers :
   - Markdown (`.md`, `.markdown`) ;
   - texte brut (`.txt`) ;
   - PDF contenant du texte sélectionnable (`.pdf`).
4. Lancez l'indexation :
   - Windows : double-cliquez sur `indexer.bat`.
   - macOS / Linux : exécutez `./indexer.sh`.
5. Dans Kiro v4.0, sélectionnez `rag:mes_notes` pour interroger uniquement ce dossier, ou `rag:tous` pour croiser tous vos dossiers à la fois.

Seul `donnees/exemple_demarrage/` est suivi par Git : tous vos sous-dossiers personnels sont ignorés par `.gitignore` et restent strictement sur votre machine.

## 6. Utilisation au quotidien

### Redémarrer le PC le lendemain

Lorsque vous allumez votre ordinateur, lancez simplement Docker Desktop. Les conteneurs `kiro-rag-db`, `kiro-rag-api` (et `kiro-rag-ollama-*` en mode Docker) redémarrent automatiquement grâce à la politique `restart: unless-stopped`. S'ils ont été arrêtés manuellement la veille, relancez-les avec :

```bash
docker compose up -d
```

### Modifier, ajouter ou supprimer des fichiers

Déposez vos nouveaux fichiers ou modifiez/supprimez les anciens dans `donnees/<nom_corpus>/`, puis relancez `indexer.bat` (Windows) ou `./indexer.sh` (macOS / Linux) :

- les fichiers inchangés sont ignorés instantanément grâce à leur empreinte SHA-256 ;
- les fichiers modifiés sont réindexés automatiquement ;
- les fichiers supprimés sont retirés de la base vectorielle pour éviter les sources obsolètes.

### Changer de profil ou de modèle si les réponses sont trop lentes

1. Relancez `installer.bat` (Windows) ou `./installer.sh` (macOS / Linux).
2. À l'étape 3, tapez `p` puis sélectionnez un profil plus léger (par exemple `cpu-eco` avec `qwen3:1.7b`).
3. Votre base vectorielle existante et votre mot de passe PostgreSQL dans `.env` sont automatiquement conservés.

### Arrêter temporairement pour libérer la mémoire

```bash
docker compose down
```

Cette commande arrête les conteneurs sans effacer vos documents, votre index PostgreSQL ni les modèles téléchargés.

### Désinstaller complètement

Pour supprimer les conteneurs ainsi que tous les volumes Docker associés (base PostgreSQL et modèles Ollama téléchargés dans Docker) :

```bash
docker compose down -v
```

Vous pouvez ensuite supprimer le dossier `kiro-local-rag`. En cas de souci à n'importe quelle étape, consultez [docs/depannage.md](./depannage.md).
