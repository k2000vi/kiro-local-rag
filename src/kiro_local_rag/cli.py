"""Interface en ligne de commande unique de kiro-local-rag."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from kiro_local_rag.api import lancer_serveur_api
from kiro_local_rag.config import ParametresRAG
from kiro_local_rag.db import (
    ErreurBaseRAG,
    lister_stats_corpus,
    ouvrir_connexion,
    verifier_sante_base,
)
from kiro_local_rag.ingest import (
    RapportIngestion,
    ingester_dossier,
    ingester_repertoire_donnees,
)
from kiro_local_rag.ollama_client import ClientOllama, ErreurOllama
from kiro_local_rag.retriever import formater_pied_sources, poser_question


def normaliser_nom_modele(nom: str) -> str:
    """Normalise un nom de modèle Ollama en ajoutant `:latest` lorsqu'aucun tag n'est précisé."""
    propre = nom.strip()
    if not propre:
        return ""
    return propre if ":" in propre else f"{propre}:latest"


def modele_deja_present(modele_cible: str, modeles_installes: list[str]) -> bool:
    """Vérifie si `modele_cible` est déjà présent dans la liste renvoyée par `/api/tags`."""
    cible = normaliser_nom_modele(modele_cible)
    if not cible:
        return False
    installes_norm = {normaliser_nom_modele(m) for m in modeles_installes}
    return cible in installes_norm


def _creer_client(cfg: ParametresRAG) -> ClientOllama:
    return ClientOllama(
        url_base=cfg.url_ollama,
        nb_threads=cfg.ollama_num_thread,
        context_length=cfg.ollama_context_length,
        keep_alive=cfg.ollama_keep_alive,
        delai_s=cfg.delai_http_s,
    )


def _afficher_rapport(rapport: RapportIngestion) -> None:
    print(
        f"Corpus '{rapport.corpus}' : "
        f"{rapport.fichiers_trouves} trouvé(s), "
        f"{rapport.documents_crees} créé(s), "
        f"{rapport.documents_mis_a_jour} mis à jour, "
        f"{rapport.documents_ignores} ignoré(s), "
        f"{rapport.documents_supprimes} supprimé(s), "
        f"{rapport.extraits_indexes} extrait(s) indexé(s)."
    )
    for err in rapport.erreurs:
        print(f"  Erreur : {err}", file=sys.stderr)


def _cmd_indexer(args: argparse.Namespace) -> int:
    cfg = ParametresRAG()
    racine = Path(args.dossier) if args.dossier else Path(cfg.dossier_donnees)
    purger = not args.sans_purge

    try:
        with _creer_client(cfg) as client:
            if args.corpus:
                cible = Path(args.dossier) if args.dossier else racine / args.corpus
                rapports = [
                    ingester_dossier(
                        dossier=cible,
                        nom_corpus=args.corpus,
                        parametres=cfg,
                        client_ollama=client,
                        forcer=args.forcer,
                        purger_absents=purger,
                        afficher_progression=True,
                    )
                ]
            else:
                rapports = ingester_repertoire_donnees(
                    racine_donnees=racine,
                    parametres=cfg,
                    client_ollama=client,
                    forcer=args.forcer,
                    purger_absents=purger,
                    afficher_progression=True,
                )
    except (FileNotFoundError, NotADirectoryError, ValueError, ErreurBaseRAG, ErreurOllama) as exc:
        print(f"Erreur d'indexation : {exc}", file=sys.stderr)
        return 1

    if not rapports:
        print(
            f"Aucun sous-dossier de corpus trouvé dans '{racine}'. "
            "Créez par exemple donnees/mon_corpus/ et déposez-y des fichiers .md, .txt ou .pdf."
        )
        return 0

    print("\nBilan de l'indexation :")
    nb_erreurs = 0
    for rapport in rapports:
        _afficher_rapport(rapport)
        nb_erreurs += len(rapport.erreurs)
    return 1 if nb_erreurs > 0 else 0


def _cmd_pull_modeles(args: argparse.Namespace) -> int:
    cfg = ParametresRAG()
    modeles_requis = [cfg.modele_embedding, cfg.modele_generation]
    if cfg.activer_rerank or args.tous:
        modeles_requis.append(cfg.modele_rerank)

    # Déduplication normalisée (ex. bge-m3 et bge-m3:latest) en conservant l'ordre
    a_verifier: list[str] = []
    vus: set[str] = set()
    for m in modeles_requis:
        norm = normaliser_nom_modele(m)
        if norm and norm not in vus:
            vus.add(norm)
            a_verifier.append(m.strip())

    try:
        with _creer_client(cfg) as client:
            installes = client.lister_modeles()
            for modele in a_verifier:
                if modele_deja_present(modele, installes):
                    print(f"Modèle déjà présent : {modele}", flush=True)
                    continue
                print(f"Téléchargement du modèle '{modele}'...", flush=True)
                client.telecharger_modele(
                    modele,
                    sur_progression=lambda statut: print(f"  {statut}", flush=True),
                )
                print(f"Modèle prêt : {modele}", flush=True)
    except ErreurOllama as exc:
        print(f"Erreur lors du téléchargement des modèles : {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_statut(_args: argparse.Namespace) -> int:
    cfg = ParametresRAG()
    base_ok = verifier_sante_base(cfg)
    modeles: list[str] = []
    with _creer_client(cfg) as client:
        ollama_ok = client.est_joignable(delai_s=3.0)
        if ollama_ok:
            try:
                modeles = client.lister_modeles()
            except ErreurOllama:
                ollama_ok = False

    print(
        f"PostgreSQL ({cfg.rag_pg_host}:{cfg.rag_pg_port}/{cfg.rag_pg_db}) : "
        + ("OK" if base_ok else "INDISPONIBLE")
    )
    print(f"Ollama ({cfg.url_ollama}) : " + ("OK" if ollama_ok else "INDISPONIBLE"))
    print(
        f"Configuration : gen={cfg.modele_generation}, embed={cfg.modele_embedding}, "
        f"rerank={'actif (' + cfg.modele_rerank + ')' if cfg.activer_rerank else 'inactif'}, "
        f"ctx={cfg.ollama_context_length}"
    )
    if modeles:
        print(f"Modèles Ollama installés ({len(modeles)}) : {', '.join(sorted(modeles))}")

    if base_ok:
        try:
            with ouvrir_connexion(cfg, autocommit=True) as conn:
                stats = lister_stats_corpus(conn)
            if stats:
                print("\nCorpus indexés :")
                for ligne in stats:
                    print(
                        f"- rag:{ligne['nom']} : {ligne['nb_documents']} document(s), "
                        f"{ligne['nb_extraits_bge_m3']} extrait(s)"
                    )
            else:
                print("\nAucun corpus indexé pour le moment.")
        except ErreurBaseRAG as exc:
            print(f"Erreur lecture corpus : {exc}", file=sys.stderr)
            return 1

    return 0 if (base_ok and ollama_ok) else 1


def _cmd_question(args: argparse.Namespace) -> int:
    cfg = ParametresRAG()
    try:
        with _creer_client(cfg) as client:
            resultat = poser_question(
                question=args.question,
                nom_corpus=args.corpus,
                parametres=cfg,
                client_ollama=client,
                top_k=args.top_k,
                activer_rerank=args.rerank,
            )
    except (ErreurBaseRAG, ErreurOllama, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1

    print(resultat.reponse + formater_pied_sources(resultat.extraits))
    if resultat.avertissement:
        print(f"\nAvertissement : {resultat.avertissement}", file=sys.stderr)
    return 0


def _cmd_setup(args: argparse.Namespace) -> int:
    try:
        from kiro_local_rag.setup import executer_assistant_setup
    except ImportError:
        print(
            "Le module d'assistant matériel (setup) n'est pas encore disponible.",
            file=sys.stderr,
        )
        return 1
    return executer_assistant_setup(
        fichier_sonde=args.sonde,
        fichier_env=args.sortie_env,
        fichier_env_existant=args.env_existant,
        non_interactif=args.non_interactif,
    )


def construire_parseur() -> argparse.ArgumentParser:
    """Construit le parseur d'arguments principal de la CLI."""
    parseur = argparse.ArgumentParser(
        prog="kiro-local-rag",
        description="RAG hybride 100 % local pour Kiro v4.0.",
    )
    sous_cmd = parseur.add_subparsers(dest="commande", required=True)

    p_api = sous_cmd.add_parser("api", help="Lance le serveur FastAPI OpenAI-compatible.")
    p_api.add_argument("--host", default=None, help="Adresse d'écoute (défaut : RAG_API_HOST).")
    p_api.add_argument("--port", type=int, default=None, help="Port d'écoute (défaut : 11435).")

    p_idx = sous_cmd.add_parser(
        "indexer", help="Indexe les dossiers donnees/<corpus>/ (.md, .txt, .pdf)."
    )
    p_idx.add_argument("--dossier", default=None, help="Dossier cible (défaut : RAG_DATA_DIR).")
    p_idx.add_argument("--corpus", default=None, help="Nom d'un corpus spécifique à indexer.")
    p_idx.add_argument(
        "--forcer", action="store_true", help="Réindexe même les fichiers inchangés."
    )
    p_idx.add_argument(
        "--sans-purge",
        action="store_true",
        help="Conserve en base les documents supprimés du disque.",
    )

    p_pull = sous_cmd.add_parser(
        "pull-modeles", help="Télécharge sur Ollama les modèles manquants du profil actif."
    )
    p_pull.add_argument(
        "--tous",
        action="store_true",
        help="Télécharge aussi le modèle de reranking même s'il est désactivé.",
    )

    sous_cmd.add_parser("statut", help="Affiche l'état de PostgreSQL, d'Ollama et des corpus.")

    p_q = sous_cmd.add_parser("question", help="Pose une question directe à un corpus.")
    p_q.add_argument("question", help="Question en français.")
    p_q.add_argument("--corpus", default="tous", help="Nom du corpus (défaut : tous).")
    p_q.add_argument("--top-k", type=int, default=None, help="Nombre d'extraits retenus.")
    p_q.add_argument(
        "--rerank",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Active ou désactive le reranking pour cette question.",
    )

    p_setup = sous_cmd.add_parser(
        "setup", help="Assistant de détection matérielle et génération du fichier .env."
    )
    p_setup.add_argument("--sonde", default=None, help="Chemin vers le JSON matériel de l'hôte.")
    p_setup.add_argument("--sortie-env", default=".env", help="Chemin du fichier .env à écrire.")
    p_setup.add_argument(
        "--env-existant",
        default=None,
        help="Chemin d'un fichier .env existant pour conserver le mot de passe PostgreSQL.",
    )
    p_setup.add_argument(
        "--non-interactif",
        action="store_true",
        help="Accepte automatiquement le profil recommandé sans poser de question.",
    )

    return parseur


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée console `kiro-local-rag`."""
    parseur = construire_parseur()
    args = parseur.parse_args(argv)

    try:
        if args.commande == "api":
            lancer_serveur_api(hote=args.host, port=args.port)
            return 0
        if args.commande == "indexer":
            return _cmd_indexer(args)
        if args.commande == "pull-modeles":
            return _cmd_pull_modeles(args)
        if args.commande == "statut":
            return _cmd_statut(args)
        if args.commande == "question":
            return _cmd_question(args)
        if args.commande == "setup":
            return _cmd_setup(args)
    except ValidationError as exc:
        print(
            f"Configuration .env invalide : {exc}\n"
            "Relancez installer.bat ou installer.sh pour régénérer une configuration valide.",
            file=sys.stderr,
        )
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
