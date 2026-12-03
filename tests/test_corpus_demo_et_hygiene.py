"""Tests de validité du corpus de démonstration et d'hygiène du dépôt public."""

from __future__ import annotations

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
    extensions_texte = {".py", ".md", ".sql", ".sh", ".ps1", ".yml", ".yaml", ".example", ".toml"}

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
        assert "\u2014" not in texte, f"Tiret cadratin détecté dans {chemin}"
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
