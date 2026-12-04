"""Tests de validité du corpus de démonstration et d'hygiène du dépôt public."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kiro_local_rag.chunking import decouper_document
from kiro_local_rag.extracteurs import extraire_document
from kiro_local_rag.ingest import lister_fichiers_supportes

RACINE_PROJET = Path(__file__).resolve().parent.parent


def test_corpus_demonstration_valide_et_decoupable() -> None:
    dossier_demo = RACINE_PROJET / "donnees" / "exemple_demarrage"
    assert dossier_demo.is_dir()

    fichiers = lister_fichiers_supportes(dossier_demo)
    assert len(fichiers) >= 3

    total_extraits = 0
    for fichier in fichiers:
        doc = extraire_document(fichier)
        extraits = decouper_document(doc, taille_cible=1500, chevauchement=200)
        assert len(extraits) >= 1
        assert doc.titre.strip() != ""
        total_extraits += len(extraits)

    assert total_extraits >= 6


def test_hygiene_depot_public() -> None:
    dossiers_verifies = [
        RACINE_PROJET / "src",
        RACINE_PROJET / "tests",
        RACINE_PROJET / "sql",
        RACINE_PROJET / "donnees" / "exemple_demarrage",
        RACINE_PROJET / "docs",
        RACINE_PROJET / "scripts",
        RACINE_PROJET / "prompts-kiro",
    ]
    fichiers_racine = [
        RACINE_PROJET / "README.md",
        RACINE_PROJET / ".env.example",
        RACINE_PROJET / "docker-compose.yml",
        RACINE_PROJET / "pyproject.toml",
        RACINE_PROJET / "Dockerfile.rag-db",
        RACINE_PROJET / "Dockerfile.rag-api",
        RACINE_PROJET / "installer.bat",
        RACINE_PROJET / "installer.sh",
        RACINE_PROJET / "indexer.bat",
        RACINE_PROJET / "indexer.sh",
        RACINE_PROJET / "donnees" / "README.md",
    ]
    extensions_texte = {
        ".py",
        ".md",
        ".sql",
        ".sh",
        ".ps1",
        ".yml",
        ".yaml",
        ".example",
        ".toml",
        ".json",
    }

    cibles: list[Path] = [f for f in fichiers_racine if f.exists()]
    for dossier in dossiers_verifies:
        if not dossier.exists():
            continue
        for chemin in dossier.rglob("*"):
            if chemin.is_file() and chemin.suffix.lower() in extensions_texte:
                cibles.append(chemin)

    assert len(cibles) >= 20
    motif_chemin_perso = "C:\\" + "Users\\"

    for chemin in cibles:
        octets = chemin.read_bytes()
        assert not octets.startswith(b"\xef\xbb\xbf"), f"BOM UTF-8 détecté dans {chemin}"
        if chemin.suffix.lower() == ".sh":
            assert b"\r" not in octets, f"Fin de ligne CRLF détectée dans {chemin}"
        texte = octets.decode("utf-8")
        assert motif_chemin_perso.lower() not in texte.lower(), (
            f"Chemin personnel détecté dans {chemin}"
        )


def test_env_example_sans_mot_de_passe_en_dur() -> None:
    contenu = (RACINE_PROJET / ".env.example").read_text(encoding="utf-8")
    lignes_mdp = [
        ligne.strip()
        for ligne in contenu.splitlines()
        if ligne.strip().startswith("RAG_PG_PASSWORD=")
    ]
    assert lignes_mdp == ["RAG_PG_PASSWORD="]


def test_prompts_kiro_json_valides() -> None:
    dossier_prompts = RACINE_PROJET / "prompts-kiro"
    assert dossier_prompts.is_dir()

    fichiers = sorted(dossier_prompts.glob("*.json"))
    assert len(fichiers) >= 5

    noms_vus: set[str] = set()
    for fichier in fichiers:
        octets = fichier.read_bytes()
        assert not octets.startswith(b"\xef\xbb\xbf"), f"BOM UTF-8 détecté dans {fichier}"
        donnees = json.loads(octets.decode("utf-8"))
        assert donnees.get("_minou_prompt") is True, f"Champ _minou_prompt absent dans {fichier}"
        nom = donnees.get("nom")
        contenu = donnees.get("contenu")
        assert isinstance(nom, str) and nom.strip() != ""
        assert isinstance(contenu, str) and contenu.strip() != ""
        assert nom not in noms_vus, f"Nom de prompt en doublon : {nom}"
        noms_vus.add(nom)


def test_scripts_bat_sans_parentheses_non_echappees_dans_blocs() -> None:
    motif_parenthese_brute = re.compile(r"(?<!\^)[()]")
    for nom_script in ("installer.bat", "indexer.bat"):
        lignes = (RACINE_PROJET / nom_script).read_text(encoding="utf-8").splitlines()
        profondeur_bloc = 0
        for num_ligne, ligne in enumerate(lignes, start=1):
            propre = ligne.strip()
            if propre.startswith(")"):
                profondeur_bloc = max(0, profondeur_bloc - 1)
            if profondeur_bloc > 0 and propre.lower().startswith("echo "):
                assert not motif_parenthese_brute.search(propre), (
                    f"Parenthèse non échappée dans {nom_script}:{num_ligne} -> {propre}"
                )
            if propre.endswith("(") and not propre.lower().startswith("rem "):
                profondeur_bloc += 1
