"""Tests unitaires du client Ollama (embeddings, chat, options, reranking)."""

from __future__ import annotations

import json

import httpx
import pytest

from kiro_local_rag.ollama_client import (
    ClientOllama,
    ErreurOllama,
    ErreurRerankerOllama,
    calculer_probabilite_oui,
)


def test_calculer_probabilite_oui_discriminant() -> None:
    logprobs = [
        {
            "top_logprobs": [
                {"token": "yes", "logprob": -0.1},
                {"token": "no", "logprob": -3.0},
            ]
        }
    ]
    score = calculer_probabilite_oui(logprobs)
    assert 0.9 < score <= 1.0


def test_calculer_probabilite_oui_detecte_logits_uniformes() -> None:
    logprobs = [
        {
            "top_logprobs": [
                {"token": "a", "logprob": -1.0},
                {"token": "b", "logprob": -1.0},
                {"token": "c", "logprob": -1.0},
            ]
        }
    ]
    with pytest.raises(ErreurRerankerOllama, match="logits uniformes"):
        calculer_probabilite_oui(logprobs)


def test_generer_reponse_force_think_false_et_omet_num_thread_si_zero() -> None:
    charges_recues: list[dict[str, object]] = []

    def handler(requete: httpx.Request) -> httpx.Response:
        charges_recues.append(json.loads(requete.content.decode("utf-8")))
        return httpx.Response(200, json={"message": {"content": "Réponse locale."}})

    client_http = httpx.Client(
        base_url="http://ollama:11434",
        transport=httpx.MockTransport(handler),
    )
    with ClientOllama(
        url_base="http://ollama:11434",
        nb_threads=0,
        context_length=8192,
        keep_alive="10m",
        client_http=client_http,
    ) as client:
        reponse = client.generer_reponse("Système", "Question", modele="qwen3:4b")

    assert reponse == "Réponse locale."
    assert len(charges_recues) == 1
    charge = charges_recues[0]
    assert charge["think"] is False
    assert charge["keep_alive"] == "10m"
    assert charge["options"] == {"num_ctx": 8192, "temperature": 0.1}


def test_generer_embeddings_inclut_num_thread_si_positif() -> None:
    charges_recues: list[dict[str, object]] = []

    def handler(requete: httpx.Request) -> httpx.Response:
        charges_recues.append(json.loads(requete.content.decode("utf-8")))
        return httpx.Response(200, json={"embeddings": [[0.1] * 1024]})

    client_http = httpx.Client(
        base_url="http://ollama:11434",
        transport=httpx.MockTransport(handler),
    )
    with ClientOllama(nb_threads=4, client_http=client_http) as client:
        vecteurs = client.generer_embeddings(["bonjour"], modele="bge-m3")

    assert len(vecteurs) == 1
    assert len(vecteurs[0]) == 1024
    assert charges_recues[0]["options"] == {"num_thread": 4}


def test_generer_reponse_stream_ok_et_erreur_ndjson() -> None:
    flux_ok = (
        json.dumps({"message": {"content": "Bon"}, "done": False})
        + "\n"
        + json.dumps(
            {
                "message": {"content": "jour"},
                "done": True,
                "prompt_eval_count": 12,
                "eval_count": 4,
            }
        )
        + "\n"
    )
    client_ok = httpx.Client(
        base_url="http://ollama:11434",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=flux_ok)),
    )
    with ClientOllama(client_http=client_ok) as client:
        morceaux = list(client.generer_reponse_stream("Sys", "Q", modele="qwen3:4b"))
    assert "".join(m.texte for m in morceaux) == "Bonjour"
    assert morceaux[-1].termine is True
    assert morceaux[-1].prompt_tokens == 12
    assert morceaux[-1].completion_tokens == 4

    flux_err = json.dumps({"error": "model 'inconnu' not found"}) + "\n"
    client_err = httpx.Client(
        base_url="http://ollama:11434",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=flux_err)),
    )
    with (
        ClientOllama(client_http=client_err) as client,
        pytest.raises(ErreurOllama, match="model 'inconnu' not found"),
    ):
        list(client.generer_reponse_stream("Sys", "Q", modele="inconnu"))


def test_telecharger_modele_suivi_progression() -> None:
    statuts: list[str] = []
    flux_pull = (
        json.dumps({"status": "pulling manifest"})
        + "\n"
        + json.dumps({"status": "pulling manifest"})
        + "\n"
        + json.dumps({"status": "success"})
        + "\n"
    )
    client_http = httpx.Client(
        base_url="http://ollama:11434",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=flux_pull)),
    )
    with ClientOllama(client_http=client_http) as client:
        client.telecharger_modele("bge-m3", sur_progression=statuts.append)
    assert statuts == ["pulling manifest", "success"]
