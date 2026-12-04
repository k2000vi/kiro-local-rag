"""Tests unitaires de l'API OpenAI-compatible Kiro v4.0 et de la CLI."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import kiro_local_rag.api as mod_api
import kiro_local_rag.cli as mod_cli
from kiro_local_rag.api import (
    MessageOpenAI,
    creer_application,
    extraire_question_et_historique,
    extraire_texte_contenu,
    resoudre_nom_corpus,
)
from kiro_local_rag.cli import construire_parseur, modele_deja_present, normaliser_nom_modele
from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import ErreurBaseRAG, ExtraitTrouve
from kiro_local_rag.ollama_client import ErreurOllama, MorceauStream
from kiro_local_rag.retriever import ReponseRAG


def _extrait_test() -> ExtraitTrouve:
    return ExtraitTrouve(
        id_extrait=1,
        id_document=uuid4(),
        nom_corpus="exemple_demarrage",
        source="guide.md",
        type_source="markdown",
        titre="Guide",
        ordre=1,
        similarite_vec=0.92,
        score_fts=0.3,
        score_rrf=0.016,
        contenu="[Section : Démarrage]\nContenu utile.",
        metadonnees={"section": "Démarrage", "ligne_debut": 5},
    )


def test_fonctions_utilitaires_api_et_cli() -> None:
    assert resoudre_nom_corpus("rag:notes") == "notes"
    assert resoudre_nom_corpus("rag:") == "tous"
    assert resoudre_nom_corpus("notes") == "notes"

    assert extraire_texte_contenu(None) == ""
    assert extraire_texte_contenu("  bonjour  ") == "bonjour"
    assert (
        extraire_texte_contenu(
            [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
                {"type": "text", "text": "Question multimodale"},
            ]
        )
        == "Question multimodale"
    )

    assert normaliser_nom_modele("bge-m3") == "bge-m3:latest"
    assert normaliser_nom_modele("qwen3:4b") == "qwen3:4b"
    assert modele_deja_present("bge-m3", ["bge-m3:latest", "qwen3:4b"]) is True
    assert modele_deja_present("qwen3:8b", ["bge-m3:latest", "qwen3:4b"]) is False

    parseur = construire_parseur()
    args = parseur.parse_args(["indexer", "--corpus", "demo", "--forcer"])
    assert args.commande == "indexer"
    assert args.corpus == "demo"
    assert args.forcer is True


def test_extraire_question_et_historique_nettoie_sources() -> None:
    messages = [
        MessageOpenAI(role="system", content="Instruction ignorée"),
        MessageOpenAI(role="user", content="Première question"),
        MessageOpenAI(
            role="assistant",
            content="Première réponse\n\n---\n**Sources consultées :**\n- `guide.md:5`",
        ),
        MessageOpenAI(role="user", content="Question de suivi"),
    ]
    question, historique = extraire_question_et_historique(messages)
    assert question == "Question de suivi"
    assert len(historique) == 2
    assert historique[1]["content"] == "Première réponse"


def test_endpoints_modeles_et_cors_kiro(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        mod_api,
        "lister_ids_modeles_rag",
        lambda _cfg: ["rag:exemple_demarrage", "rag:tous"],
    )
    cfg = ParametresRAG(
        _env_file=None,
        RAG_PG_PASSWORD="pwd",
        OLLAMA_CONTEXT_LENGTH=8192,
        RAG_MODEL_GEN="qwen3:8b",
    )
    client = TestClient(creer_application(cfg))

    r_health = client.get("/health", headers={"Origin": "null"})
    assert r_health.status_code == 200
    assert r_health.headers["access-control-allow-origin"] == "*"
    assert r_health.json()["context_length"] == 8192

    r_v1 = client.get("/v1/models")
    assert r_v1.status_code == 200
    assert [m["id"] for m in r_v1.json()["data"]] == ["rag:exemple_demarrage", "rag:tous"]

    r_lm_v0 = client.get("/api/v0/models")
    assert r_lm_v0.status_code == 200
    assert r_lm_v0.json()["data"][0]["max_context_length"] == 8192
    assert r_lm_v0.json()["data"][0]["loaded_context_length"] == 8192

    r_lm_v1 = client.get("/api/v1/models")
    assert r_lm_v1.status_code == 200
    assert r_lm_v1.json()["models"][0]["capabilities"]["trained_for_tool_use"] is False

    r_unload = client.post("/api/v1/models/unload")
    assert r_unload.status_code == 200
    assert r_unload.json() == {"ok": True}


def test_lister_ids_modeles_repli_si_base_indisponible(monkeypatch: pytest.MonkeyPatch) -> None:
    def echec(*_args: object, **_kwargs: object) -> None:
        raise ErreurBaseRAG("base arrêtée")

    monkeypatch.setattr(mod_api, "ouvrir_connexion", echec)
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    assert mod_api.lister_ids_modeles_rag(cfg) == ["rag:tous"]


def test_chat_completions_synchrone_temperature_null_et_multimodal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    capture: dict[str, object] = {}

    def faux_poser_question(**kwargs: object) -> ReponseRAG:
        capture.update(kwargs)
        return ReponseRAG(
            reponse="Voici la réponse sourcée.",
            extraits=[_extrait_test()],
            modele_utilise="qwen3:4b",
            rerank_applique=False,
        )

    monkeypatch.setattr(mod_api, "poser_question", faux_poser_question)
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = TestClient(creer_application(cfg))

    r = client.post(
        "/v1/chat/completions",
        json={
            "model": "rag:exemple_demarrage",
            "temperature": None,
            "stream": False,
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "Comment installer ?"}]}
            ],
        },
    )
    assert r.status_code == 200
    assert capture["nom_corpus"] == "exemple_demarrage"
    assert capture["temperature"] == 0.1
    contenu = r.json()["choices"][0]["message"]["content"]
    assert "Voici la réponse sourcée." in contenu
    assert "**Sources consultées :**" in contenu
    assert "[guide.md:5](http://testserver/sources/exemple_demarrage/guide.md#L5)" in contenu

    # Un header Host externe forgé ne doit jamais injecter d'URL non locale dans les citations
    r_host_externe = client.post(
        "/v1/chat/completions",
        headers={"Host": "evil.example.com"},
        json={
            "model": "rag:exemple_demarrage",
            "stream": False,
            "messages": [{"role": "user", "content": "Test host"}],
        },
    )
    assert r_host_externe.status_code == 200
    contenu_securise = r_host_externe.json()["choices"][0]["message"]["content"]
    assert "evil.example.com" not in contenu_securise
    assert (
        "[guide.md:5](http://127.0.0.1:11435/sources/exemple_demarrage/guide.md#L5)"
        in contenu_securise
    )


def test_chat_completions_refuse_messages_sans_user() -> None:
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = TestClient(creer_application(cfg))
    r = client.post(
        "/v1/chat/completions",
        json={"model": "rag:tous", "messages": [{"role": "assistant", "content": "Bonjour"}]},
    )
    assert r.status_code == 400


def test_chat_completions_streaming_sse_usage_et_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def faux_stream(
        **_kwargs: object,
    ) -> tuple[
        list[ExtraitTrouve],
        str,
        bool,
        str | None,
        Iterator[MorceauStream],
    ]:
        def gen() -> Iterator[MorceauStream]:
            yield MorceauStream(texte="Réponse ")
            yield MorceauStream(
                texte="streamée.",
                termine=True,
                prompt_tokens=42,
                completion_tokens=8,
            )

        return [_extrait_test()], "qwen3:4b", False, None, gen()

    monkeypatch.setattr(mod_api, "poser_question_stream", faux_stream)
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = TestClient(creer_application(cfg))

    r = client.post(
        "/v1/chat/completions",
        json={
            "model": "rag:tous",
            "stream": True,
            "temperature": None,
            "messages": [{"role": "user", "content": "Explique le démarrage."}],
        },
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")

    lignes_data = [
        ligne.removeprefix("data: ") for ligne in r.text.splitlines() if ligne.startswith("data: ")
    ]
    assert lignes_data[-1] == "[DONE]"

    evenements = [json.loads(item) for item in lignes_data[:-1]]
    assert evenements[0]["choices"][0]["delta"]["role"] == "assistant"
    assert "role" not in evenements[1]["choices"][0]["delta"]
    texte_complet = "".join(ev["choices"][0]["delta"].get("content", "") for ev in evenements)
    assert "Réponse streamée." in texte_complet
    assert "**Sources consultées :**" in texte_complet
    assert "[guide.md:5](http://testserver/sources/exemple_demarrage/guide.md#L5)" in texte_complet

    dernier = evenements[-1]
    assert dernier["choices"][0]["finish_reason"] == "stop"
    assert dernier["usage"] == {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50}


def test_chat_completions_streaming_remonte_erreur_proprement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def faux_stream_err(**_kwargs: object) -> object:
        raise ErreurOllama("Ollama indisponible")

    monkeypatch.setattr(mod_api, "poser_question_stream", faux_stream_err)
    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd")
    client = TestClient(creer_application(cfg))

    r = client.post(
        "/v1/chat/completions",
        json={
            "model": "rag:tous",
            "stream": True,
            "messages": [{"role": "user", "content": "Test erreur"}],
        },
    )
    assert r.status_code == 200
    assert "[Erreur RAG local] Ollama indisponible" in r.text
    assert "data: [DONE]" in r.text


def test_health_verifier_et_chat_synchrone_stream_null_et_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FauxClient:
        def __init__(self, joignable: bool) -> None:
            self._joignable = joignable

        def __enter__(self) -> FauxClient:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def est_joignable(self, delai_s: float = 3.0) -> bool:
            return self._joignable

    monkeypatch.setattr(mod_api, "verifier_sante_base", lambda _cfg: True)
    monkeypatch.setattr(mod_api, "_creer_client_ollama", lambda _cfg: FauxClient(False))

    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd", OLLAMA_CONTEXT_LENGTH=4096)
    client = TestClient(creer_application(cfg))

    r_degrade = client.get("/health?verifier=true")
    assert r_degrade.status_code == 200
    assert r_degrade.json()["status"] == "degrade"
    assert r_degrade.json()["base_ok"] is True
    assert r_degrade.json()["ollama_ok"] is False

    monkeypatch.setattr(mod_api, "_creer_client_ollama", lambda _cfg: FauxClient(True))
    r_ok = client.get("/health?verifier=true")
    assert r_ok.json()["status"] == "ok"

    # stream: null toléré + historique borné à 600 caractères en contexte 4096 + 503 sur erreur
    capture: dict[str, object] = {}

    def faux_poser_err(**kwargs: object) -> object:
        capture.update(kwargs)
        raise ErreurOllama("timeout ollama")

    monkeypatch.setattr(mod_api, "poser_question", faux_poser_err)
    r_err = client.post(
        "/v1/chat/completions",
        json={
            "model": "rag:tous",
            "stream": None,
            "messages": [
                {"role": "user", "content": "x" * 900},
                {"role": "assistant", "content": "réponse"},
                {"role": "user", "content": "suite"},
            ],
        },
    )
    assert r_err.status_code == 503
    historique = capture["historique"]
    assert isinstance(historique, list)
    assert len(historique[0]["content"]) <= 603


def test_cli_pull_modeles_deduplique_et_validation_env(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    telecharges: list[str] = []

    class FauxClient:
        def __enter__(self) -> FauxClient:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def lister_modeles(self) -> list[str]:
            return ["bge-m3:latest"]

        def telecharger_modele(self, modele: str, sur_progression: object = None) -> None:
            telecharges.append(modele)

    cfg = ParametresRAG(
        _env_file=None,
        RAG_PG_PASSWORD="pwd",
        RAG_MODEL_EMBED="bge-m3",
        RAG_MODEL_GEN="qwen3:1.7b",
        RAG_MODEL_RERANK="qwen3:1.7b",
        RAG_ENABLE_RERANK=True,
    )
    monkeypatch.setattr(mod_cli, "ParametresRAG", lambda: cfg)
    monkeypatch.setattr(mod_cli, "_creer_client", lambda _cfg: FauxClient())

    assert mod_cli.main(["pull-modeles"]) == 0
    assert telecharges == ["qwen3:1.7b"]

    # Vérifie la remontée propre d'une erreur .env invalide dans main()
    monkeypatch.setattr(
        mod_cli,
        "ParametresRAG",
        lambda: ParametresRAG(_env_file=None, OLLAMA_BASE_URL="url_invalide"),
    )
    assert mod_cli.main(["statut"]) == 1
    assert "Configuration .env invalide" in capsys.readouterr().err


def test_consulter_source_html_brut_pdf_et_securite(tmp_path: Path) -> None:
    dossier_corpus = tmp_path / "demo" / "sous_dossier"
    dossier_corpus.mkdir(parents=True)
    (dossier_corpus / "note.md").write_text(
        "# Titre\n\n## Section\n\n<script>alert(1)</script>\n",
        encoding="utf-8",
    )
    (tmp_path / "demo" / "notes.txt").write_text("Ligne 1\nLigne 2\n", encoding="utf-8")
    (tmp_path / "demo" / "manuel.pdf").write_bytes(b"%PDF-1.4\n%test\n")
    (tmp_path / "demo" / "secret.py").write_text("SECRET = 'x'\n", encoding="utf-8")
    (tmp_path / ".env").write_text("RAG_PG_PASSWORD=secret\n", encoding="utf-8")

    cfg = ParametresRAG(_env_file=None, RAG_PG_PASSWORD="pwd", RAG_DATA_DIR=str(tmp_path))
    client = TestClient(creer_application(cfg))

    # Consultation HTML document (par défaut pour .md) : titres, ancres L<n>, anti-XSS, CSP
    r_html = client.get("/sources/demo/sous_dossier/note.md")
    assert r_html.status_code == 200
    assert r_html.headers["content-type"].startswith("text/html")
    assert r_html.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in r_html.headers["content-security-policy"]
    assert '<h1 id="L1">Titre</h1>' in r_html.text
    assert '<h2 id="L3">Section</h2>' in r_html.text
    assert '<p id="L5">&lt;script&gt;alert(1)&lt;/script&gt;</p>' in r_html.text
    assert "<script>alert(1)</script>" not in r_html.text
    assert 'href="?vue=lignes"' in r_html.text

    # Bascule vue lignes (?vue=lignes) sur .md et vue lignes par défaut sur .txt
    r_lignes = client.get("/sources/demo/sous_dossier/note.md?vue=lignes")
    assert r_lignes.status_code == 200
    assert '<tr id="L1">' in r_lignes.text
    assert 'href="?vue=doc"' in r_lignes.text

    r_txt = client.get("/sources/demo/notes.txt")
    assert r_txt.status_code == 200
    assert '<tr id="L2">' in r_txt.text

    # Consultation texte brut (?brut=1)
    r_brut = client.get("/sources/demo/sous_dossier/note.md?brut=1")
    assert r_brut.status_code == 200
    assert r_brut.headers["content-type"].startswith("text/plain")
    assert "# Titre\n\n## Section" in r_brut.text

    # Consultation PDF inline
    r_pdf = client.get("/sources/demo/manuel.pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert "inline" in r_pdf.headers.get("content-disposition", "")
    assert r_pdf.content.startswith(b"%PDF-1.4")

    # Protections anti path-traversal, fichiers cachés, extensions interdites et 404
    assert client.get("/sources/demo/%2e%2e/.env").status_code == 400
    assert client.get("/sources/%2e%2e/.env").status_code == 400
    assert client.get("/sources/demo/secret.py").status_code == 400
    assert client.get("/sources/demo/inexistant.md").status_code == 404
