#!/usr/bin/env sh
set -eu
export LC_ALL=C

SORTIE_JSON="${1:-.sonde_materiel.json}"

OS_RAW="$(uname -s 2>/dev/null || echo Linux)"
case "$OS_RAW" in
  Darwin) OS_NOM="darwin" ;;
  Linux)  OS_NOM="linux" ;;
  *)      OS_NOM="linux" ;;
esac

ARCH="$(uname -m 2>/dev/null || echo x86_64)"

COEURS_PHYS=4
COEURS_LOG=4
RAM_TOTALE_GO="16.0"

if [ "$OS_NOM" = "darwin" ]; then
  COEURS_PHYS="$(sysctl -n hw.physicalcpu 2>/dev/null || echo 4)"
  COEURS_LOG="$(sysctl -n hw.logicalcpu 2>/dev/null || echo "$COEURS_PHYS")"
  MEM_BYTES="$(sysctl -n hw.memsize 2>/dev/null || echo 17179869184)"
  RAM_TOTALE_GO="$(awk -v b="$MEM_BYTES" 'BEGIN { printf "%.1f", b / 1073741824 }')"
else
  COEURS_LOG="$(nproc 2>/dev/null || echo 4)"
  COEURS_PHYS="$(lscpu -p=CORE 2>/dev/null | grep -v '^#' | sort -u | wc -l | tr -d ' ' || echo "$COEURS_LOG")"
  if [ -z "$COEURS_PHYS" ] || [ "$COEURS_PHYS" = "0" ]; then
    COEURS_PHYS="$COEURS_LOG"
  fi
  MEM_KB="$(awk '/MemTotal:/ { print $2; exit }' /proc/meminfo 2>/dev/null || echo 16777216)"
  RAM_TOTALE_GO="$(awk -v k="$MEM_KB" 'BEGIN { printf "%.1f", k / 1048576 }')"
fi

RAM_DOCKER_JSON="null"
DOCKER_MEM="$(docker info --format '{{.MemTotal}}' 2>/dev/null || true)"
case "$DOCKER_MEM" in
  ''|*[!0-9]*) ;;
  *) RAM_DOCKER_JSON="$(awk -v b="$DOCKER_MEM" 'BEGIN { printf "%.1f", b / 1073741824 }')" ;;
esac

GPU_NVIDIA="false"
GPU_NOM=""
GPU_VRAM_GO="0.0"
DOCKER_GPU_DISPO="false"

if command -v nvidia-smi >/dev/null 2>&1; then
  LIGNE_GPU="$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null | head -n 1 || true)"
  if [ -n "$LIGNE_GPU" ]; then
    GPU_NOM="$(printf '%s' "$LIGNE_GPU" | cut -d',' -f1 | sed 's/^[[:space:]]*//;s/[[:space:]]*$//;s/["\\]//g')"
    VRAM_MIB="$(printf '%s' "$LIGNE_GPU" | cut -d',' -f2 | tr -d '[:space:]')"
    case "$VRAM_MIB" in
      ''|*[!0-9.]*) ;;
      *)
        GPU_NVIDIA="true"
        GPU_VRAM_GO="$(awk -v m="$VRAM_MIB" 'BEGIN { printf "%.1f", m / 1024 }')"
        ;;
    esac
  fi
fi

if [ "$GPU_NVIDIA" = "true" ]; then
  RUNTIMES="$(docker info --format '{{json .Runtimes}}' 2>/dev/null || true)"
  if printf '%s' "$RUNTIMES" | grep -qi "nvidia"; then
    DOCKER_GPU_DISPO="true"
  fi
fi

OLLAMA_NATIF="false"
if command -v curl >/dev/null 2>&1; then
  if curl -fsS --max-time 2 "http://127.0.0.1:11434/api/tags" >/dev/null 2>&1; then
    OLLAMA_NATIF="true"
  fi
fi

cat > "$SORTIE_JSON" <<EOF
{
  "os_nom": "$OS_NOM",
  "architecture": "$ARCH",
  "coeurs_physiques": $COEURS_PHYS,
  "coeurs_logiques": $COEURS_LOG,
  "ram_totale_go": $RAM_TOTALE_GO,
  "ram_docker_go": $RAM_DOCKER_JSON,
  "gpu_nvidia": $GPU_NVIDIA,
  "gpu_nom": "$GPU_NOM",
  "gpu_vram_go": $GPU_VRAM_GO,
  "docker_gpu_disponible": $DOCKER_GPU_DISPO,
  "ollama_natif_detecte": $OLLAMA_NATIF,
  "ollama_natif_joignable_docker": false,
  "modeles_natifs": []
}
EOF
