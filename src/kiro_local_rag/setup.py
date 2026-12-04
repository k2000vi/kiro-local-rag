"""Assistant interactif de détection matérielle et de génération du fichier `.env`."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from kiro_local_rag.ollama_client import ClientOllama, ErreurOllama
from kiro_local_rag.profils import (
    ORDRE_PROFILS,
    PROFILS_DISPONIBLES,
    InfosMateriel,
    RecommandationInstallation,
    generer_contenu_env,
    generer_mot_de_passe_aleatoire,
    lire_mot_de_passe_existant,
    recommander_installation,
)

URL_OLLAMA_NATIF_DOCKER = "http://host.docker.internal:11434"


def charger_infos_sonde(fichier_sonde: str | None) -> InfosMateriel:
    """Charge le fichier JSON généré par `detect_host.ps1` ou `detect_host.sh`."""
    if not fichier_sonde:
        return InfosMateriel()

    chemin = Path(fichier_sonde)
    if not chemin.exists():
        return InfosMateriel()

    try:
        donnees: dict[str, Any] = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return InfosMateriel()

    modeles_bruts = donnees.get("modeles_natifs") or []
    modeles = [str(m).strip() for m in modeles_bruts if str(m).strip()]

    ram_docker_brut = donnees.get("ram_docker_go")
    ram_docker = float(ram_docker_brut) if ram_docker_brut not in (None, "", 0, 0.0) else None

    return InfosMateriel(
        os_nom=str(donnees.get("os_nom") or "linux").lower(),
        architecture=str(donnees.get("architecture") or "x86_64").lower(),
        coeurs_physiques=max(int(donnees.get("coeurs_physiques") or 4), 1),
        coeurs_logiques=max(int(donnees.get("coeurs_logiques") or 4), 1),
        ram_totale_go=max(float(donnees.get("ram_totale_go") or 16.0), 2.0),
        ram_docker_go=ram_docker,
        gpu_nvidia=bool(donnees.get("gpu_nvidia", False)),
        gpu_nom=str(donnees.get("gpu_nom") or "").strip(),
        gpu_vram_go=max(float(donnees.get("gpu_vram_go") or 0.0), 0.0),
        docker_gpu_disponible=bool(donnees.get("docker_gpu_disponible", False)),
        ollama_natif_detecte=bool(donnees.get("ollama_natif_detecte", False)),
        ollama_natif_joignable_docker=bool(donnees.get("ollama_natif_joignable_docker", False)),
        modeles_natifs=modeles,
    )


def tester_ollama_natif_depuis_docker(
    url: str = URL_OLLAMA_NATIF_DOCKER,
) -> tuple[bool, list[str]]:
    """Teste réellement la connexion à l'Ollama natif depuis le conteneur Docker."""
    with ClientOllama(url_base=url, delai_s=3.0) as client:
        if not client.est_joignable(delai_s=2.5):
            return False, []
        try:
            return True, client.lister_modeles()
        except ErreurOllama:
            return True, []


def _afficher_aide_ollama_natif(os_nom: str) -> None:
    """Affiche la marche à suivre concise pour ouvrir l'accès local à Ollama natif."""
    print("\nPour autoriser Docker à joindre votre serveur Ollama natif :")
    if os_nom == "windows":
        print("  Option 1 (la plus simple) : ouvrez les réglages d'Ollama Desktop et activez")
        print("    'Expose Ollama to the network', puis redémarrez Ollama.")
        print("  Option 2 (PowerShell) :")
        print('    setx OLLAMA_HOST "0.0.0.0:11434"')
        print("    (puis redémarrez Ollama et relancez installer.bat)")
    elif os_nom == "darwin":
        print(
            "  Option 1 : ouvrez les réglages d'Ollama et activez 'Expose Ollama to the network'."
        )
        print("  Option 2 (Terminal) :")
        print("    launchctl setenv OLLAMA_HOST 0.0.0.0:11434")
        print("    (puis redémarrez Ollama et relancez ./installer.sh)")
    else:
        print("  Ajoutez dans /etc/systemd/system/ollama.service.d/override.conf :")
        print('    [Service]\n    Environment="OLLAMA_HOST=0.0.0.0:11434"')
        print("  Puis : sudo systemctl daemon-reload && sudo systemctl restart ollama")
        print("  Enfin, relancez ./installer.sh.")


def _afficher_resume_materiel(infos: InfosMateriel) -> None:
    print("\nDiagnostic matériel détecté :")
    print(f"  Système      : {infos.os_nom} ({infos.architecture})")
    print(
        f"  Processeur   : {infos.coeurs_physiques} coeurs physiques / "
        f"{infos.coeurs_logiques} logiques"
    )
    ram_txt = f"{infos.ram_totale_go:.1f} Go"
    if infos.ram_docker_go:
        ram_txt += f" (Docker/WSL2 : {infos.ram_docker_go:.1f} Go)"
    print(f"  Mémoire RAM  : {ram_txt}")
    if infos.gpu_nvidia:
        print(f"  GPU NVIDIA   : {infos.gpu_nom or 'détecté'} ({infos.gpu_vram_go:.1f} Go VRAM)")
    elif infos.est_apple_silicon:
        print("  GPU          : Apple Silicon (Metal disponible avec Ollama natif)")
    else:
        print("  GPU          : aucun GPU dédié détecté (mode CPU)")

    if infos.ollama_natif_detecte:
        etat = (
            "joignable depuis Docker"
            if infos.ollama_natif_joignable_docker
            else "détecté sur l'hôte mais bloqué depuis Docker"
        )
        print(f"  Ollama natif : {etat}")
    else:
        print("  Ollama natif : non détecté sur le port 11434")


def _afficher_recommandation(reco: RecommandationInstallation) -> None:
    p = reco.profil
    print("\nConfiguration recommandée :")
    print(f"  Profil       : {p.identifiant} ({p.libelle})")
    print(f"  Moteur Ollama: {reco.mode_ollama} ({reco.ollama_base_url})")
    print(f"  Modèle LLM   : {reco.modele_generation}")
    print(f"  Embedding    : {p.modele_embedding}")
    etat_rerank = (
        f"activé ({p.modele_rerank}, {p.candidats_rerank} candidats)"
        if p.activer_rerank
        else "désactivé"
    )
    print(f"  Reranking    : {etat_rerank}")
    print(
        f"  Réglages     : top_k={p.top_k}, chunk={p.chunk_size}, "
        f"ctx={p.context_length}, num_thread={reco.num_thread or 'auto'}"
    )
    print(f"  Latence visée: {p.latence_estimee}")
    for avert in reco.avertissements:
        print(f"  Note         : {avert}")


def executer_assistant_setup(
    fichier_sonde: str | None = None,
    fichier_env: str = ".env",
    fichier_env_existant: str | None = None,
    non_interactif: bool = False,
    fonction_input: Callable[[str], str] = input,
    fonction_test_ollama: Callable[[], tuple[bool, list[str]]] | None = None,
) -> int:
    """Exécute le diagnostic matériel, interagit si besoin et écrit `.env`."""
    infos = charger_infos_sonde(fichier_sonde)

    # Test réel depuis le conteneur Docker vers host.docker.internal:11434
    testeur = fonction_test_ollama or tester_ollama_natif_depuis_docker
    joignable_docker, modeles_docker = testeur()
    if joignable_docker:
        infos = replace(
            infos,
            ollama_natif_detecte=True,
            ollama_natif_joignable_docker=True,
            modeles_natifs=modeles_docker or infos.modeles_natifs,
        )
    elif infos.ollama_natif_detecte:
        infos = replace(infos, ollama_natif_joignable_docker=False)

    _afficher_resume_materiel(infos)

    # Cas spécifique : Ollama natif actif sur le PC mais bloqué depuis Docker
    natif_bloque = infos.ollama_natif_detecte and not infos.ollama_natif_joignable_docker
    if natif_bloque and not non_interactif:
        print("\nVotre serveur Ollama natif n'est pas joignable depuis Docker.")
        print(
            "  [1] Utiliser Ollama intégré dans Docker "
            "(recommandé, sans conflit avec le port 11434)"
        )
        print(
            "  [2] Afficher la marche à suivre en 2 lignes "
            "pour autoriser Ollama natif, puis quitter"
        )
        try:
            choix_natif = fonction_input("Votre choix [1] : ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nInstallation annulée.")
            return 2
        if choix_natif == "2":
            _afficher_aide_ollama_natif(infos.os_nom)
            return 2

    reco = recommander_installation(infos)
    _afficher_recommandation(reco)

    modele_choisi: str | None = None
    if not non_interactif:
        print(
            "\nAppuyez sur Entrée pour accepter cette configuration, "
            "ou tapez 'p' pour choisir un autre profil."
        )
        try:
            choix = fonction_input("Validation [Entrée / p / q pour annuler] : ").strip().lower()
            if choix == "q":
                print("Installation annulée.")
                return 2
            if choix == "p":
                print("\nProfils disponibles :")
                for idx, cle in enumerate(ORDRE_PROFILS, start=1):
                    prof = PROFILS_DISPONIBLES[cle]
                    rerank_lbl = "oui" if prof.activer_rerank else "non"
                    print(
                        f"  [{idx}] {prof.identifiant:<14} : {prof.libelle} "
                        f"({prof.modele_generation}, rerank={rerank_lbl})"
                    )
                sel = fonction_input(
                    "Numéro du profil [Entrée pour garder la recommandation] : "
                ).strip()
                if sel.isdigit() and 1 <= int(sel) <= len(ORDRE_PROFILS):
                    cle_profil = ORDRE_PROFILS[int(sel) - 1]
                    reco = recommander_installation(
                        infos,
                        forcer_mode_ollama=reco.mode_ollama,
                        forcer_profil=cle_profil,
                    )
                    _afficher_recommandation(reco)

            if reco.mode_ollama == "natif" and reco.modeles_compatibles_detectes:
                print("\nModèles déjà présents dans votre Ollama natif :")
                for idx, nom_m in enumerate(reco.modeles_compatibles_detectes, start=1):
                    print(f"  [{idx}] {nom_m}")
                invite_modele = (
                    "Réutiliser un modèle existant ? "
                    f"[Numéro ou Entrée pour '{reco.modele_generation}'] : "
                )
                choix_m = fonction_input(invite_modele).strip()
                if choix_m.isdigit() and 1 <= int(choix_m) <= len(
                    reco.modeles_compatibles_detectes
                ):
                    modele_choisi = reco.modeles_compatibles_detectes[int(choix_m) - 1]
        except (EOFError, KeyboardInterrupt):
            print("\nInstallation annulée.")
            return 2

    chemin_env = Path(fichier_env)
    chemin_source_mdp = Path(fichier_env_existant) if fichier_env_existant else chemin_env
    mdp_existant = lire_mot_de_passe_existant(chemin_source_mdp)
    mot_de_passe = mdp_existant or generer_mot_de_passe_aleatoire()
    contenu_env = generer_contenu_env(
        recommandation=reco,
        mot_de_passe_pg=mot_de_passe,
        modele_generation_override=modele_choisi,
    )

    try:
        chemin_env.write_text(contenu_env, encoding="utf-8", newline="\n")
        if os.name == "posix":
            os.chmod(chemin_env, 0o600)
    except OSError as exc:
        print(f"Impossible d'écrire '{chemin_env}' : {exc}", file=sys.stderr)
        return 1

    action_mdp = "conservé depuis .env existant" if mdp_existant else "généré aléatoirement"
    print(f"\nFichier '{chemin_env}' écrit avec succès (mot de passe PostgreSQL {action_mdp}).")
    return 0
