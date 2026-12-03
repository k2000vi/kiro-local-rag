#!/usr/bin/env sh
set -eu

RACINE="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
cd "$RACINE"

echo ""
echo "kiro-local-rag : assistant d'installation locale"
echo ""

if ! command -v docker >/dev/null 2>&1; then
  echo "[Erreur] Docker n'est pas installé ou absent du PATH." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "[Erreur] Le daemon Docker ne semble pas démarré." >&2
  exit 1
fi

FICHIER_SONDE="$RACINE/.sonde_materiel.json"
nettoyer() {
  rm -f "$FICHIER_SONDE"
}
trap nettoyer EXIT

echo "[1/5] Analyse du matériel local..."
sh "$RACINE/scripts/detect_host.sh" "$FICHIER_SONDE" || true

echo "[2/5] Construction de l'image kiro-local-rag-api..."
docker build -f Dockerfile.rag-api -t kiro-local-rag-api:latest .

echo "[3/5] Configuration du profil optimal et génération de .env..."
OS_COURANT="$(uname -s 2>/dev/null || echo Linux)"
OPT_TTY=""
if [ -t 0 ] && [ -t 1 ]; then
  OPT_TTY="-it"
fi

set +e
if [ "$OS_COURANT" = "Linux" ]; then
  # Préserve le propriétaire hôte du fichier .env sous Linux
  # shellcheck disable=SC2086
  docker run --rm $OPT_TTY \
    --user "$(id -u):$(id -g)" \
    --add-host=host.docker.internal:host-gateway \
    -v "$RACINE:/work" \
    kiro-local-rag-api:latest \
    kiro-local-rag setup --sonde /work/.sonde_materiel.json --sortie-env /work/.env "$@"
else
  # shellcheck disable=SC2086
  docker run --rm $OPT_TTY \
    --add-host=host.docker.internal:host-gateway \
    -v "$RACINE:/work" \
    kiro-local-rag-api:latest \
    kiro-local-rag setup --sonde /work/.sonde_materiel.json --sortie-env /work/.env "$@"
fi
CODE_SETUP="$?"
set -e

if [ "$CODE_SETUP" -ne 0 ]; then
  echo ""
  echo "Installation interrompue avant le démarrage des services."
  exit "$CODE_SETUP"
fi

if [ -f "$RACINE/.env" ]; then
  chmod 600 "$RACINE/.env" 2>/dev/null || true
fi

echo ""
echo "[4/5] Démarrage de PostgreSQL (pgvector), Ollama et l'API RAG..."
docker compose up -d --build --wait --remove-orphans

echo ""
echo "[5/5] Téléchargement des modèles manquants et indexation initiale..."
docker compose exec -T rag-api kiro-local-rag pull-modeles
docker compose exec -T rag-api kiro-local-rag indexer

echo ""
echo "Installation terminée."
echo "URL à renseigner dans Kiro v4.0 (connecteur LM Studio) : http://127.0.0.1:11435"
echo "Pour réindexer après ajout de fichiers dans donnees/ : lancez ./indexer.sh"
echo ""
