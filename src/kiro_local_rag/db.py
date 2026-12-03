"""Accès PostgreSQL + pgvector 100 % paramétré pour le schéma `rag`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from kiro_local_rag.config import ParametresRAG


class ErreurBaseRAG(RuntimeError):
    """Erreur lors de la connexion ou de l'exécution d'une requête sur PostgreSQL."""


@dataclass(frozen=True)
class ExtraitTrouve:
    """Résultat d'une recherche hybride dans `rag.extraits_bge_m3`."""

    id_extrait: int
    id_document: UUID
    nom_corpus: str
    source: str
    type_source: str
    titre: str
    ordre: int
    similarite_vec: float
    score_fts: float
    score_rrf: float
    contenu: str
    metadonnees: dict[str, Any]
    score_rerank: float | None = None


def formater_vecteur(vecteur: list[float]) -> str:
    """Formate un vecteur Python en littéral pgvector `[v1,v2,...]`."""
    return "[" + ",".join(f"{v:.8f}" for v in vecteur) + "]"


def ouvrir_connexion(
    parametres: ParametresRAG,
    autocommit: bool = False,
) -> psycopg.Connection[dict[str, Any]]:
    """Ouvre une connexion PostgreSQL avec lignes retournées en dictionnaire."""
    try:
        dsn = parametres.dsn_postgresql
    except ValueError as exc:
        raise ErreurBaseRAG(str(exc)) from exc

    try:
        return psycopg.connect(
            dsn,
            row_factory=dict_row,
            autocommit=autocommit,
        )
    except psycopg.Error as exc:
        raise ErreurBaseRAG(
            f"Impossible de se connecter à PostgreSQL ({parametres.rag_pg_host}:"
            f"{parametres.rag_pg_port}/{parametres.rag_pg_db}) : {exc}. "
            "Vérifiez que les conteneurs Docker sont démarrés."
        ) from exc


def verifier_sante_base(parametres: ParametresRAG) -> bool:
    """Retourne `True` si PostgreSQL répond à un simple `SELECT 1`."""
    try:
        with ouvrir_connexion(parametres, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1;")
            return cur.fetchone() is not None
    except ErreurBaseRAG:
        return False


def obtenir_ou_creer_corpus(
    conn: psycopg.Connection[dict[str, Any]],
    nom: str,
    description: str = "",
) -> UUID:
    """Retourne l'UUID du corpus `nom` en le créant s'il n'existe pas encore."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rag.corpus (nom, description)
            VALUES (%s, %s)
            ON CONFLICT (nom) DO UPDATE
              SET description = CASE
                WHEN EXCLUDED.description <> '' THEN EXCLUDED.description
                ELSE rag.corpus.description
              END
            RETURNING id_corpus;
            """,
            (nom, description),
        )
        ligne = cur.fetchone()
    if ligne is None:
        raise ErreurBaseRAG(f"Échec de création ou lecture du corpus '{nom}'.")
    return UUID(str(ligne["id_corpus"]))


def obtenir_id_corpus(
    conn: psycopg.Connection[dict[str, Any]],
    nom: str,
) -> UUID | None:
    """Retourne l'UUID d'un corpus existant, ou `None` s'il n'existe pas."""
    with conn.cursor() as cur:
        cur.execute("SELECT id_corpus FROM rag.corpus WHERE nom = %s;", (nom,))
        ligne = cur.fetchone()
    return UUID(str(ligne["id_corpus"])) if ligne else None


def supprimer_documents_absents(
    conn: psycopg.Connection[dict[str, Any]],
    id_corpus: UUID,
    sources_presentes: set[str],
) -> int:
    """Supprime en base les documents d'un corpus retirés du disque."""
    with conn.cursor() as cur:
        if sources_presentes:
            cur.execute(
                """
                DELETE FROM rag.documents
                WHERE id_corpus = %s
                  AND NOT (source = ANY(%s));
                """,
                (id_corpus, sorted(sources_presentes)),
            )
        else:
            cur.execute(
                "DELETE FROM rag.documents WHERE id_corpus = %s;",
                (id_corpus,),
            )
        return max(cur.rowcount, 0)


def rechercher_hybride(
    conn: psycopg.Connection[dict[str, Any]],
    nom_corpus: str,
    question: str,
    embedding_requete: list[float],
    k: int = 10,
) -> list[ExtraitTrouve]:
    """Exécute `rag.recherche_hybride_bge_m3` avec scan itératif HNSW activé.

    Si `nom_corpus` vaut `"tous"`, `"*"` ou `"all"`, la recherche porte sur tous les corpus.
    """
    id_corpus: UUID | None
    if nom_corpus.strip().lower() in {"tous", "*", "all"}:
        id_corpus = None
    else:
        id_corpus = obtenir_id_corpus(conn, nom_corpus)
        if id_corpus is None:
            raise ErreurBaseRAG(
                f"Corpus '{nom_corpus}' introuvable. "
                "Lancez d'abord l'indexation avec indexer.bat ou indexer.sh."
            )

    vecteur_str = formater_vecteur(embedding_requete)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SET LOCAL hnsw.iterative_scan = relaxed_order;")
        cur.execute(
            """
            SELECT
              id_extrait,
              id_document,
              nom_corpus,
              source,
              type_source,
              coalesce(titre, source) AS titre,
              ordre,
              similarite_vec,
              score_fts,
              score_rrf,
              contenu,
              metadonnees
            FROM rag.recherche_hybride_bge_m3(%s::uuid, %s, %s::vector(1024), %s);
            """,
            (id_corpus, question, vecteur_str, max(k, 1)),
        )
        lignes = cur.fetchall()

    return [
        ExtraitTrouve(
            id_extrait=int(r["id_extrait"]),
            id_document=UUID(str(r["id_document"])),
            nom_corpus=str(r["nom_corpus"]),
            source=str(r["source"]),
            type_source=str(r["type_source"]),
            titre=str(r["titre"]),
            ordre=int(r["ordre"]),
            similarite_vec=float(r["similarite_vec"]),
            score_fts=float(r["score_fts"]),
            score_rrf=float(r["score_rrf"]),
            contenu=str(r["contenu"]),
            metadonnees=dict(r["metadonnees"] or {}),
        )
        for r in lignes
    ]


def lister_noms_corpus(conn: psycopg.Connection[dict[str, Any]]) -> list[str]:
    """Retourne les noms de tous les corpus enregistrés, triés alphabétiquement."""
    with conn.cursor() as cur:
        cur.execute("SELECT nom FROM rag.corpus ORDER BY nom;")
        return [str(r["nom"]) for r in cur.fetchall()]


def lister_stats_corpus(conn: psycopg.Connection[dict[str, Any]]) -> list[dict[str, Any]]:
    """Retourne les lignes de la vue `rag.v_stats_corpus`."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT nom, nb_documents, nb_extraits_bge_m3, derniere_maj
            FROM rag.v_stats_corpus
            ORDER BY nom;
            """
        )
        return list(cur.fetchall())
