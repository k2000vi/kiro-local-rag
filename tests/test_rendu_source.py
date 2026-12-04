"""Tests unitaires du rendu HTML sûr des documents sources Markdown et texte."""

from __future__ import annotations

from kiro_local_rag.rendu_source import (
    convertir_markdown_en_html,
    formater_inline_markdown,
    rendre_page_source_markdown,
)


def test_convertir_markdown_structure_et_ancres_lignes() -> None:
    doc = (
        "# Titre principal\n"
        "\n"
        "Paragraphe avec **gras**, *italique* et `code_sans_italique`.\n"
        "Deuxième ligne du paragraphe.\n"
        "\n"
        "## Liste et tableau\n"
        "\n"
        "- Puce A\n"
        "- Puce B\n"
        "\n"
        "1. Étape 1\n"
        "2. Étape 2\n"
        "\n"
        "| Col1 | Col2 |\n"
        "|---|---|\n"
        "| Val1 | Val2 |\n"
        "\n"
        "```bash\n"
        "echo <tag>\n"
        "```\n"
        "\n"
        "> Citation utile\n"
    )
    rendu = convertir_markdown_en_html(doc)
    assert '<h1 id="L1">Titre principal</h1>' in rendu
    assert '<p id="L3">Paragraphe avec <strong>gras</strong>, <em>italique</em>' in rendu
    assert "<code>code_sans_italique</code>" in rendu
    assert '<span id="L4"></span>Deuxième ligne du paragraphe.' in rendu
    assert '<h2 id="L6">Liste et tableau</h2>' in rendu
    assert '<li id="L8">Puce A</li>' in rendu
    assert '<li id="L11">Étape 1</li>' in rendu
    assert '<table id="L14">' in rendu
    assert '<tr id="L16"><td>Val1</td><td>Val2</td></tr>' in rendu
    assert '<pre id="L18"><code>echo &lt;tag&gt;</code></pre>' in rendu
    assert '<blockquote id="L22"><p>Citation utile</p></blockquote>' in rendu


def test_formater_inline_bloque_xss_et_liens_javascript() -> None:
    resultat = formater_inline_markdown(
        "Voir [doc](https://example.org/a) et [piege](javascript:alert(1)) et <img src=x onerror=1>"
    )
    assert (
        '<a href="https://example.org/a" target="_blank" rel="noopener noreferrer">doc</a>'
        in resultat
    )
    assert 'href="javascript:' not in resultat
    assert "&lt;img src=x onerror=1&gt;" in resultat
    assert "<img" not in resultat


def test_rendre_page_source_markdown_navigation_et_echappement_titre() -> None:
    page = rendre_page_source_markdown("demo", "a<script>.md", "# Bonjour\n")
    assert "&lt;script&gt;" in page
    assert "<script>" not in page
    assert 'href="?vue=lignes"' in page
    assert 'href="?brut=1"' in page
