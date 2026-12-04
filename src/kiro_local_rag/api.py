"""Serveur FastAPI OpenAI-compatible pour brancher le RAG local dans Kiro v4.0.

Expose les corpus PostgreSQL `rag.corpus` comme modèles virtuels (`rag:<corpus>` et `rag:tous`)
sur `http://127.0.0.1:11435`. Dans Kiro v4.0, il suffit de renseigner cette URL dans le
connecteur LM Studio sans modifier Kiro ni toucher au port Ollama `11434`.
"""

from __future__ import annotations

import html
import json
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from kiro_local_rag import __version__
from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import (
    ErreurBaseRAG,
    lister_noms_corpus,
    ouvrir_connexion,
    verifier_sante_base,
)
from kiro_local_rag.extracteurs import EXTENSIONS_SUPPORTEES
from kiro_local_rag.ingest import DOSSIERS_IGNORES
from kiro_local_rag.ollama_client import ClientOllama, ErreurOllama
from kiro_local_rag.retriever import formater_pied_sources, poser_question, poser_question_stream

PREFIXE_MODELE_RAG = "rag:"
MARQUEUR_SOURCES = "\n\n---\n**Sources consultées :**"
HOTES_LOCAUX_AUTORISES = frozenset({"127.0.0.1", "localhost", "::1", "testserver"})


class MessageOpenAI(BaseModel):
    """Message entrant compatible OpenAI (texte simple, liste multimodale Kiro ou null)."""

    model_config = ConfigDict(extra="ignore")

    role: str
    content: str | list[dict[str, Any]] | None = ""


class RequeteChatCompletions(BaseModel):
    """Charge utile `POST /v1/chat/completions` validée par Pydantic."""

    model_config = ConfigDict(extra="ignore")

    model: str = Field(default="rag:tous", min_length=1)
    messages: list[MessageOpenAI] = Field(min_length=1)
    stream: bool | None = False
    # Kiro v4.0 envoie explicitement `temperature: null` quand la valeur par défaut est conservée
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_k: int | None = Field(default=None, ge=1, le=20)
    activer_rerank: bool | None = None


def extraire_texte_contenu(contenu: str | list[dict[str, Any]] | None) -> str:
    """Extrait le texte brut d'un champ `content` OpenAI (chaîne, blocs multimodaux ou null)."""
    if contenu is None:
        return ""
    if isinstance(contenu, str):
        return contenu.strip()
    morceaux: list[str] = []
    for bloc in contenu:
        if isinstance(bloc, dict) and bloc.get("type") == "text":
            texte = str(bloc.get("text", "")).strip()
            if texte:
                morceaux.append(texte)
    return "\n".join(morceaux).strip()


def _nettoyer_message_historique(texte: str, max_chars: int = 1000) -> str:
    """Retire le bloc `Sources consultées` et borne la taille pour préserver le contexte."""
    epure = texte.split(MARQUEUR_SOURCES, 1)[0].strip()
    if len(epure) > max_chars:
        return epure[:max_chars].rstrip() + "..."
    return epure


def resoudre_nom_corpus(identifiant_modele: str) -> str:
    """Convertit un identifiant de modèle (`rag:mon_corpus` ou `mon_corpus`) en nom de corpus."""
    propre = identifiant_modele.strip()
    if propre.startswith(PREFIXE_MODELE_RAG):
        nom = propre[len(PREFIXE_MODELE_RAG) :].strip()
        return nom or "tous"
    return propre or "tous"


def extraire_question_et_historique(
    messages: list[MessageOpenAI],
    max_tours_historique: int = 4,
    max_chars_message: int = 1000,
) -> tuple[str, list[dict[str, str]]]:
    """Sépare la dernière question utilisateur et un court historique conversationnel."""
    messages_dialogue: list[dict[str, str]] = []
    for msg in messages:
        if msg.role not in {"user", "assistant"}:
            continue
        texte = extraire_texte_contenu(msg.content)
        if texte:
            messages_dialogue.append({"role": msg.role, "content": texte})

    index_dernier_user = -1
    for i in range(len(messages_dialogue) - 1, -1, -1):
        if messages_dialogue[i]["role"] == "user":
            index_dernier_user = i
            break

    if index_dernier_user == -1:
        raise ValueError("Aucun message utilisateur non vide trouvé dans la requête.")

    question = messages_dialogue[index_dernier_user]["content"]
    debut_hist = max(0, index_dernier_user - max_tours_historique)
    historique = [
        {
            "role": m["role"],
            "content": _nettoyer_message_historique(m["content"], max_chars=max_chars_message),
        }
        for m in messages_dialogue[debut_hist:index_dernier_user]
    ]
    return question, historique


def lister_ids_modeles_rag(parametres: ParametresRAG) -> list[str]:
    """Liste dynamiquement `rag:<corpus>` depuis PostgreSQL et inclut toujours `rag:tous`."""
    try:
        with ouvrir_connexion(parametres, autocommit=True) as conn:
            corpus = lister_noms_corpus(conn)
    except ErreurBaseRAG:
        return [f"{PREFIXE_MODELE_RAG}tous"]

    ids = [f"{PREFIXE_MODELE_RAG}{nom}" for nom in corpus]
    if f"{PREFIXE_MODELE_RAG}tous" not in ids:
        ids.append(f"{PREFIXE_MODELE_RAG}tous")
    return ids


def resoudre_url_base_locale(requete: Request, port_defaut: int) -> str:
    """Retourne l'URL de base locale validée pour forger les liens vers `/sources/...`."""
    url = requete.base_url
    schema = (url.scheme or "").lower()
    hote = (url.hostname or "").lower()
    if schema in {"http", "https"} and hote in HOTES_LOCAUX_AUTORISES:
        hote_formate = f"[{hote}]" if ":" in hote else hote
        port = f":{url.port}" if url.port is not None else ""
        return f"{schema}://{hote_formate}{port}"
    return f"http://127.0.0.1:{port_defaut}"


def resoudre_fichier_source(
    racine_donnees: Path,
    nom_corpus: str,
    chemin_relatif: str,
) -> Path:
    """Valide et résout un fichier source à l'intérieur de `donnees/<corpus>/`."""
    corpus_propre = nom_corpus.strip()
    if (
        not corpus_propre
        or corpus_propre in {".", ".."}
        or corpus_propre.startswith(".")
        or corpus_propre in DOSSIERS_IGNORES
        or "/" in corpus_propre
        or "\\" in corpus_propre
        or "\x00" in corpus_propre
    ):
        raise ValueError("Nom de corpus invalide.")

    if not chemin_relatif or "\\" in chemin_relatif or "\x00" in chemin_relatif:
        raise ValueError("Chemin de document invalide.")

    segments = [partie for partie in chemin_relatif.split("/") if partie != ""]
    if not segments:
        raise ValueError("Chemin de document vide.")
    for partie in segments:
        if partie in {".", ".."} or partie.startswith(".") or partie in DOSSIERS_IGNORES:
            raise ValueError("Accès refusé en dehors du corpus autorisé.")

    racine_resolue = racine_donnees.resolve()
    dossier_corpus = (racine_resolue / corpus_propre).resolve()
    if not dossier_corpus.is_relative_to(racine_resolue) or dossier_corpus == racine_resolue:
        raise ValueError("Accès refusé en dehors du dossier de données.")

    cible = (dossier_corpus / Path(*segments)).resolve()
    if not cible.is_relative_to(dossier_corpus):
        raise ValueError("Accès refusé en dehors du corpus demandé.")

    if cible.suffix.lower() not in EXTENSIONS_SUPPORTEES:
        raise ValueError("Format de fichier non autorisé en consultation.")

    if not cible.is_file():
        raise FileNotFoundError("Document source introuvable.")

    return cible


def rendre_source_texte_html(nom_corpus: str, chemin_relatif: str, contenu: str) -> str:
    """Rend une page HTML locale numérotée ligne par ligne avec surlignage sur `#L<n>`."""
    titre_html = html.escape(f"{nom_corpus}/{chemin_relatif}", quote=True)
    lignes = contenu.splitlines() or [""]
    rangees = [
        (
            f'<tr id="L{num}">'
            f'<td class="num"><a href="#L{num}">{num}</a></td>'
            f'<td class="code">{html.escape(texte, quote=False)}</td>'
            "</tr>"
        )
        for num, texte in enumerate(lignes, start=1)
    ]
    corps_table = "\n".join(rangees)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{titre_html} - kiro-local-rag</title>\n"
        "<style>\n"
        ":root { color-scheme: light dark; }\n"
        "body { margin: 0; font-family: system-ui, -apple-system, sans-serif; "
        "line-height: 1.5; background: Canvas; color: CanvasText; }\n"
        "header { position: sticky; top: 0; display: flex; justify-content: space-between; "
        "align-items: center; gap: 1rem; padding: 0.75rem 1.25rem; "
        "border-bottom: 1px solid rgba(128,128,128,0.28); background: Canvas; }\n"
        "header h1 { margin: 0; font-size: 0.95rem; font-weight: 600; word-break: break-all; }\n"
        "header a { font-size: 0.85rem; color: LinkText; text-decoration: none; "
        "white-space: nowrap; }\n"
        "header a:hover { text-decoration: underline; }\n"
        "main { padding: 0.75rem 0 2rem; overflow-x: auto; }\n"
        "table { width: 100%; border-collapse: collapse; "
        "font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.9rem; }\n"
        "tr { scroll-margin-top: 4rem; }\n"
        "tr:target { background: rgba(245, 158, 11, 0.28); }\n"
        "td.num { width: 3.5rem; padding: 0.05rem 0.75rem; text-align: right; "
        "user-select: none; opacity: 0.6; vertical-align: top; }\n"
        "td.num a { color: inherit; text-decoration: none; }\n"
        "td.code { padding: 0.05rem 1rem 0.05rem 0.5rem; white-space: pre-wrap; "
        "word-break: break-word; }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f'<header><h1>{titre_html}</h1><a href="?brut=1">Texte brut</a></header>\n'
        f"<main><table><tbody>\n{corps_table}\n</tbody></table></main>\n"
        "</body>\n"
        "</html>\n"
    )


def _creer_client_ollama(cfg: ParametresRAG) -> ClientOllama:
    """Construit un `ClientOllama` aligné sur la configuration active."""
    return ClientOllama(
        url_base=cfg.url_ollama,
        nb_threads=cfg.ollama_num_thread,
        context_length=cfg.ollama_context_length,
        keep_alive=cfg.ollama_keep_alive,
        delai_s=cfg.delai_http_s,
    )


def creer_application(parametres: ParametresRAG | None = None) -> FastAPI:
    """Construit et configure l'application FastAPI locale."""
    cfg = parametres or ParametresRAG()
    app = FastAPI(
        title="kiro-local-rag API",
        version=__version__,
        description="API locale OpenAI-compatible exposant les corpus pgvector à Kiro v4.0.",
    )

    # Le port hôte est publié sur 127.0.0.1 uniquement ; CORS * autorise Kiro en file://
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def sante(verifier: bool = False) -> dict[str, Any]:
        reponse: dict[str, Any] = {
            "status": "ok",
            "version": __version__,
            "modele_generation": cfg.modele_generation,
            "modele_embedding": cfg.modele_embedding,
            "activer_rerank": cfg.activer_rerank,
            "context_length": cfg.ollama_context_length,
        }
        if verifier:
            base_ok = verifier_sante_base(cfg)
            with _creer_client_ollama(cfg) as client:
                ollama_ok = client.est_joignable(delai_s=3.0)
            reponse["base_ok"] = base_ok
            reponse["ollama_ok"] = ollama_ok
            if not (base_ok and ollama_ok):
                reponse["status"] = "degrade"
        return reponse

    @app.get("/v1/models")
    def lister_modeles_openai() -> dict[str, Any]:
        horodatage = int(time.time())
        ids = lister_ids_modeles_rag(cfg)
        return {
            "object": "list",
            "data": [
                {
                    "id": identifiant,
                    "object": "model",
                    "created": horodatage,
                    "owned_by": "kiro-local-rag",
                }
                for identifiant in ids
            ],
        }

    @app.get("/api/v0/models")
    def lister_modeles_lmstudio_v0() -> dict[str, Any]:
        """Endpoint LM Studio lu par Kiro v4.0 pour afficher la jauge de contexte."""
        ids = lister_ids_modeles_rag(cfg)
        contexte = cfg.ollama_context_length
        return {
            "data": [
                {
                    "id": identifiant,
                    "type": "llm",
                    "state": "loaded",
                    "max_context_length": contexte,
                    "loaded_context_length": contexte,
                    "capabilities": [],
                }
                for identifiant in ids
            ]
        }

    @app.get("/api/v1/models")
    def lister_modeles_lmstudio_v1() -> dict[str, Any]:
        """Endpoint LM Studio lu par Kiro v4.0 pour détecter les capacités d'outils."""
        ids = lister_ids_modeles_rag(cfg)
        return {
            "models": [
                {
                    "key": identifiant,
                    "capabilities": {"trained_for_tool_use": False},
                }
                for identifiant in ids
            ]
        }

    @app.post("/api/v1/models/unload")
    def decharger_modele_noop() -> dict[str, bool]:
        """Acquitte proprement la demande de déchargement envoyée par Kiro v4.0."""
        return {"ok": True}

    @app.get("/sources/{nom_corpus}/{chemin_relatif:path}", response_model=None)
    def consulter_source(
        nom_corpus: str,
        chemin_relatif: str,
        brut: bool = False,
    ) -> FileResponse | HTMLResponse | PlainTextResponse:
        """Ouvre un document source local (.md, .txt, .pdf) depuis un lien de citation Kiro."""
        try:
            cible = resoudre_fichier_source(Path(cfg.dossier_donnees), nom_corpus, chemin_relatif)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        entetes_base = {
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        }
        if cible.suffix.lower() == ".pdf":
            return FileResponse(
                path=cible,
                filename=cible.name,
                media_type="application/pdf",
                content_disposition_type="inline",
                headers=entetes_base,
            )

        contenu = (
            cible.read_bytes()
            .decode("utf-8-sig", errors="replace")
            .replace("\x00", "")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
        )
        if brut:
            return PlainTextResponse(
                content=contenu,
                media_type="text/plain; charset=utf-8",
                headers=entetes_base,
            )

        page_html = rendre_source_texte_html(nom_corpus, chemin_relatif, contenu)
        return HTMLResponse(
            content=page_html,
            headers={
                **entetes_base,
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            },
        )

    @app.post("/v1/chat/completions")
    def chat_completions(requete: RequeteChatCompletions, request: Request) -> Any:
        url_base_sources = resoudre_url_base_locale(request, cfg.rag_api_port)
        max_chars_hist = 600 if cfg.ollama_context_length <= 4096 else 1000
        try:
            question, historique = extraire_question_et_historique(
                requete.messages,
                max_chars_message=max_chars_hist,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        nom_corpus = resoudre_nom_corpus(requete.model)
        est_stream = bool(requete.stream)
        temperature = requete.temperature if requete.temperature is not None else 0.1
        top_k = requete.top_k if requete.top_k is not None else cfg.top_k_defaut
        activer_rerank = (
            requete.activer_rerank if requete.activer_rerank is not None else cfg.activer_rerank
        )
        completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
        horodatage = int(time.time())

        if not est_stream:
            try:
                with _creer_client_ollama(cfg) as client:
                    resultat = poser_question(
                        question=question,
                        nom_corpus=nom_corpus,
                        parametres=cfg,
                        client_ollama=client,
                        top_k=top_k,
                        activer_rerank=activer_rerank,
                        historique=historique,
                        temperature=temperature,
                    )
            except (ErreurBaseRAG, ErreurOllama, ValueError) as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

            texte_final = resultat.reponse + formater_pied_sources(
                resultat.extraits,
                url_base_sources=url_base_sources,
            )
            return {
                "id": completion_id,
                "object": "chat.completion",
                "created": horodatage,
                "model": requete.model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": texte_final},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            }

        def generateur_sse() -> Iterator[str]:
            prompt_tokens = 0
            completion_tokens = 0
            premier_chunk = True

            def _formater_chunk(
                contenu: str | None = None,
                finish_reason: str | None = None,
                usage: dict[str, int] | None = None,
            ) -> str:
                nonlocal premier_chunk
                delta: dict[str, str] = {}
                if premier_chunk and contenu is not None:
                    delta["role"] = "assistant"
                    premier_chunk = False
                if contenu is not None:
                    delta["content"] = contenu
                charge: dict[str, Any] = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": horodatage,
                    "model": requete.model,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
                }
                if usage is not None:
                    charge["usage"] = usage
                return f"data: {json.dumps(charge, ensure_ascii=False)}\n\n"

            try:
                with _creer_client_ollama(cfg) as client:
                    extraits, _modele, _rerank_ok, _avert, flux = poser_question_stream(
                        question=question,
                        nom_corpus=nom_corpus,
                        parametres=cfg,
                        client_ollama=client,
                        top_k=top_k,
                        activer_rerank=activer_rerank,
                        historique=historique,
                        temperature=temperature,
                    )
                    for morceau in flux:
                        if morceau.texte:
                            yield _formater_chunk(contenu=morceau.texte)
                        if morceau.termine:
                            prompt_tokens = morceau.prompt_tokens
                            completion_tokens = morceau.completion_tokens

                    pied = formater_pied_sources(extraits, url_base_sources=url_base_sources)
                    if pied:
                        yield _formater_chunk(contenu=pied)

            except (ErreurBaseRAG, ErreurOllama, ValueError) as exc:
                yield _formater_chunk(
                    contenu=f"\n\n[Erreur RAG local] {exc}",
                    finish_reason="stop",
                )
                yield "data: [DONE]\n\n"
                return

            yield _formater_chunk(
                finish_reason="stop",
                usage={
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            )
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generateur_sse(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


def lancer_serveur_api(
    hote: str | None = None,
    port: int | None = None,
) -> None:
    """Lance le serveur Uvicorn local (127.0.0.1 par défaut hors Docker)."""
    import uvicorn

    cfg = ParametresRAG()
    uvicorn.run(
        creer_application(cfg),
        host=hote or cfg.rag_api_host,
        port=port or cfg.rag_api_port,
        log_level="info",
    )
