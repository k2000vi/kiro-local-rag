"""Tests unitaires du découpage Markdown, texte brut et PDF."""

from __future__ import annotations

from kiro_local_rag.chunking import (
    decouper_document,
    decouper_markdown,
    decouper_pages_pdf,
    decouper_texte_brut,
    extraire_titre_markdown,
)
from kiro_local_rag.extracteurs import DocumentExtrait, PageDocument


def test_extraire_titre_ignore_blocs_code() -> None:
    md = "```bash\n# Commentaire dans un bloc\n```\n\n# Vrai titre\n\nTexte."
    assert extraire_titre_markdown(md, nom_repli="repli") == "Vrai titre"


def test_decouper_markdown_conserve_hierarchie_et_code() -> None:
    md = (
        "# Guide\n\nIntro.\n\n"
        "## Installation\n\n"
        "```python\n# Pas un titre\nprint('ok')\n```\n\n"
        "Explication finale."
    )
    extraits = decouper_markdown(md, taille_cible=500, chevauchement=50)
    assert len(extraits) == 2
    assert extraits[0].titre_section == "Guide"
    assert extraits[1].chemin_titres == ["Guide", "Installation"]
    assert "# Pas un titre" in extraits[1].contenu


def test_decouper_texte_brut_avec_chevauchement() -> None:
    texte = "\n\n".join(f"Paragraphe {i} " + ("mot " * 30) for i in range(5))
    extraits = decouper_texte_brut(
        texte, taille_cible=250, chevauchement=40, titre_document="Notes"
    )
    assert len(extraits) >= 3
    assert all(ext.ligne_debut == 1 for ext in extraits)
    assert all(ext.contenu.startswith("[Section : Notes]") for ext in extraits)


def test_decouper_pages_pdf_conserve_numero_page() -> None:
    pages = [
        PageDocument(numero_page=1, texte="Contenu de la première page."),
        PageDocument(numero_page=3, texte="Contenu de la troisième page."),
    ]
    extraits = decouper_pages_pdf(
        pages, taille_cible=300, chevauchement=30, titre_document="Manuel"
    )
    assert len(extraits) == 2
    assert extraits[0].page == 1
    assert extraits[0].titre_section == "Page 1"
    assert extraits[1].page == 3
    assert extraits[1].titre_section == "Page 3"


def test_decouper_document_dispatch() -> None:
    doc = DocumentExtrait(
        type_source="pdf",
        titre="Doc",
        hash_contenu="abc",
        texte_brut="Page unique",
        pages=[PageDocument(numero_page=1, texte="Page unique")],
        nb_pages=1,
    )
    extraits = decouper_document(doc, taille_cible=300, chevauchement=30)
    assert len(extraits) == 1
    assert extraits[0].page == 1
