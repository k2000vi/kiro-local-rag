"""Tests unitaires de la configuration Pydantic `ParametresRAG`."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from kiro_local_rag.config import ParametresRAG


def test_parametres_defaut_et_normalisation_url() -> None:
    cfg = ParametresRAG(
        _env_file=None,
        OLLAMA_BASE_URL="http://host.docker.internal:11434/",
        RAG_PG_PASSWORD="secret_test_local",
    )
    assert cfg.url_ollama == "http://host.docker.internal:11434"
    assert cfg.modele_embedding == "bge-m3"
    assert cfg.modele_generation == "qwen3:4b"
    assert cfg.activer_rerank is False
    assert "password=secret_test_local" in cfg.dsn_postgresql


def test_dsn_refuse_mot_de_passe_vide() -> None:
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="")
    with pytest.raises(ValueError, match="RAG_PG_PASSWORD est vide"):
        _ = cfg.dsn_postgresql


def test_url_ollama_invalide_rejetee() -> None:
    with pytest.raises(ValidationError, match="OLLAMA_BASE_URL"):
        ParametresRAG(_env_file=None, OLLAMA_BASE_URL="ollama:11434")


def test_chevauchement_superieur_a_taille_rejete() -> None:
    with pytest.raises(ValidationError, match="RAG_CHUNK_OVERLAP"):
        ParametresRAG(_env_file=None, RAG_CHUNK_SIZE=300, RAG_CHUNK_OVERLAP=300)
