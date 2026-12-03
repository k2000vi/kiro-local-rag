"""Configuration typée et validée de kiro-local-rag via Pydantic Settings."""

from __future__ import annotations

from psycopg.conninfo import make_conninfo
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ParametresRAG(BaseSettings):
    """Paramètres locaux chargés depuis l'environnement et le fichier `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    ollama_base_url: str = Field(default="http://ollama:11434", alias="OLLAMA_BASE_URL")
    ollama_num_thread: int = Field(default=0, ge=0, le=128, alias="OLLAMA_NUM_THREAD")
    ollama_context_length: int = Field(
        default=4096, ge=1024, le=131072, alias="OLLAMA_CONTEXT_LENGTH"
    )
    ollama_keep_alive: str = Field(default="5m", alias="OLLAMA_KEEP_ALIVE")

    modele_embedding: str = Field(default="bge-m3", min_length=1, alias="RAG_MODEL_EMBED")
    modele_generation: str = Field(default="qwen3:4b", min_length=1, alias="RAG_MODEL_GEN")
    modele_rerank: str = Field(default="qwen3:1.7b", min_length=1, alias="RAG_MODEL_RERANK")
    activer_rerank: bool = Field(default=False, alias="RAG_ENABLE_RERANK")
    candidats_rerank: int = Field(default=6, ge=2, le=30, alias="RAG_RERANK_CANDIDATES")
    top_k_defaut: int = Field(default=3, ge=1, le=20, alias="RAG_TOP_K")
    delai_http_s: float = Field(default=300.0, gt=0.0, alias="RAG_HTTP_TIMEOUT")

    rag_api_host: str = Field(default="127.0.0.1", alias="RAG_API_HOST")
    rag_api_port: int = Field(default=11435, ge=1, le=65535, alias="RAG_API_PORT")

    rag_pg_host: str = Field(default="127.0.0.1", alias="RAG_PG_HOST")
    rag_pg_port: int = Field(default=5433, ge=1, le=65535, alias="RAG_PG_PORT")
    rag_pg_db: str = Field(default="rag_local", min_length=1, alias="RAG_PG_DB")
    rag_pg_user: str = Field(default="rag_user", min_length=1, alias="RAG_PG_USER")
    rag_pg_password: str = Field(default="", alias="RAG_PG_PASSWORD")

    taille_chunk_cible: int = Field(default=1500, ge=200, le=8000, alias="RAG_CHUNK_SIZE")
    chevauchement_chunk: int = Field(default=200, ge=0, le=1000, alias="RAG_CHUNK_OVERLAP")
    dossier_donnees: str = Field(default="donnees", min_length=1, alias="RAG_DATA_DIR")

    @model_validator(mode="after")
    def _valider_coherence(self) -> ParametresRAG:
        """Vérifie la cohérence des bornes de découpage et du schéma d'URL Ollama."""
        url = self.ollama_base_url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise ValueError(
                "OLLAMA_BASE_URL doit commencer par 'http://' ou 'https://' "
                f"(valeur reçue : '{self.ollama_base_url}')."
            )
        self.ollama_base_url = url

        if self.chevauchement_chunk >= self.taille_chunk_cible:
            raise ValueError(
                "RAG_CHUNK_OVERLAP doit être strictement inférieur à RAG_CHUNK_SIZE "
                f"({self.chevauchement_chunk} >= {self.taille_chunk_cible})."
            )
        return self

    @property
    def url_ollama(self) -> str:
        """Retourne l'URL de base normalisée de l'API Ollama."""
        return self.ollama_base_url

    @property
    def dsn_postgresql(self) -> str:
        """Construit une chaîne de connexion PostgreSQL sûre (échappement géré par psycopg)."""
        if not self.rag_pg_password.strip():
            raise ValueError(
                "RAG_PG_PASSWORD est vide. Exécutez installer.bat ou installer.sh "
                "pour générer .env avec un mot de passe PostgreSQL aléatoire."
            )
        return make_conninfo(
            host=self.rag_pg_host,
            port=self.rag_pg_port,
            dbname=self.rag_pg_db,
            user=self.rag_pg_user,
            password=self.rag_pg_password,
            connect_timeout=5,
        )
