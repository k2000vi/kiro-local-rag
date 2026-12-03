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
  docker rm -f kiro-rag-setup >/dev/null 2>&1 || true
}
trap nettoyer EXIT

echo "[1/5] Analyse du matériel local..."
sh "$RACINE/scripts/detect_host.sh" "$FICHIER_SONDE" || true

echo "[2/5] Construction de l'image kiro-local-rag-api..."
docker build -f Dockerfile.rag-api -t kiro-local-rag-api:latest .

echo "[3/5] Configuration du profil optimal et génération de .env..."
OPT_TTY=""
START_FLAGS="-a"
if [ -t 0 ] && [ -t 1 ]; then
  OPT_TTY="-i -t"
  START_FLAGS="-a -i"
fi

docker rm -f kiro-rag-setup >/dev/null 2>&1 || true
# shellcheck disable=SC2086
docker create $OPT_TTY --name kiro-rag-setup \
  --user "$(id -u):$(id -g)" \
  --add-host=host.docker.internal:host-gateway \
  kiro-local-rag-api:latest \
  kiro-local-rag setup --sonde /tmp/sonde.json --env-existant /tmp/env_existant --sortie-env /tmp/env_sortie "$@" >/dev/null

if [ -f "$FICHIER_SONDE" ]; then
  docker cp "$FICHIER_SONDE" kiro-rag-setup:/tmp/sonde.json >/dev/null
fi
if [ -f "$RACINE/.env" ]; then
  docker cp "$RACINE/.env" kiro-rag-setup:/tmp/env_existant >/dev/null
fi

set +e
# shellcheck disable=SC2086
docker start $START_FLAGS kiro-rag-setup
CODE_SETUP="$?"
set -e

if [ "$CODE_SETUP" -eq 0 ]; then
  docker cp kiro-rag-setup:/tmp/env_sortie "$RACINE/.env" >/dev/null
  chmod 600 "$RACINE/.env" 2>/dev/null || true
fi
docker rm -f kiro-rag-setup >/dev/null 2>&1 || true

if [ "$CODE_SETUP" -ne 0 ]; then
  echo ""
  echo "Installation interrompue avant le démarrage des services."
  exit "$CODE_SETUP"
fi

echo ""
echo "[4/5] Démarrage de PostgreSQL (pgvector), Ollama et l'API RAG..."
docker compose up -d --build --wait --remove-orphans

echo ""
echo "[5/5] Téléchargement des modèles manquants et indexation initiale..."
docker compose exec -T rag-api kiro-local-rag pull-modeles
if [ -d "$RACINE/donnees" ]; then
  docker compose exec -T -u 0 rag-api sh -c 'rm -rf /app/donnees/* /app/donnees/.[!.]* /app/donnees/..?* 2>/dev/null || true'
  docker compose cp "$RACINE/donnees/." rag-api:/app/donnees >/dev/null
  docker compose exec -T -u 0 rag-api chown -R appuser:appuser /app/donnees
fi
docker compose exec -T rag-api kiro-local-rag indexer

echo ""
echo "Installation terminée."
echo "URL à renseigner dans Kiro v4.0 (connecteur LM Studio) : http://127.0.0.1:11435"
echo "Pour réindexer après ajout de fichiers dans donnees/ : lancez ./indexer.sh"
echo ""
