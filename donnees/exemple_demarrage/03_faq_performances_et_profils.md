# Fonctionnement de la recherche hybride et profils matériels

`kiro-local-rag` associe recherche vectorielle et recherche plein texte, avec un profil matériel choisi automatiquement selon les ressources du poste.

## Recherche hybride RRF (vecteurs et mots-clés français)

Lorsqu'une question est envoyée depuis Kiro v4.0, le moteur exécute deux recherches complémentaires dans PostgreSQL :

1. Recherche sémantique par similarité cosinus avec le modèle multilingue `bge-m3` (vecteurs de 1024 dimensions indexés en HNSW). Elle retrouve les passages proches par le sens même si la formulation diffère.
2. Recherche plein texte français (`tsvector` stocké sans accents avec opérateur `OR`). Elle retrouve avec précision les noms propres, sigles, commandes exactes et codes d'erreur.

Les deux classements sont ensuite fusionnés par la formule Reciprocal Rank Fusion (RRF, avec un poids de 0,65 pour le vectoriel et 0,35 pour le plein texte). Le paramètre `hnsw.iterative_scan = relaxed_order` garantit des résultats complets même lorsque plusieurs corpus cohabitent dans la même table.

## Calibration automatique selon le matériel

L'assistant d'installation analyse le matériel local et sélectionne automatiquement l'un des sept profils calibrés :

- `cpu-eco` (8 Go RAM) : `qwen3:1.7b`, contexte 4096, reranking désactivé, latence visée de 5 à 15 secondes.
- `cpu-equilibre` (16 Go RAM) : `qwen3:4b`, contexte 4096, reranking désactivé, latence visée de 10 à 20 secondes.
- `cpu-confort` (32 Go+ RAM) : `qwen3:8b`, contexte 8192, reranking désactivé par défaut, latence visée de 15 à 25 secondes.
- `apple-16` et `apple-32` (Mac Apple Silicon avec Ollama natif Metal) : `qwen3:8b` ou `qwen3.5:9b`, contexte 8192 et reranking activé (`qwen3:1.7b`), latence visée de 3 à 10 secondes.
- `gpu-8g` (NVIDIA 6 à 8 Go VRAM) : `qwen3:4b` ou `qwen3:8b`, contexte 8192, reranking désactivé pour éviter le swap VRAM, latence visée de 2 à 5 secondes.
- `gpu-12g` (NVIDIA 12 Go+ VRAM) : `qwen3.5:9b` ou `qwen3:14b`, contexte 8192 et reranking activé, latence visée de 2 à 6 secondes.

## Questions types pour tester l'installation

Une fois `rag:exemple_demarrage` sélectionné dans Kiro v4.0, vous pouvez poser ces questions pour vérifier le sourçage :

- "Quel port est utilisé par l'API RAG pour Kiro v4.0 et pourquoi cela n'entre pas en conflit avec Ollama ?"
- "Comment sont gérés les PDF scannés et les fichiers supprimés lors d'une réindexation ?"
- "Quels sont les poids utilisés dans la fusion RRF et quel profil matériel convient à un PC avec 16 Go de RAM sans GPU ?"
