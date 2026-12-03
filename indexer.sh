#!/usr/bin/env sh
set -eu

RACINE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$RACINE"

if [ ! -f "$RACINE/.env" ]; then
  echo "[Erreur] Fichier .env introuvable. Lancez d'abord ./installer.sh." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "[Erreur] Le daemon Docker ne semble pas démarré." >&2
  exit 1
fi

echo "Vérification de la pile Docker..."
docker compose up -d --wait

echo ""
echo "Indexation des dossiers donnees/..."
docker compose exec -T rag-api kiro-local-rag indexer "$@"
echo ""
echo "Indexation terminée. Vos corpus sont disponibles dans Kiro v4.0."
