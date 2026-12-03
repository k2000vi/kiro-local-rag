"""Ingestion idempotente de documents (.md, .txt, .pdf) vers PostgreSQL + pgvector."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from kiro_local_rag.chunking import decouper_document
from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import (
    ErreurBaseRAG,
    formater_vecteur,
    obtenir_id_corpus,
    obtenir_ou_creer_corpus,
    ouvrir_connexion,
    supprimer_documents_absents,
)
from kiro_local_rag.extracteurs import (
    EXTENSIONS_SUPPORTEES,
    calculer_sha256_octets,
    extraire_document,
)
from kiro_local_rag.ollama_client import ClientOllama

DOSSIERS_IGNORES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".idea",
        ".vscode",
        "node_modules",
    }
)


@dataclass
class RapportIngestion:
    """Bilan chiffré d'une exécution d'ingestion pour un corpus."""

    corpus: str
    fichiers_trouves: int = 0
    documents_crees: int = 0
    documents_mis_a_jour: int = 0
    documents_ignores: int = 0
    documents_supprimes: int = 0
    extraits_indexes: int = 0
    erreurs: list[str] = field(default_factory=list)


def lister_fichiers_supportes(dossier: Path) -> list[Path]:
    """Retourne tous les fichiers `.md`, `.markdown`, `.txt` et `.pdf` d'un dossier, triés."""
    if not dossier.exists():
        raise FileNotFoundError(f"Le chemin '{dossier}' n'existe pas.")
    if dossier.is_file():
        if dossier.suffix.lower() in EXTENSIONS_SUPPORTEES:
            return [dossier]
        raise ValueError(
            f"Le fichier '{dossier.name}' n'est pas dans un format pris en charge "
            f"({', '.join(sorted(EXTENSIONS_SUPPORTEES))})."
        )

    fichiers: list[Path] = []
    for chemin in sorted(dossier.rglob("*")):
        if not chemin.is_file():
            continue
        if chemin.suffix.lower() not in EXTENSIONS_SUPPORTEES:
            continue
        relatif = chemin.relative_to(dossier)
        if any(
            partie in DOSSIERS_IGNORES or partie.startswith(".") for partie in relatif.parts[:-1]
        ):
            continue
        if chemin.name.startswith("."):
            continue
        fichiers.append(chemin)
    return fichiers


def lister_dossiers_corpus(racine_donnees: Path) -> list[Path]:
    """Retourne les sous-dossiers directs de `donnees/` correspondant chacun à un corpus."""
    if not racine_donnees.exists():
        raise FileNotFoundError(f"Le dossier de données '{racine_donnees}' n'existe pas.")
    if not racine_donnees.is_dir():
        raise NotADirectoryError(f"'{racine_donnees}' doit être un dossier.")

    dossiers: list[Path] = []
    for entree in sorted(racine_donnees.iterdir()):
        if not entree.is_dir():
            continue
        if entree.name in DOSSIERS_IGNORES or entree.name.startswith("."):
            continue
        dossiers.append(entree)
    return dossiers


def ingester_dossier(
    dossier: Path,
    nom_corpus: str,
    parametres: ParametresRAG,
    client_ollama: ClientOllama,
    description_corpus: str = "",
    forcer: bool = False,
    purger_absents: bool = True,
    afficher_progression: bool = False,
) -> RapportIngestion:
    """Ingère les documents supportés d'un dossier (ou d'un fichier unique) dans un corpus."""
    dossier_resolu = dossier.resolve()
    est_fichier_unique = dossier_resolu.is_file()
    racine_relative = dossier_resolu.parent if est_fichier_unique else dossier_resolu
    fichiers = lister_fichiers_supportes(dossier_resolu)

    rapport = RapportIngestion(corpus=nom_corpus, fichiers_trouves=len(fichiers))
    if not fichiers:
        if purger_absents and not est_fichier_unique:
            with ouvrir_connexion(parametres, autocommit=True) as conn:
                id_existant = obtenir_id_corpus(conn, nom_corpus)
                if id_existant is not None:
                    rapport.documents_supprimes = supprimer_documents_absents(
                        conn, id_existant, set()
                    )
        return rapport

    total = len(fichiers)
    sources_presentes: set[str] = set()

    with ouvrir_connexion(parametres, autocommit=True) as conn:
        id_corpus = obtenir_ou_creer_corpus(conn, nom_corpus, description_corpus)

        for index, fichier in enumerate(fichiers, start=1):
            source = fichier.relative_to(racine_relative).as_posix()
            sources_presentes.add(source)
            debut_fichier = time.perf_counter()
            try:
                octets = fichier.read_bytes()
                hash_contenu = calculer_sha256_octets(octets)

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id_document, hash_contenu
                        FROM rag.documents
                        WHERE id_corpus = %s AND source = %s;
                        """,
                        (id_corpus, source),
                    )
                    existant = cur.fetchone()

                if existant and existant["hash_contenu"] == hash_contenu and not forcer:
                    rapport.documents_ignores += 1
                    if afficher_progression:
                        print(f"[{index}/{total}] {source} : inchangé (ignoré)", flush=True)
                    continue

                document = extraire_document(fichier, octets=octets)
                extraits = decouper_document(
                    document,
                    taille_cible=parametres.taille_chunk_cible,
                    chevauchement=parametres.chevauchement_chunk,
                )
                if not extraits:
                    if existant:
                        with conn.cursor() as cur:
                            cur.execute(
                                "DELETE FROM rag.documents WHERE id_document = %s;",
                                (existant["id_document"],),
                            )
                        rapport.documents_supprimes += 1
                    rapport.documents_ignores += 1
                    if afficher_progression:
                        raison = (
                            "aucun texte extractible (PDF scanné ?)"
                            if document.type_source == "pdf"
                            else "vide"
                        )
                        print(f"[{index}/{total}] {source} : {raison} (ignoré)", flush=True)
                    continue

                if afficher_progression:
                    print(
                        f"[{index}/{total}] {source} ({document.type_source}, "
                        f"{len(extraits)} extraits)...",
                        end=" ",
                        flush=True,
                    )

                vecteurs = client_ollama.generer_embeddings(
                    [ext.contenu for ext in extraits],
                    modele=parametres.modele_embedding,
                )

                meta_doc: dict[str, int] = {"nb_extraits": len(extraits)}
                if document.nb_pages is not None:
                    meta_doc["nb_pages"] = document.nb_pages

                with conn.transaction(), conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO rag.documents (
                            id_corpus, source, type_source, titre, langue, hash_contenu, metadonnees
                        )
                        VALUES (%s, %s, %s, %s, 'fr', %s, %s::jsonb)
                        ON CONFLICT (id_corpus, source) DO UPDATE
                          SET type_source = EXCLUDED.type_source,
                              titre = EXCLUDED.titre,
                              hash_contenu = EXCLUDED.hash_contenu,
                              metadonnees = EXCLUDED.metadonnees
                        RETURNING id_document;
                        """,
                        (
                            id_corpus,
                            source,
                            document.type_source,
                            document.titre,
                            hash_contenu,
                            json.dumps(meta_doc, ensure_ascii=False),
                        ),
                    )
                    ligne_doc = cur.fetchone()
                    if ligne_doc is None:
                        raise RuntimeError(f"Impossible d'enregistrer le document '{source}'.")
                    id_document = ligne_doc["id_document"]

                    cur.execute(
                        "DELETE FROM rag.extraits_bge_m3 WHERE id_document = %s;",
                        (id_document,),
                    )

                    lignes_insertion = [
                        (
                            id_document,
                            id_corpus,
                            ext.ordre,
                            ext.contenu,
                            formater_vecteur(vec),
                            json.dumps(
                                {
                                    "section": ext.titre_section,
                                    "chemin_titres": ext.chemin_titres,
                                    "ligne_debut": ext.ligne_debut,
                                    "page": ext.page,
                                },
                                ensure_ascii=False,
                            ),
                        )
                        for ext, vec in zip(extraits, vecteurs, strict=True)
                    ]
                    cur.executemany(
                        """
                        INSERT INTO rag.extraits_bge_m3 (
                            id_document, id_corpus, ordre, contenu, embedding, metadonnees
                        )
                        VALUES (%s, %s, %s, %s, %s::vector(1024), %s::jsonb);
                        """,
                        lignes_insertion,
                    )

                if existant:
                    rapport.documents_mis_a_jour += 1
                else:
                    rapport.documents_crees += 1
                rapport.extraits_indexes += len(extraits)
                if afficher_progression:
                    duree = time.perf_counter() - debut_fichier
                    debit = len(extraits) / duree if duree > 0 else 0.0
                    print(f"OK ({duree:.1f}s, {debit:.1f} extraits/s)", flush=True)

            except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
                raise ErreurBaseRAG(
                    f"Connexion PostgreSQL interrompue pendant l'indexation de '{source}' : {exc}"
                ) from exc
            except Exception as exc:
                rapport.erreurs.append(f"{source} : {exc}")
                if afficher_progression:
                    print(f"ERREUR : {exc}", flush=True)

        if purger_absents and not est_fichier_unique:
            rapport.documents_supprimes += supprimer_documents_absents(
                conn, id_corpus, sources_presentes
            )

    return rapport


def ingester_repertoire_donnees(
    racine_donnees: Path,
    parametres: ParametresRAG,
    client_ollama: ClientOllama,
    forcer: bool = False,
    purger_absents: bool = True,
    afficher_progression: bool = False,
) -> list[RapportIngestion]:
    """Ingère automatiquement chaque sous-dossier `donnees/<nom_corpus>/`."""
    rapports: list[RapportIngestion] = []
    for dossier_corpus in lister_dossiers_corpus(racine_donnees):
        if afficher_progression:
            print(f"\nIndexation du corpus '{dossier_corpus.name}' :", flush=True)
        rapport = ingester_dossier(
            dossier=dossier_corpus,
            nom_corpus=dossier_corpus.name,
            parametres=parametres,
            client_ollama=client_ollama,
            forcer=forcer,
            purger_absents=purger_absents,
            afficher_progression=afficher_progression,
        )
        rapports.append(rapport)
    return rapports
