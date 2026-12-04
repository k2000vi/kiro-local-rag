# Branchement sur Kiro v4.0

Configuration de `kiro-local-rag` dans Kiro v4.0 sans modifier Kiro et en gardant le port Ollama natif (`11434`) libre.

## 1. Vérifier que le service répond

Après avoir lancé `installer.bat` (Windows) ou `./installer.sh` (macOS / Linux), ouvrez :

```text
http://127.0.0.1:11435/health
```

La réponse JSON doit contenir `"status": "ok"`, le modèle de génération actif et la taille de contexte.

Pour vérifier les corpus exposés à Kiro :

```text
http://127.0.0.1:11435/v1/models
```

Vous devez voir au minimum `rag:exemple_demarrage` et `rag:tous`.

## 2. Configurer le connecteur LM Studio dans Kiro v4.0

Kiro v4.0 dispose d'un emplacement Ollama (`11434`) et d'un emplacement compatible OpenAI / LM Studio. `kiro-local-rag` utilise le second afin de cohabiter avec vos modèles Ollama habituels.

1. Ouvrez Kiro v4.0 puis les paramètres des fournisseurs locaux.
2. Laissez le champ Ollama sur `http://127.0.0.1:11434`.
3. Dans le champ du serveur LM Studio, renseignez :
   ```text
   http://127.0.0.1:11435
   ```
4. Enregistrez ou actualisez la liste des modèles.

Endpoints pris en charge pour Kiro v4.0 :

- `GET /v1/models` : liste dynamique des corpus (`rag:<nom_corpus>` et `rag:tous`).
- `GET /api/v0/models` : renvoie la taille de contexte du profil actif (`4096` ou `8192`) pour la jauge de contexte de Kiro.
- `GET /api/v1/models` et `POST /api/v1/models/unload` : déclare les capacités et acquitte le déchargement de modèle.
- `POST /v1/chat/completions` : streaming SSE avec comptage de tokens (`usage`) et prise en charge des champs envoyés par Kiro (`temperature: null`, contenu multimodal).
- `GET /sources/<corpus>/<chemin>` : ouvre directement un document source cité dans Kiro (rendu HTML mis en page avec surlignage `#L<n>`, bascule `Vue lignes` / `Texte brut` pour `.md`, vue numérotée pour `.txt`, ouverture inline `#page=<n>` pour `.pdf`).

## 3. Tester la connexion

1. Dans le sélecteur de modèles de Kiro v4.0, sélectionnez `rag:exemple_demarrage`.
2. Essayez l'une de ces questions :
   - "Quel port est utilisé par l'API RAG pour Kiro v4.0 et pourquoi cela n'entre pas en conflit avec Ollama ?"
   - "Comment sont gérés les PDF scannés et les fichiers supprimés lors d'une réindexation ?"
   - "Quels sont les poids utilisés dans la fusion RRF et quel profil matériel convient à un PC avec 16 Go de RAM sans GPU ?"
3. Vérifiez que la réponse s'affiche en streaming et se termine par le bloc `Sources consultées` (`01_demarrage_rapide.md:5`, `manuel.pdf (p. 4)`).

## 4. Importer les prompts RAG dans Kiro v4.0

Le dossier `prompts-kiro/` fournit cinq fichiers JSON compatibles avec le gestionnaire de prompts de Kiro v4.0 :

- `prompt-rag-test-demarrage.json` : vérifie rapidement la connexion et le sourçage sur `rag:exemple_demarrage`.
- `prompt-rag-synthese.json` : génère une synthèse structurée à partir d'un corpus en signalant les points absents des sources.
- `prompt-rag-procedure.json` : extrait une procédure étape par étape avec les commandes ou réglages exacts.
- `prompt-rag-comparaison.json` : compare deux options sous forme de tableau à partir des documents indexés.
- `prompt-rag-canvas-document.json` : ouvre directement le Canvas de Kiro v4.0 (`<canvas-doc>`) avec un document Markdown sourcé sur lequel travailler ensemble.

Pour les ajouter dans Kiro v4.0, ouvrez la gestion des prompts, cliquez sur `Importer`, puis sélectionnez les fichiers souhaités dans `prompts-kiro/`.

Note : les consignes anti-hallucination et le format des citations sont gérés côté serveur par `kiro-local-rag`. Il n'est pas nécessaire d'activer un rôle système spécifique dans Kiro.

## 5. Ajouter vos corpus

Créez un sous-dossier par thème dans `donnees/` (par exemple `donnees/procedures/`), copiez vos fichiers `.md`, `.txt` ou `.pdf`, puis lancez `indexer.bat` (Windows) ou `./indexer.sh` (macOS / Linux). Actualisez la liste des modèles dans Kiro : `rag:procedures` apparaît et `rag:tous` inclut les nouveaux documents.

## 6. Conversations multi-tours

Sur les questions de suivi dans une même conversation Kiro, l'API retire les anciens blocs `Sources consultées` de l'historique envoyé au modèle et borne la taille des messages précédents pour ne pas saturer le contexte.
