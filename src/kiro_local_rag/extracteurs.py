"""Extraction de contenu pour les documents Markdown, texte brut et PDF."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from kiro_local_rag.chunking import extraire_titre_markdown

EXTENSIONS_SUPPORTEES = frozenset({".md", ".markdown", ".txt", ".pdf"})
MOTIF_ESPACES_MULTIPLES = re.compile(r"[ \t]{2,}")
MOTIF_SAUTS_MULTIPLES = re.compile(r"\n{3,}")


class ErreurExtraction(RuntimeError):
    """Erreur levée lorsqu'un document ne peut pas être lu ou décodé proprement."""


@dataclass(frozen=True)
class PageDocument:
    """Contenu textuel extrait d'une page individuelle (notamment PDF)."""

    numero_page: int
    texte: str


@dataclass(frozen=True)
class DocumentExtrait:
    """Représentation normalisée d'un document prêt pour le découpage en extraits."""

    type_source: str
    titre: str
    hash_contenu: str
    texte_brut: str
    pages: list[PageDocument] = field(default_factory=list)
    nb_pages: int | None = None


def calculer_sha256_octets(donnees: bytes) -> str:
    """Calcule l'empreinte SHA-256 hexadécimale d'un contenu binaire."""
    return hashlib.sha256(donnees).hexdigest()


def _nettoyer_texte_pdf(texte: str) -> str:
    """Normalise les retours à la ligne et espaces redondants extraits d'un PDF."""
    normalise = texte.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lignes = [MOTIF_ESPACES_MULTIPLES.sub(" ", ligne).strip() for ligne in normalise.splitlines()]
    fusionne = "\n".join(lignes)
    return MOTIF_SAUTS_MULTIPLES.sub("\n\n", fusionne).strip()


def _extraire_titre_texte(texte: str, nom_repli: str) -> str:
    """Retourne la première ligne non vide courte d'un texte brut, sinon `nom_repli`."""
    for ligne in texte.splitlines():
        propre = ligne.strip()
        if propre:
            return propre[:120] if len(propre) <= 120 else nom_repli
    return nom_repli


def extraire_document(chemin: Path, octets: bytes | None = None) -> DocumentExtrait:
    """Extrait le texte structuré d'un fichier `.md`, `.markdown`, `.txt` ou `.pdf`."""
    extension = chemin.suffix.lower()
    if extension not in EXTENSIONS_SUPPORTEES:
        raise ErreurExtraction(
            f"Format non pris en charge pour '{chemin.name}' "
            f"(extensions acceptées : {', '.join(sorted(EXTENSIONS_SUPPORTEES))})."
        )

    contenu_octets = octets if octets is not None else chemin.read_bytes()
    empreinte = calculer_sha256_octets(contenu_octets)

    if extension in {".md", ".markdown"}:
        texte = contenu_octets.decode("utf-8-sig", errors="replace").replace("\x00", "")
        titre = extraire_titre_markdown(texte, nom_repli=chemin.stem)
        return DocumentExtrait(
            type_source="markdown",
            titre=titre,
            hash_contenu=empreinte,
            texte_brut=texte,
        )

    if extension == ".txt":
        texte = contenu_octets.decode("utf-8-sig", errors="replace").replace("\x00", "")
        titre = _extraire_titre_texte(texte, nom_repli=chemin.stem)
        return DocumentExtrait(
            type_source="txt",
            titre=titre,
            hash_contenu=empreinte,
            texte_brut=texte,
        )

    return _extraire_pdf(chemin=chemin, octets=contenu_octets, empreinte=empreinte)


def _extraire_pdf(chemin: Path, octets: bytes, empreinte: str) -> DocumentExtrait:
    """Extrait le texte page par page d'un fichier PDF via pypdf."""
    try:
        lecteur = PdfReader(io.BytesIO(octets))
    except (PdfReadError, Exception) as exc:
        raise ErreurExtraction(f"Impossible de lire le PDF '{chemin.name}' : {exc}") from exc

    if lecteur.is_encrypted:
        try:
            resultat_dechiffrement = lecteur.decrypt("")
        except Exception as exc:
            raise ErreurExtraction(
                f"Le PDF '{chemin.name}' est protégé par mot de passe et ne peut pas être indexé."
            ) from exc
        if not resultat_dechiffrement:
            raise ErreurExtraction(
                f"Le PDF '{chemin.name}' est protégé par mot de passe et ne peut pas être indexé."
            )

    titre_meta = ""
    if lecteur.metadata and getattr(lecteur.metadata, "title", None):
        titre_meta = str(lecteur.metadata.title).strip()
    titre = titre_meta or chemin.stem

    pages: list[PageDocument] = []
    for numero, page in enumerate(lecteur.pages, start=1):
        try:
            texte_page = page.extract_text() or ""
        except Exception as exc:
            raise ErreurExtraction(
                f"Erreur d'extraction sur la page {numero} du PDF '{chemin.name}' : {exc}"
            ) from exc
        propre = _nettoyer_texte_pdf(texte_page)
        if propre:
            pages.append(PageDocument(numero_page=numero, texte=propre))

    texte_complet = "\n\n".join(p.texte for p in pages)
    return DocumentExtrait(
        type_source="pdf",
        titre=titre,
        hash_contenu=empreinte,
        texte_brut=texte_complet,
        pages=pages,
        nb_pages=len(lecteur.pages),
    )
