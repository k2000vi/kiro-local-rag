"""Client HTTP typé pour l'API Ollama (embeddings, reranking, génération, pull)."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import httpx

DIMENSION_BGE_M3 = 1024


@dataclass(frozen=True)
class MorceauStream:
    """Événement unitaire renvoyé pendant le streaming `/api/chat`."""

    texte: str
    termine: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ErreurOllama(RuntimeError):
    """Erreur générique lors d'un appel à l'API Ollama."""


class ErreurRerankerOllama(ErreurOllama):
    """Levée quand le modèle de reranking ne produit pas de logprobs discriminants."""


def calculer_probabilite_oui(logprobs_reponse: list[dict[str, Any]]) -> float:
    """Calcule P(yes) à partir des `logprobs` renvoyés par Ollama."""
    if not logprobs_reponse:
        raise ErreurRerankerOllama("Ollama n'a renvoyé aucun logprob pour le reranking.")

    premier_token = logprobs_reponse[0]
    candidats = premier_token.get("top_logprobs") or []
    if not candidats:
        raise ErreurRerankerOllama("Champ `top_logprobs` vide dans la réponse Ollama.")

    valeurs_lp = [float(item.get("logprob", 0.0)) for item in candidats]
    if len(valeurs_lp) >= 3 and (max(valeurs_lp) - min(valeurs_lp)) < 1e-6:
        raise ErreurRerankerOllama(
            "Le modèle de reranking renvoie des logits uniformes et ne peut pas "
            "classer les extraits dans cette version d'Ollama (recommandé : qwen3:1.7b)."
        )

    lp_oui: float | None = None
    lp_non: float | None = None
    for item in candidats:
        mot = str(item.get("token", "")).strip().lower()
        lp = float(item.get("logprob", -20.0))
        if mot == "yes" and lp_oui is None:
            lp_oui = lp
        elif mot == "no" and lp_non is None:
            lp_non = lp

    if lp_oui is None and lp_non is None:
        return 0.5

    lp_oui = lp_oui if lp_oui is not None else -20.0
    lp_non = lp_non if lp_non is not None else -20.0

    pivot = max(lp_oui, lp_non)
    exp_oui = math.exp(lp_oui - pivot)
    exp_non = math.exp(lp_non - pivot)
    return exp_oui / (exp_oui + exp_non)


class ClientOllama:
    """Client synchrone léger autour de l'API Ollama (Docker ou natif)."""

    def __init__(
        self,
        url_base: str = "http://ollama:11434",
        nb_threads: int = 0,
        context_length: int = 4096,
        keep_alive: str = "5m",
        delai_s: float = 300.0,
        client_http: httpx.Client | None = None,
    ) -> None:
        self.url_base = url_base.rstrip("/")
        self.nb_threads = max(nb_threads, 0)
        self.context_length = max(context_length, 1024)
        self.keep_alive = keep_alive
        self.delai_s = delai_s
        self._client_interne = client_http is None
        self._http = client_http or httpx.Client(base_url=self.url_base, timeout=delai_s)

    def __enter__(self) -> ClientOllama:
        return self

    def __exit__(self, *_: object) -> None:
        self.fermer()

    def fermer(self) -> None:
        """Ferme la session HTTP si elle est gérée en interne."""
        if self._client_interne:
            self._http.close()

    def _construire_options(
        self,
        inclure_contexte: bool = True,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Construit le bloc `options` Ollama sans imposer de Modelfile personnalisé."""
        options: dict[str, Any] = {}
        if inclure_contexte:
            options["num_ctx"] = self.context_length
        if self.nb_threads > 0:
            options["num_thread"] = self.nb_threads
        if extra:
            options.update(extra)
        return options

    def _post_json(self, chemin: str, charge: dict[str, Any]) -> dict[str, Any]:
        """Exécute un POST JSON vers Ollama avec messages d'erreur explicites."""
        try:
            reponse = self._http.post(chemin, json=charge)
            reponse.raise_for_status()
            return reponse.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text.strip()
            raise ErreurOllama(
                f"Erreur HTTP {exc.response.status_code} sur {chemin} : {detail}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ErreurOllama(
                f"Délai dépassé ({self.delai_s:.0f} s) sur {self.url_base}{chemin} ({exc}). "
                "Ollama répond trop lentement : vérifiez qu'une indexation ne tourne pas en "
                "parallèle ou augmentez RAG_HTTP_TIMEOUT dans .env."
            ) from exc
        except httpx.RequestError as exc:
            raise ErreurOllama(
                f"Impossible de joindre Ollama sur {self.url_base}{chemin} ({exc}). "
                "Vérifiez que les conteneurs Docker ou votre serveur Ollama natif sont démarrés."
            ) from exc

    def lister_modeles(self) -> list[str]:
        """Retourne les noms des modèles actuellement disponibles sur Ollama."""
        try:
            reponse = self._http.get("/api/tags")
            reponse.raise_for_status()
            donnees = reponse.json()
        except httpx.HTTPError as exc:
            raise ErreurOllama(
                f"Impossible de lister les modèles Ollama sur {self.url_base}/api/tags : {exc}"
            ) from exc
        modeles = donnees.get("models") or []
        return [str(item["name"]) for item in modeles if isinstance(item, dict) and "name" in item]

    def est_joignable(self, delai_s: float = 3.0) -> bool:
        """Teste rapidement si le serveur Ollama répond sur `/api/tags`."""
        try:
            reponse = self._http.get("/api/tags", timeout=delai_s)
            return reponse.status_code == 200
        except httpx.HTTPError:
            return False

    def telecharger_modele(
        self,
        modele: str,
        sur_progression: Callable[[str], None] | None = None,
    ) -> None:
        """Télécharge un modèle via `/api/pull` en streaming NDJSON."""
        charge = {"model": modele, "stream": True}
        delai_pull = httpx.Timeout(connect=10.0, read=600.0, write=30.0, pool=10.0)
        dernier_statut = ""
        try:
            with self._http.stream("POST", "/api/pull", json=charge, timeout=delai_pull) as reponse:
                reponse.raise_for_status()
                for ligne in reponse.iter_lines():
                    if not ligne or not ligne.strip():
                        continue
                    try:
                        donnees = json.loads(ligne)
                    except json.JSONDecodeError:
                        continue
                    if "error" in donnees:
                        raise ErreurOllama(
                            f"Échec du téléchargement de '{modele}' : {donnees['error']}"
                        )
                    statut = str(donnees.get("status", "")).strip()
                    if sur_progression and statut and statut != dernier_statut:
                        sur_progression(statut)
                        dernier_statut = statut
        except httpx.HTTPStatusError as exc:
            detail = exc.response.read().decode("utf-8", errors="replace").strip()
            raise ErreurOllama(
                f"Erreur HTTP {exc.response.status_code} lors du pull de '{modele}' : {detail}"
            ) from exc
        except httpx.RequestError as exc:
            raise ErreurOllama(
                f"Impossible de télécharger '{modele}' depuis {self.url_base}/api/pull : {exc}"
            ) from exc

    def generer_embeddings(
        self,
        textes: list[str],
        modele: str = "bge-m3",
        taille_lot: int = 16,
        dimension_attendue: int = DIMENSION_BGE_M3,
    ) -> list[list[float]]:
        """Vectorise une liste de textes par lots via `/api/embed`."""
        if not textes:
            return []

        resultats: list[list[float]] = []
        options = self._construire_options(inclure_contexte=False)
        for debut in range(0, len(textes), max(taille_lot, 1)):
            lot = textes[debut : debut + max(taille_lot, 1)]
            charge: dict[str, Any] = {
                "model": modele,
                "input": lot,
                "keep_alive": self.keep_alive,
            }
            if options:
                charge["options"] = options

            corps = self._post_json("/api/embed", charge)
            vecteurs = corps.get("embeddings")
            if not isinstance(vecteurs, list) or len(vecteurs) != len(lot):
                raise ErreurOllama(
                    f"Réponse `/api/embed` inattendue : {len(lot)} vecteur(s) attendu(s)."
                )
            for vec in vecteurs:
                if len(vec) != dimension_attendue:
                    raise ErreurOllama(
                        f"Dimension d'embedding invalide pour '{modele}' : "
                        f"reçu {len(vec)}, attendu {dimension_attendue}."
                    )
                resultats.append([float(v) for v in vec])
        return resultats

    def scorer_pertinence(
        self,
        question: str,
        document: str,
        modele: str = "qwen3:1.7b",
    ) -> float:
        """Attribue un score de pertinence dans [0, 1] à un extrait pour une question."""
        extrait_borne = document[:3000]
        prompt = (
            "<|im_start|>system\n"
            'You are a relevance judge. Reply ONLY with "yes" if the document directly '
            'helps answer the query, or "no" otherwise.<|im_end|>\n'
            "<|im_start|>user\n"
            f"Query: {question}\n"
            f"Document: {extrait_borne}<|im_end|>\n"
            "<|im_start|>assistant\n<think>\n\n</think>\n\n"
        )
        corps = self._post_json(
            "/api/generate",
            {
                "model": modele,
                "prompt": prompt,
                "raw": True,
                "stream": False,
                "logprobs": True,
                "top_logprobs": 5,
                "keep_alive": self.keep_alive,
                "options": self._construire_options(
                    inclure_contexte=True,
                    extra={"num_predict": 1, "temperature": 0.0},
                ),
            },
        )
        return calculer_probabilite_oui(corps.get("logprobs") or [])

    def _construire_messages_chat(
        self,
        systeme: str,
        prompt: str,
        historique: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [{"role": "system", "content": systeme}]
        if historique:
            messages.extend(historique)
        messages.append({"role": "user", "content": prompt})
        return messages

    def generer_reponse(
        self,
        systeme: str,
        prompt: str,
        modele: str = "qwen3:4b",
        think: bool = False,
        temperature: float = 0.1,
        historique: list[dict[str, str]] | None = None,
    ) -> str:
        """Génère une réponse via `/api/chat` en forçant `think=False` par défaut."""
        corps = self._post_json(
            "/api/chat",
            {
                "model": modele,
                "messages": self._construire_messages_chat(systeme, prompt, historique),
                "stream": False,
                "think": think,
                "keep_alive": self.keep_alive,
                "options": self._construire_options(
                    inclure_contexte=True,
                    extra={"temperature": temperature},
                ),
            },
        )
        message = corps.get("message") or {}
        contenu = str(message.get("content", "")).strip()
        if not contenu:
            raise ErreurOllama(f"Le modèle '{modele}' a renvoyé une réponse vide.")
        return contenu

    def generer_reponse_stream(
        self,
        systeme: str,
        prompt: str,
        modele: str = "qwen3:4b",
        think: bool = False,
        temperature: float = 0.1,
        historique: list[dict[str, str]] | None = None,
    ) -> Iterator[MorceauStream]:
        """Streame une réponse token par token depuis `/api/chat` (NDJSON Ollama)."""
        charge = {
            "model": modele,
            "messages": self._construire_messages_chat(systeme, prompt, historique),
            "stream": True,
            "think": think,
            "keep_alive": self.keep_alive,
            "options": self._construire_options(
                inclure_contexte=True,
                extra={"temperature": temperature},
            ),
        }
        try:
            with self._http.stream("POST", "/api/chat", json=charge) as reponse:
                reponse.raise_for_status()
                for ligne in reponse.iter_lines():
                    if not ligne or not ligne.strip():
                        continue
                    try:
                        donnees = json.loads(ligne)
                    except json.JSONDecodeError:
                        continue
                    if "error" in donnees:
                        raise ErreurOllama(f"Erreur Ollama sur /api/chat : {donnees['error']}")
                    message = donnees.get("message") or {}
                    texte = str(message.get("content", ""))
                    termine = bool(donnees.get("done", False))
                    yield MorceauStream(
                        texte=texte,
                        termine=termine,
                        prompt_tokens=int(donnees.get("prompt_eval_count", 0) or 0),
                        completion_tokens=int(donnees.get("eval_count", 0) or 0),
                    )
        except httpx.HTTPStatusError as exc:
            detail = exc.response.read().decode("utf-8", errors="replace").strip()
            raise ErreurOllama(
                f"Erreur HTTP {exc.response.status_code} sur /api/chat : {detail}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise ErreurOllama(
                f"Délai dépassé ({self.delai_s:.0f} s) sur {self.url_base}/api/chat ({exc}). "
                "Ollama répond trop lentement : augmentez RAG_HTTP_TIMEOUT dans .env ou "
                "sélectionnez un profil plus léger."
            ) from exc
        except httpx.RequestError as exc:
            raise ErreurOllama(
                f"Impossible de joindre Ollama sur {self.url_base}/api/chat ({exc}). "
                "Vérifiez que les conteneurs Docker ou votre serveur Ollama natif sont démarrés."
            ) from exc
