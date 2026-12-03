# Guide de branchement sur Kiro v4.0

Ce guide explique comment connecter `kiro-local-rag` à Kiro v4.0 sans modifier le code de Kiro et en conservant votre slot Ollama natif (`11434`) intact.

## 1. Vérifier que le service local est actif

Après avoir exécuté `installer.bat` (Windows) ou `./installer.sh` (macOS / Linux), ouvrez l'adresse suivante dans votre navigateur :

```text
http://127.0.0.1:11435/health
```

Vous devez obtenir une réponse JSON indiquant `"status": "ok"` ainsi que le modèle de génération et la taille de contexte actifs.

Pour vérifier la liste des corpus exposés à Kiro :

```text
http://127.0.0.1:11435/v1/models
```

Vous devez voir au minimum `rag:exemple_demarrage` et `rag:tous`.

## 2. Configurer le connecteur LM Studio dans Kiro v4.0

Kiro v4.0 propose un connecteur Ollama (port `11434`) et un connecteur compatible OpenAI / LM Studio. `kiro-local-rag` utilise ce second emplacement afin de cohabiter avec vos modèles Ollama classiques.

1. Ouvrez Kiro v4.0 puis accédez aux paramètres des fournisseurs locaux.
2. Laissez le champ Ollama sur sa valeur habituelle (`http://127.0.0.1:11434`).
3. Dans le champ du serveur LM Studio, saisissez :
   ```text
   http://127.0.0.1:11435
   ```
4. Enregistrez ou actualisez la liste des modèles.

L'API implémente les endpoints lus automatiquement par Kiro v4.0 :

- `GET /v1/models` : liste dynamique de vos corpus (`rag:<nom_corpus>` et `rag:tous`).
- `GET /api/v0/models` : transmet la taille de fenêtre de contexte réelle du profil actif (`4096` ou `8192`) pour la jauge de contexte de Kiro.
- `GET /api/v1/models` et `POST /api/v1/models/unload` : déclare proprement les capacités et acquitte les changements de modèle sans erreur.
- `POST /v1/chat/completions` : streaming SSE avec comptage de tokens (`usage`) et gestion des champs par défaut de Kiro (`temperature: null`, blocs multimodaux).

## 3. Effectuer un premier test en 10 secondes

1. Dans le sélecteur de modèles de Kiro v4.0, choisissez `rag:exemple_demarrage`.
2. Posez l'une des questions suivantes :
   - « Quel port est utilisé par l'API RAG pour Kiro v4.0 et pourquoi cela n'entre pas en conflit avec Ollama ? »
   - « Comment sont gérés les PDF scannés et les fichiers supprimés lors d'une réindexation ? »
   - « Quels sont les poids utilisés dans la fusion RRF et quel profil matériel convient à un PC avec 16 Go de RAM sans GPU ? »
3. Vérifiez que la réponse s'affiche en streaming et se termine par un bloc `Sources consultées` citant les fichiers et sections exactes (`01_demarrage_rapide.md:5`, `manuel.pdf (p. 4)`).

## 4. Utiliser vos propres corpus au quotidien

- Créez un sous-dossier par thématique dans `donnees/` (ex. `donnees/procedures/`).
- Copiez-y vos fichiers `.md`, `.txt` ou `.pdf`.
- Lancez `indexer.bat` (Windows) ou `./indexer.sh` (macOS / Linux).
- Dans Kiro v4.0, actualisez la liste des modèles si nécessaire : `rag:procedures` est immédiatement sélectionnable, et `rag:tous` inclut automatiquement vos nouveaux documents.

## 5. Conversations multi-tours

Lors des questions de suivi dans une même conversation Kiro, `kiro-local-rag` nettoie automatiquement les anciens blocs `Sources consultées` de l'historique envoyé au modèle et borne la taille des tours précédents afin de préserver la fenêtre de contexte et la vitesse de réponse.
