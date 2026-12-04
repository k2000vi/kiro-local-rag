"""Moteur pur de détection de profil matériel et de génération du fichier `.env`."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from pathlib import Path

MOTS_CLES_EMBEDDING = ("embed", "bge-", "e5-", "minilm", "nomic-embed", "mxbai-embed")


@dataclass(frozen=True)
class ProfilMateriel:
    """Paramètres de modèle et de contexte associés à une configuration matérielle."""

    identifiant: str
    libelle: str
    description: str
    modele_generation: str
    modele_embedding: str
    modele_rerank: str
    activer_rerank: bool
    candidats_rerank: int
    top_k: int
    chunk_size: int
    chunk_overlap: int
    context_length: int
    max_loaded_models: int
    ollama_mem_limit: str
    latence_estimee: str


PROFILS_DISPONIBLES: dict[str, ProfilMateriel] = {
    "cpu-eco": ProfilMateriel(
        identifiant="cpu-eco",
        libelle="CPU Éco (8 Go RAM)",
        description="Modèle léger sans reranking pour machines modestes ou WSL2 limité.",
        modele_generation="qwen3:1.7b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=False,
        candidats_rerank=4,
        top_k=3,
        chunk_size=1200,
        chunk_overlap=150,
        context_length=4096,
        max_loaded_models=1,
        ollama_mem_limit="5g",
        latence_estimee="5 à 15 s",
    ),
    "cpu-equilibre": ProfilMateriel(
        identifiant="cpu-equilibre",
        libelle="CPU Équilibré (16 Go RAM)",
        description="Bon compromis qualité/vitesse sur CPU sans reranking séquentiel.",
        modele_generation="qwen3:4b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=False,
        candidats_rerank=6,
        top_k=3,
        chunk_size=1500,
        chunk_overlap=200,
        context_length=4096,
        max_loaded_models=2,
        ollama_mem_limit="10g",
        latence_estimee="10 à 20 s",
    ),
    "cpu-confort": ProfilMateriel(
        identifiant="cpu-confort",
        libelle="CPU Confort (32 Go+ RAM)",
        description="Modèle 8B sur gros CPU avec contexte 8k (reranking désactivé par défaut).",
        modele_generation="qwen3:8b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=False,
        candidats_rerank=6,
        top_k=3,
        chunk_size=1800,
        chunk_overlap=200,
        context_length=8192,
        max_loaded_models=2,
        ollama_mem_limit="16g",
        latence_estimee="15 à 25 s",
    ),
    "apple-16": ProfilMateriel(
        identifiant="apple-16",
        libelle="Apple Silicon 16 Go (Ollama natif Metal)",
        description="Accélération Metal native avec Qwen 3 8B et reranking rapide.",
        modele_generation="qwen3:8b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=True,
        candidats_rerank=6,
        top_k=4,
        chunk_size=1800,
        chunk_overlap=200,
        context_length=8192,
        max_loaded_models=3,
        ollama_mem_limit="12g",
        latence_estimee="3 à 8 s",
    ),
    "apple-32": ProfilMateriel(
        identifiant="apple-32",
        libelle="Apple Silicon 24-32 Go+ (Ollama natif Metal)",
        description="Accélération Metal native avec Qwen 3.5 9B et reranking 8 candidats.",
        modele_generation="qwen3.5:9b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=True,
        candidats_rerank=8,
        top_k=4,
        chunk_size=1800,
        chunk_overlap=200,
        context_length=8192,
        max_loaded_models=3,
        ollama_mem_limit="18g",
        latence_estimee="3 à 10 s",
    ),
    "gpu-8g": ProfilMateriel(
        identifiant="gpu-8g",
        libelle="GPU NVIDIA 6-8 Go VRAM",
        description="Inférence GPU rapide sans reranking pour éviter le swap VRAM.",
        modele_generation="qwen3:8b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=False,
        candidats_rerank=6,
        top_k=3,
        chunk_size=1800,
        chunk_overlap=200,
        context_length=8192,
        max_loaded_models=2,
        ollama_mem_limit="12g",
        latence_estimee="2 à 5 s",
    ),
    "gpu-12g": ProfilMateriel(
        identifiant="gpu-12g",
        libelle="GPU NVIDIA 12 Go+ VRAM",
        description="Qualité maximale avec Qwen 3.5 9B/14B et reranking activé.",
        modele_generation="qwen3.5:9b",
        modele_embedding="bge-m3",
        modele_rerank="qwen3:1.7b",
        activer_rerank=True,
        candidats_rerank=8,
        top_k=4,
        chunk_size=1800,
        chunk_overlap=200,
        context_length=8192,
        max_loaded_models=3,
        ollama_mem_limit="16g",
        latence_estimee="2 à 6 s",
    ),
}

ORDRE_PROFILS = [
    "cpu-eco",
    "cpu-equilibre",
    "cpu-confort",
    "apple-16",
    "apple-32",
    "gpu-8g",
    "gpu-12g",
]


@dataclass(frozen=True)
class InfosMateriel:
    """Faits matériels collectés sur le poste hôte et complétés par le test Docker."""

    os_nom: str = "linux"
    architecture: str = "x86_64"
    coeurs_physiques: int = 4
    coeurs_logiques: int = 8
    ram_totale_go: float = 16.0
    ram_docker_go: float | None = None
    gpu_nvidia: bool = False
    gpu_nom: str = ""
    gpu_vram_go: float = 0.0
    docker_gpu_disponible: bool = False
    ollama_natif_detecte: bool = False
    ollama_natif_joignable_docker: bool = False
    modeles_natifs: list[str] = field(default_factory=list)

    @property
    def est_apple_silicon(self) -> bool:
        """Retourne `True` sur macOS ARM64 (M1/M2/M3/M4)."""
        return self.os_nom.lower() == "darwin" and self.architecture.lower() in {
            "arm64",
            "aarch64",
        }


@dataclass(frozen=True)
class RecommandationInstallation:
    """Configuration recommandée prête à être écrite dans `.env`."""

    profil: ProfilMateriel
    mode_ollama: str
    ollama_base_url: str
    num_thread: int
    ollama_cpus: str
    ollama_mem_limit: str
    modele_generation: str
    modeles_compatibles_detectes: list[str] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)


def filtrer_modeles_generation_compatibles(modeles: list[str]) -> list[str]:
    """Filtre les modèles Ollama de génération réutilisables (exclut les embeddings)."""
    compatibles: list[str] = []
    for nom in sorted({m.strip() for m in modeles if m and m.strip()}):
        minuscule = nom.lower()
        if any(cle in minuscule for cle in MOTS_CLES_EMBEDDING):
            continue
        compatibles.append(nom)
    return compatibles


def _calculer_mem_limit_docker(profil: ProfilMateriel, infos: InfosMateriel) -> str:
    """Borne la limite mémoire Docker d'Ollama pour préserver l'OS et PostgreSQL."""
    cible_go = int(profil.ollama_mem_limit.rstrip("gG"))
    ram_dispo = infos.ram_docker_go if infos.ram_docker_go else infos.ram_totale_go
    # Conserver au moins 2 Go pour PostgreSQL, FastAPI et le système
    plafond_go = max(int(ram_dispo - 2.5), 3)
    retenu = min(cible_go, plafond_go)
    return f"{retenu}g"


def _calculer_threads_et_cpus(
    profil: ProfilMateriel,
    mode_ollama: str,
    infos: InfosMateriel,
) -> tuple[int, str]:
    """Calcule `OLLAMA_NUM_THREAD` et `OLLAMA_CPUS` selon le matériel."""
    phys = max(infos.coeurs_physiques, 2)
    logiques = max(infos.coeurs_logiques, phys)

    # Sur GPU ou Apple Silicon natif, 0 laisse Ollama optimiser automatiquement
    if mode_ollama == "ollama-gpu" or (mode_ollama == "natif" and infos.est_apple_silicon):
        return 0, f"{min(max(phys, 4), 8):.1f}"
    if mode_ollama == "natif" and infos.gpu_nvidia and infos.gpu_vram_go >= 5.5:
        return 0, f"{min(max(phys, 4), 8):.1f}"

    threads = min(phys, 4) if profil.identifiant == "cpu-eco" else min(phys, 8)
    cpus = min(max(threads + 1, 2), max(logiques - 1, 2), 12)
    return threads, f"{cpus:.1f}"


def recommander_installation(
    infos: InfosMateriel,
    forcer_mode_ollama: str | None = None,
    forcer_profil: str | None = None,
) -> RecommandationInstallation:
    """Calcule le meilleur moteur Ollama et le profil matériel adapté au poste."""
    avertissements: list[str] = []

    if forcer_mode_ollama in {"natif", "ollama-gpu", "ollama-cpu"}:
        mode_ollama = forcer_mode_ollama
    elif infos.ollama_natif_detecte and infos.ollama_natif_joignable_docker:
        mode_ollama = "natif"
    elif infos.gpu_nvidia and infos.gpu_vram_go >= 5.5 and infos.docker_gpu_disponible:
        mode_ollama = "ollama-gpu"
    else:
        mode_ollama = "ollama-cpu"

    if infos.ollama_natif_detecte and not infos.ollama_natif_joignable_docker:
        avertissements.append(
            "Un serveur Ollama natif tourne sur ce poste mais n'est pas joignable depuis "
            "Docker (host.docker.internal:11434 bloqué)."
        )

    if infos.est_apple_silicon and mode_ollama != "natif":
        avertissements.append(
            "Sur Mac Apple Silicon, Docker s'exécute sans accélération GPU Metal. "
            "Installer Ollama natif sur macOS multiplie les performances par 5 à 10."
        )

    if (
        infos.gpu_nvidia
        and infos.gpu_vram_go >= 5.5
        and not infos.docker_gpu_disponible
        and mode_ollama == "ollama-cpu"
    ):
        avertissements.append(
            "GPU NVIDIA détecté mais le runtime GPU Docker n'est pas disponible. "
            "Activez NVIDIA Container Toolkit ou utilisez Ollama natif pour profiter du GPU."
        )

    ram_effective = infos.ram_totale_go
    if mode_ollama != "natif" and infos.ram_docker_go and infos.ram_docker_go > 0:
        ram_effective = min(infos.ram_totale_go, infos.ram_docker_go)
        if infos.os_nom.lower() == "windows" and infos.ram_docker_go < (infos.ram_totale_go * 0.65):
            avertissements.append(
                f"Docker/WSL2 ne dispose que de {infos.ram_docker_go:.1f} Go sur les "
                f"{infos.ram_totale_go:.1f} Go du PC. Augmentez 'memory=' dans .wslconfig "
                "si vous souhaitez un profil supérieur."
            )

    if forcer_profil and forcer_profil in PROFILS_DISPONIBLES:
        profil = PROFILS_DISPONIBLES[forcer_profil]
        modele_gen = profil.modele_generation
    else:
        profil, modele_gen = _selectionner_profil_auto(infos, mode_ollama, ram_effective)

    ollama_base_url = (
        "http://host.docker.internal:11434" if mode_ollama == "natif" else "http://ollama:11434"
    )
    num_thread, ollama_cpus = _calculer_threads_et_cpus(profil, mode_ollama, infos)
    mem_limit = _calculer_mem_limit_docker(profil, infos)
    compatibles = (
        filtrer_modeles_generation_compatibles(infos.modeles_natifs)
        if mode_ollama == "natif"
        else []
    )

    return RecommandationInstallation(
        profil=profil,
        mode_ollama=mode_ollama,
        ollama_base_url=ollama_base_url,
        num_thread=num_thread,
        ollama_cpus=ollama_cpus,
        ollama_mem_limit=mem_limit,
        modele_generation=modele_gen,
        modeles_compatibles_detectes=compatibles,
        avertissements=avertissements,
    )


def _selectionner_profil_auto(
    infos: InfosMateriel,
    mode_ollama: str,
    ram_effective: float,
) -> tuple[ProfilMateriel, str]:
    """Choisit automatiquement le profil optimal et son modèle de génération."""
    if infos.est_apple_silicon and mode_ollama == "natif":
        if infos.ram_totale_go >= 23.0:
            p = PROFILS_DISPONIBLES["apple-32"]
            return p, p.modele_generation
        if infos.ram_totale_go >= 14.0:
            p = PROFILS_DISPONIBLES["apple-16"]
            return p, p.modele_generation
        p = PROFILS_DISPONIBLES["cpu-eco"]
        return p, p.modele_generation

    gpu_actif = (
        infos.gpu_nvidia
        and infos.gpu_vram_go >= 5.5
        and (mode_ollama == "ollama-gpu" or mode_ollama == "natif")
    )
    if gpu_actif:
        if infos.gpu_vram_go >= 11.5:
            p = PROFILS_DISPONIBLES["gpu-12g"]
            modele = "qwen3:14b" if infos.gpu_vram_go >= 15.5 else "qwen3.5:9b"
            return p, modele
        p = PROFILS_DISPONIBLES["gpu-8g"]
        modele = "qwen3:8b" if infos.gpu_vram_go >= 7.5 else "qwen3:4b"
        return p, modele

    if ram_effective >= 22.0:
        p = PROFILS_DISPONIBLES["cpu-confort"]
        return p, p.modele_generation
    if ram_effective >= 11.0:
        p = PROFILS_DISPONIBLES["cpu-equilibre"]
        return p, p.modele_generation
    p = PROFILS_DISPONIBLES["cpu-eco"]
    return p, p.modele_generation


def lire_mot_de_passe_existant(chemin_env: Path) -> str | None:
    """Récupère `RAG_PG_PASSWORD` d'un `.env` existant pour préserver un volume Postgres actif."""
    if not chemin_env.exists():
        return None
    for ligne in chemin_env.read_text(encoding="utf-8", errors="replace").splitlines():
        propre = ligne.strip()
        if not propre or propre.startswith("#") or "=" not in propre:
            continue
        cle, valeur = propre.split("=", 1)
        if cle.strip() == "RAG_PG_PASSWORD":
            mdp = valeur.strip().strip('"').strip("'")
            if mdp:
                return mdp
    return None


def generer_mot_de_passe_aleatoire() -> str:
    """Génère un mot de passe aléatoire fort compatible `.env` et Docker Compose."""
    return secrets.token_urlsafe(24)


def generer_contenu_env(
    recommandation: RecommandationInstallation,
    mot_de_passe_pg: str,
    modele_generation_override: str | None = None,
) -> str:
    """Assemble le contenu complet du fichier `.env` prêt pour Docker Compose."""
    p = recommandation.profil
    compose_profiles = "" if recommandation.mode_ollama == "natif" else recommandation.mode_ollama
    modele_gen = (modele_generation_override or recommandation.modele_generation).strip()
    rerank_str = "true" if p.activer_rerank else "false"

    lignes = [
        "# Configuration locale générée automatiquement par kiro-local-rag setup.",
        "# Ne jamais partager ni commiter ce fichier.",
        "",
        f"COMPOSE_PROFILES={compose_profiles}",
        f"RAG_PROFIL={p.identifiant}",
        "TZ=Europe/Paris",
        "",
        f"OLLAMA_BASE_URL={recommandation.ollama_base_url}",
        f"OLLAMA_MEM_LIMIT={recommandation.ollama_mem_limit}",
        f"OLLAMA_CPUS={recommandation.ollama_cpus}",
        f"OLLAMA_NUM_THREAD={recommandation.num_thread}",
        f"OLLAMA_CONTEXT_LENGTH={p.context_length}",
        f"OLLAMA_MAX_LOADED_MODELS={p.max_loaded_models}",
        "OLLAMA_KEEP_ALIVE=5m",
        "OLLAMA_KV_CACHE_TYPE=q8_0",
        "",
        "RAG_PG_PORT=5433",
        "RAG_PG_MEM_LIMIT=2g",
        "RAG_PG_CPUS=2.0",
        "RAG_PG_DB=rag_local",
        "RAG_PG_USER=rag_user",
        f"RAG_PG_PASSWORD={mot_de_passe_pg}",
        "",
        f"RAG_MODEL_EMBED={p.modele_embedding}",
        f"RAG_MODEL_GEN={modele_gen}",
        f"RAG_MODEL_RERANK={p.modele_rerank}",
        f"RAG_ENABLE_RERANK={rerank_str}",
        f"RAG_RERANK_CANDIDATES={p.candidats_rerank}",
        f"RAG_TOP_K={p.top_k}",
        f"RAG_CHUNK_SIZE={p.chunk_size}",
        f"RAG_CHUNK_OVERLAP={p.chunk_overlap}",
        "RAG_HTTP_TIMEOUT=300",
        "",
        "RAG_API_PORT=11435",
        "RAG_API_MEM_LIMIT=1g",
        "RAG_API_CPUS=1.0",
        "",
    ]
    return "\n".join(lignes)
