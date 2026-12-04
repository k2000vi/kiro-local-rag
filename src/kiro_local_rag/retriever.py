"""Recherche hybride (pgvector + FTS français), reranking optionnel et génération sourcée."""

from __future__ import annotations

import html
from collections.abc import Iterator
from dataclasses import dataclass, replace
from urllib.parse import quote

from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import ExtraitTrouve, ouvrir_connexion, rechercher_hybride
from kiro_local_rag.ollama_client import ClientOllama, ErreurRerankerOllama, MorceauStream

PROMPT_SYSTEME_RAG = (
    "Tu es un assistant technique rigoureux qui répond en français uniquement à partir "
    "des extraits XML fournis ci-dessous.\n"
    "Règles strictes :\n"
    "1. Ne jamais inventer d'information absente des extraits.\n"
    "2. Si les extraits ne contiennent pas la réponse, dis-le franchement.\n"
    "3. Cite systématiquement tes sources en recopiant exactement les attributs `source` et "
    "`section` de la balise `<extrait>` sous la forme `[Source: <source> | Section: <section>]` "
    "(ne jamais écrire `Extrait 1`).\n"
    "4. Sois concis, structuré et directement exploitable."
)


@dataclass(frozen=True)
class ReponseRAG:
    """Réponse générée accompagnée des extraits sources retenus."""

    reponse: str
    extraits: list[ExtraitTrouve]
    modele_utilise: str
    rerank_applique: bool
    avertissement: str | None = None


def rechercher_extraits(
    question: str,
    nom_corpus: str,
    parametres: ParametresRAG,
    client_ollama: ClientOllama,
    top_k: int | None = None,
    activer_rerank: bool | None = None,
) -> tuple[list[ExtraitTrouve], bool, str | None]:
    """Retourne les meilleurs extraits pour une question (hybride RRF + rerank optionnel)."""
    if not question.strip():
        raise ValueError("La question ne peut pas être vide.")

    k_cible = max(top_k if top_k is not None else parametres.top_k_defaut, 1)
    rerank_actif = parametres.activer_rerank if activer_rerank is None else activer_rerank

    vecteurs = client_ollama.generer_embeddings(
        [question],
        modele=parametres.modele_embedding,
    )
    k_candidats = max(parametres.candidats_rerank, k_cible * 2) if rerank_actif else k_cible

    with ouvrir_connexion(parametres, autocommit=True) as conn:
        candidats = rechercher_hybride(
            conn=conn,
            nom_corpus=nom_corpus,
            question=question,
            embedding_requete=vecteurs[0],
            k=k_candidats,
        )

    if not candidats or not rerank_actif:
        return candidats[:k_cible], False, None

    notes: list[ExtraitTrouve] = []
    try:
        for extrait in candidats:
            score = client_ollama.scorer_pertinence(
                question=question,
                document=extrait.contenu,
                modele=parametres.modele_rerank,
            )
            notes.append(replace(extrait, score_rerank=score))
    except ErreurRerankerOllama as exc:
        return candidats[:k_cible], False, str(exc)

    notes.sort(
        key=lambda e: (e.score_rerank if e.score_rerank is not None else 0.0, e.score_rrf),
        reverse=True,
    )
    return notes[:k_cible], True, None


def _retirer_prefixe_section(contenu: str) -> str:
    """Retire la ligne `[Section : ...]` redondante quand elle est portée par la balise XML."""
    if contenu.startswith("[Section : ") and "\n" in contenu:
        return contenu.split("\n", 1)[1].strip()
    return contenu


def _reference_source(extrait: ExtraitTrouve, inclure_corpus: bool = False) -> str:
    """Construit la référence affichée d'un extrait (ligne ou page PDF)."""
    prefixe = f"{extrait.nom_corpus}/" if inclure_corpus and extrait.nom_corpus else ""
    page = extrait.metadonnees.get("page")
    ligne = extrait.metadonnees.get("ligne_debut")
    if page:
        return f"{prefixe}{extrait.source} (p. {page})"
    if ligne:
        return f"{prefixe}{extrait.source}:{ligne}"
    return f"{prefixe}{extrait.source}"


def construire_contexte_prompt(question: str, extraits: list[ExtraitTrouve]) -> str:
    """Assemble les extraits retenus en balises XML explicites pour fiabiliser les citations."""
    corpus_distincts = {ext.nom_corpus for ext in extraits if ext.nom_corpus}
    multi_corpus = len(corpus_distincts) > 1

    blocs: list[str] = []
    for extrait in extraits:
        section = str(extrait.metadonnees.get("section", "Introduction"))
        page = extrait.metadonnees.get("page")
        ligne = extrait.metadonnees.get("ligne_debut")
        source_label = (
            f"{extrait.nom_corpus}/{extrait.source}"
            if multi_corpus and extrait.nom_corpus
            else extrait.source
        )
        attribut_position = ""
        if page:
            attribut_position = f' page="{page}"'
        elif ligne:
            attribut_position = f' ligne="{ligne}"'
        corps = _retirer_prefixe_section(extrait.contenu)
        corpus_xml = html.escape(extrait.nom_corpus, quote=True)
        source_xml = html.escape(source_label, quote=True)
        section_xml = html.escape(section, quote=True)
        blocs.append(
            f'<extrait corpus="{corpus_xml}" source="{source_xml}" '
            f'section="{section_xml}"{attribut_position}>\n'
            f"{corps}\n"
            "</extrait>"
        )
    contexte = "\n\n".join(blocs)
    return f"Extraits disponibles :\n\n{contexte}\n\nQuestion : {question}"


def construire_url_source(extrait: ExtraitTrouve, url_base: str) -> str:
    """Construit l'URL locale cliquable d'une source (avec ancre `#L<ligne>` ou `#page=<p>`)."""
    base = url_base.rstrip("/")
    corpus_encode = quote(extrait.nom_corpus.strip("/"), safe="")
    segments = [quote(partie, safe="") for partie in extrait.source.split("/") if partie]
    chemin_encode = "/".join(segments)
    url = f"{base}/sources/{corpus_encode}/{chemin_encode}"

    page = extrait.metadonnees.get("page")
    ligne = extrait.metadonnees.get("ligne_debut")
    if page:
        return f"{url}#page={page}"
    if ligne:
        return f"{url}#L{ligne}"
    return url


def formater_pied_sources(
    extraits: list[ExtraitTrouve],
    url_base_sources: str | None = None,
) -> str:
    """Formate la liste Markdown des sources consultées en fin de réponse."""
    if not extraits:
        return ""
    corpus_distincts = {ext.nom_corpus for ext in extraits if ext.nom_corpus}
    multi_corpus = len(corpus_distincts) > 1

    lignes = ["\n\n---\n**Sources consultées :**"]
    for ext in extraits:
        section = str(ext.metadonnees.get("section", "Introduction"))
        ref = _reference_source(ext, inclure_corpus=multi_corpus)
        if url_base_sources and ext.nom_corpus and ext.source:
            url = construire_url_source(ext, url_base_sources)
            ref_lien = ref.replace("[", "\\[").replace("]", "\\]")
            lignes.append(f"- [{ref_lien}]({url}) (*{section}*)")
        else:
            lignes.append(f"- `{ref}` (*{section}*)")
    return "\n".join(lignes)


def poser_question(
    question: str,
    nom_corpus: str,
    parametres: ParametresRAG,
    client_ollama: ClientOllama,
    top_k: int | None = None,
    activer_rerank: bool | None = None,
    modele_generation: str | None = None,
    think: bool = False,
    historique: list[dict[str, str]] | None = None,
    temperature: float = 0.1,
) -> ReponseRAG:
    """Exécute le pipeline RAG complet : recherche hybride, reranking optionnel et réponse."""
    extraits, rerank_applique, avertissement = rechercher_extraits(
        question=question,
        nom_corpus=nom_corpus,
        parametres=parametres,
        client_ollama=client_ollama,
        top_k=top_k,
        activer_rerank=activer_rerank,
    )
    modele = modele_generation or parametres.modele_generation

    if not extraits:
        return ReponseRAG(
            reponse=f"Aucun extrait pertinent trouvé dans le corpus '{nom_corpus}'.",
            extraits=[],
            modele_utilise=modele,
            rerank_applique=rerank_applique,
            avertissement=avertissement,
        )

    prompt_utilisateur = construire_contexte_prompt(question, extraits)
    reponse = client_ollama.generer_reponse(
        systeme=PROMPT_SYSTEME_RAG,
        prompt=prompt_utilisateur,
        modele=modele,
        think=think,
        temperature=temperature,
        historique=historique,
    )
    return ReponseRAG(
        reponse=reponse,
        extraits=extraits,
        modele_utilise=modele,
        rerank_applique=rerank_applique,
        avertissement=avertissement,
    )


def poser_question_stream(
    question: str,
    nom_corpus: str,
    parametres: ParametresRAG,
    client_ollama: ClientOllama,
    top_k: int | None = None,
    activer_rerank: bool | None = None,
    modele_generation: str | None = None,
    think: bool = False,
    historique: list[dict[str, str]] | None = None,
    temperature: float = 0.1,
) -> tuple[list[ExtraitTrouve], str, bool, str | None, Iterator[MorceauStream]]:
    """Prépare la recherche RAG puis renvoie un flux streaming de la réponse."""
    extraits, rerank_applique, avertissement = rechercher_extraits(
        question=question,
        nom_corpus=nom_corpus,
        parametres=parametres,
        client_ollama=client_ollama,
        top_k=top_k,
        activer_rerank=activer_rerank,
    )
    modele = modele_generation or parametres.modele_generation

    if not extraits:

        def flux_vide() -> Iterator[MorceauStream]:
            yield MorceauStream(
                texte=f"Aucun extrait pertinent trouvé dans le corpus '{nom_corpus}'.",
                termine=True,
            )

        return [], modele, rerank_applique, avertissement, flux_vide()

    prompt_utilisateur = construire_contexte_prompt(question, extraits)
    flux = client_ollama.generer_reponse_stream(
        systeme=PROMPT_SYSTEME_RAG,
        prompt=prompt_utilisateur,
        modele=modele,
        think=think,
        temperature=temperature,
        historique=historique,
    )
    return extraits, modele, rerank_applique, avertissement, flux
