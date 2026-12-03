"""Tests unitaires de l'ingestion idempotente (.md, .txt, .pdf) et de la purge."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

import kiro_local_rag.ingest as mod_ingest
from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import ErreurBaseRAG
from kiro_local_rag.ingest import (
    ingester_dossier,
    lister_dossiers_corpus,
    lister_fichiers_supportes,
)


class _FauxCurseur:
    def __init__(self, etat: dict[str, Any]) -> None:
        self._etat = etat
        self._resultat: dict[str, Any] | None = None
        self.rowcount = 0

    def __enter__(self) -> _FauxCurseur:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, requete: str, params: tuple[Any, ...] = ()) -> None:
        sql = " ".join(requete.split()).upper()
        self._resultat = None
        self.rowcount = 0

        if self._etat.get("simuler_coupure_db") and "SELECT ID_DOCUMENT" in sql:
            raise psycopg.OperationalError("connexion fermée")

        if sql.startswith("SELECT ID_DOCUMENT, HASH_CONTENU FROM RAG.DOCUMENTS"):
            _, source = params
            doc = self._etat["docs"].get(source)
            if doc:
                self._resultat = {"id_document": doc["id_document"], "hash_contenu": doc["hash"]}
            return

        if sql.startswith("INSERT INTO RAG.DOCUMENTS"):
            _, source, type_source, titre, hash_contenu, _ = params
            existant = self._etat["docs"].get(source)
            id_doc = existant["id_document"] if existant else uuid4()
            self._etat["docs"][source] = {
                "id_document": id_doc,
                "type_source": type_source,
                "titre": titre,
                "hash": hash_contenu,
            }
            self._resultat = {"id_document": id_doc}
            return

        if sql.startswith("DELETE FROM RAG.DOCUMENTS WHERE ID_DOCUMENT = %S"):
            (id_doc,) = params
            for cle, val in list(self._etat["docs"].items()):
                if val["id_document"] == id_doc:
                    del self._etat["docs"][cle]
                    self.rowcount = 1
            return

        if sql.startswith("DELETE FROM RAG.EXTRAITS_BGE_M3"):
            (id_doc,) = params
            self._etat["extraits"][id_doc] = []
            return

    def executemany(self, _requete: str, lignes: list[tuple[Any, ...]]) -> None:
        for ligne in lignes:
            id_doc = ligne[0]
            self._etat["extraits"].setdefault(id_doc, []).append(ligne)

    def fetchone(self) -> dict[str, Any] | None:
        return self._resultat


class _FausseConnexion:
    def __init__(self, etat: dict[str, Any]) -> None:
        self._etat = etat

    def __enter__(self) -> _FausseConnexion:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def cursor(self) -> _FauxCurseur:
        return _FauxCurseur(self._etat)

    def transaction(self) -> _FausseConnexion:
        return self


class _FauxClientOllama:
    def __init__(self) -> None:
        self.appels_embed = 0

    def generer_embeddings(self, textes: list[str], modele: str) -> list[list[float]]:
        self.appels_embed += 1
        return [[0.1] * 1024 for _ in textes]


def test_lister_fichiers_supportes_et_dossiers_corpus(tmp_path: Path) -> None:
    corpus_ok = tmp_path / "notes"
    corpus_ok.mkdir()
    (corpus_ok / "a.md").write_text("# A\n", encoding="utf-8")
    (corpus_ok / "b.txt").write_text("B\n", encoding="utf-8")
    (corpus_ok / "c.pdf").write_bytes(b"%PDF-1.4")
    (corpus_ok / "ignore.docx").write_bytes(b"x")
    (corpus_ok / ".cache.md").write_text("# cache\n", encoding="utf-8")
    (corpus_ok / ".git").mkdir()
    (corpus_ok / ".git" / "x.md").write_text("# git\n", encoding="utf-8")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "README.md").write_text("racine", encoding="utf-8")

    dossiers = lister_dossiers_corpus(tmp_path)
    assert [d.name for d in dossiers] == ["notes"]

    fichiers = lister_fichiers_supportes(corpus_ok)
    assert [f.name for f in fichiers] == ["a.md", "b.txt", "c.pdf"]


def test_ingester_dossier_idempotent_vide_et_purge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    id_corpus = UUID("11111111-1111-1111-1111-111111111111")
    etat: dict[str, Any] = {"docs": {}, "extraits": {}}

    monkeypatch.setattr(mod_ingest, "ouvrir_connexion", lambda *a, **kw: _FausseConnexion(etat))
    monkeypatch.setattr(mod_ingest, "obtenir_ou_creer_corpus", lambda *a, **kw: id_corpus)
    monkeypatch.setattr(mod_ingest, "obtenir_id_corpus", lambda *a, **kw: id_corpus)

    def faux_supprimer(_conn: Any, _cid: UUID, presentes: set[str]) -> int:
        supprimes = 0
        for cle in list(etat["docs"].keys()):
            if cle not in presentes:
                del etat["docs"][cle]
                supprimes += 1
        return supprimes

    monkeypatch.setattr(mod_ingest, "supprimer_documents_absents", faux_supprimer)

    f1 = tmp_path / "doc1.md"
    f2 = tmp_path / "doc2.txt"
    f1.write_text("# Doc 1\n\nContenu initial.", encoding="utf-8")
    f2.write_text("Doc 2\n\nAutre contenu.", encoding="utf-8")

    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = _FauxClientOllama()

    # 1. Première ingestion : 2 documents créés
    r1 = ingester_dossier(tmp_path, "demo", cfg, client)  # type: ignore[arg-type]
    assert r1.documents_crees == 2
    assert r1.documents_supprimes == 0
    assert client.appels_embed == 2

    # 2. Ré-ingestion sans changement : 0 appel Ollama
    r2 = ingester_dossier(tmp_path, "demo", cfg, client)  # type: ignore[arg-type]
    assert r2.documents_ignores == 2
    assert r2.documents_crees == 0
    assert client.appels_embed == 2

    # 3. doc1 vidé (doit purger l'ancien enregistrement) et doc2 supprimé du disque
    f1.write_text("   \n", encoding="utf-8")
    f2.unlink()
    r3 = ingester_dossier(tmp_path, "demo", cfg, client)  # type: ignore[arg-type]
    assert r3.documents_supprimes == 2
    assert r3.documents_ignores == 1
    assert etat["docs"] == {}


def test_ingester_dossier_remonte_coupure_postgresql(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    id_corpus = UUID("11111111-1111-1111-1111-111111111111")
    etat: dict[str, Any] = {"docs": {}, "extraits": {}, "simuler_coupure_db": True}

    monkeypatch.setattr(mod_ingest, "ouvrir_connexion", lambda *a, **kw: _FausseConnexion(etat))
    monkeypatch.setattr(mod_ingest, "obtenir_ou_creer_corpus", lambda *a, **kw: id_corpus)

    (tmp_path / "doc.md").write_text("# Doc\n\nTexte.", encoding="utf-8")
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = _FauxClientOllama()

    with pytest.raises(ErreurBaseRAG, match="Connexion PostgreSQL interrompue"):
        ingester_dossier(tmp_path, "demo", cfg, client)  # type: ignore[arg-type]
