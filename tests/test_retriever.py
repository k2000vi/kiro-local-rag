"""Tests unitaires du formatage de contexte et de sources du retriever."""

from __future__ import annotations

from uuid import uuid4

from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import ExtraitTrouve
from kiro_local_rag.ollama_client import ErreurRerankerOllama
from kiro_local_rag.retriever import (
    construire_contexte_prompt,
    construire_url_source,
    formater_pied_sources,
    rechercher_extraits,
)


def _extrait(
    corpus: str,
    source: str,
    type_source: str,
    metadonnees: dict[str, object],
) -> ExtraitTrouve:
    return ExtraitTrouve(
        id_extrait=1,
        id_document=uuid4(),
        nom_corpus=corpus,
        source=source,
        type_source=type_source,
        titre=source,
        ordre=1,
        similarite_vec=0.9,
        score_fts=0.2,
        score_rrf=0.015,
        contenu="[Section : Intro]\nTexte utile.",
        metadonnees=metadonnees,
    )


def test_formatage_sources_pdf_et_markdown_multi_corpus() -> None:
    extraits = [
        _extrait("corpus_a", "guide.md", "markdown", {"section": "Démarrage", "ligne_debut": 12}),
        _extrait("corpus_b", "manuel.pdf", "pdf", {"section": "Page 4", "page": 4}),
    ]
    contexte = construire_contexte_prompt("Comment démarrer ?", extraits)
    assert 'corpus="corpus_a" source="corpus_a/guide.md" section="Démarrage" ligne="12"' in contexte
    assert 'corpus="corpus_b" source="corpus_b/manuel.pdf" section="Page 4" page="4"' in contexte
    assert "[Section : Intro]" not in contexte

    pied = formater_pied_sources(extraits)
    assert "`corpus_a/guide.md:12` (*Démarrage*)" in pied
    assert "`corpus_b/manuel.pdf (p. 4)` (*Page 4*)" in pied

    pied_liens = formater_pied_sources(extraits, url_base_sources="http://127.0.0.1:11435/")
    assert (
        "[corpus_a/guide.md:12](http://127.0.0.1:11435/sources/corpus_a/guide.md#L12)" in pied_liens
    )
    assert (
        "[corpus_b/manuel.pdf (p. 4)](http://127.0.0.1:11435/sources/corpus_b/manuel.pdf#page=4)"
        in pied_liens
    )


def test_construire_url_source_encode_espaces_accents_et_sous_dossiers() -> None:
    ext = _extrait(
        "notes_équipe",
        "sous dossier/procédure v2.md",
        "markdown",
        {"section": "Installation", "ligne_debut": 8},
    )
    url = construire_url_source(ext, "http://127.0.0.1:11435")
    assert (
        url
        == "http://127.0.0.1:11435/sources/notes_%C3%A9quipe/sous%20dossier/proc%C3%A9dure%20v2.md#L8"
    )


def test_construire_contexte_echappe_attributs_xml() -> None:
    ext = _extrait(
        "corpus_a",
        'guide "v1".md',
        "markdown",
        {"section": 'Option "rapide" <beta>', "ligne_debut": 3},
    )
    contexte = construire_contexte_prompt("Question ?", [ext])
    assert 'source="guide &quot;v1&quot;.md"' in contexte
    assert 'section="Option &quot;rapide&quot; &lt;beta&gt;"' in contexte


def test_rechercher_extraits_repli_sur_rrf_si_reranker_echoue(
    monkeypatch: object,
) -> None:
    ext1 = _extrait("demo", "a.md", "markdown", {"section": "S1"})
    ext2 = _extrait("demo", "b.md", "markdown", {"section": "S2"})

    class FauxClient:
        def generer_embeddings(self, textes: list[str], modele: str) -> list[list[float]]:
            return [[0.1] * 1024 for _ in textes]

        def scorer_pertinence(self, question: str, document: str, modele: str) -> float:
            raise ErreurRerankerOllama("logits uniformes")

    class FausseConnexion:
        def __enter__(self) -> FausseConnexion:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    import kiro_local_rag.retriever as mod_retriever

    monkeypatch.setattr(mod_retriever, "ouvrir_connexion", lambda *a, **kw: FausseConnexion())  # type: ignore[attr-defined]
    monkeypatch.setattr(mod_retriever, "rechercher_hybride", lambda **kw: [ext1, ext2])  # type: ignore[attr-defined]

    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd", RAG_ENABLE_RERANK=True)
    extraits, rerank_ok, avertissement = rechercher_extraits(
        question="test",
        nom_corpus="demo",
        parametres=cfg,
        client_ollama=FauxClient(),  # type: ignore[arg-type]
        top_k=1,
    )
    assert len(extraits) == 1
    assert extraits[0].source == "a.md"
    assert rerank_ok is False
    assert avertissement == "logits uniformes"
