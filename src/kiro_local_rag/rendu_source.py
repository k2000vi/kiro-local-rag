"""Rendu HTML local, autonome et échappé des documents sources (.md, .txt)."""

from __future__ import annotations

import html
import re

_RE_TITRE = re.compile(r"^(#{1,6})\s+(.*)$")
_RE_LISTE_PUCE = re.compile(r"^\s*[-*]\s+(.*)$")
_RE_LISTE_ORD = re.compile(r"^\s*\d+\.\s+(.*)$")
_RE_SEPARATEUR = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
_RE_SEP_TABLE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")
_RE_CODE_INLINE = re.compile(r"`([^`]+)`")
_RE_LIEN_MD = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_RE_GRAS = re.compile(r"\*\*([^*]+)\*\*")
_RE_ITALIQUE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def formater_inline_markdown(texte: str) -> str:
    """Convertit les motifs Markdown inline sûrs après échappement HTML complet."""
    echappe = html.escape(texte, quote=True)

    blocs_code: list[str] = []

    def _capturer_code(match: re.Match[str]) -> str:
        index = len(blocs_code)
        blocs_code.append(f"<code>{match.group(1)}</code>")
        return f"\x00CODE{index}\x00"

    courant = _RE_CODE_INLINE.sub(_capturer_code, echappe)

    def _remplacer_lien(match: re.Match[str]) -> str:
        libelle, url = match.group(1), match.group(2)
        if url.startswith(("http://", "https://")):
            return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{libelle}</a>'
        return match.group(0)

    courant = _RE_LIEN_MD.sub(_remplacer_lien, courant)
    courant = _RE_GRAS.sub(r"<strong>\1</strong>", courant)
    courant = _RE_ITALIQUE.sub(r"<em>\1</em>", courant)

    for index, snippet in enumerate(blocs_code):
        courant = courant.replace(f"\x00CODE{index}\x00", snippet)
    return courant


def _decouper_cellules_table(ligne: str) -> list[str]:
    """Découpe une ligne de tableau Markdown en liste de cellules nettoyées."""
    propre = ligne.strip()
    if propre.startswith("|"):
        propre = propre[1:]
    if propre.endswith("|"):
        propre = propre[:-1]
    return [cellule.strip() for cellule in propre.split("|")]


def convertir_markdown_en_html(contenu: str) -> str:
    """Convertit un document Markdown en HTML sûr avec ancres `id="L<n>"` par ligne."""
    lignes = contenu.splitlines()
    blocs: list[str] = []
    i = 0
    total = len(lignes)

    while i < total:
        ligne = lignes[i]
        num = i + 1
        depouille = ligne.strip()

        if not depouille:
            i += 1
            continue

        # Bloc de code délimité par ```
        if depouille.startswith("```"):
            debut = num
            i += 1
            corps_code: list[str] = []
            while i < total and not lignes[i].strip().startswith("```"):
                corps_code.append(html.escape(lignes[i], quote=False))
                i += 1
            if i < total:
                i += 1
            blocs.append(f'<pre id="L{debut}"><code>' + "\n".join(corps_code) + "</code></pre>")
            continue

        # Titres # à ######
        m_titre = _RE_TITRE.match(ligne)
        if m_titre:
            niveau = len(m_titre.group(1))
            texte_titre = formater_inline_markdown(m_titre.group(2).strip())
            blocs.append(f'<h{niveau} id="L{num}">{texte_titre}</h{niveau}>')
            i += 1
            continue

        # Ligne horizontale
        if _RE_SEPARATEUR.match(ligne):
            blocs.append(f'<hr id="L{num}">')
            i += 1
            continue

        # Tableau Markdown (ligne d'en-tête + ligne de séparation |---|)
        if "|" in ligne and i + 1 < total and _RE_SEP_TABLE.match(lignes[i + 1]):
            debut = num
            entetes = _decouper_cellules_table(ligne)
            i += 2
            lignes_corps: list[tuple[int, list[str]]] = []
            while i < total and "|" in lignes[i] and lignes[i].strip():
                lignes_corps.append((i + 1, _decouper_cellules_table(lignes[i])))
                i += 1
            th_html = "".join(f"<th>{formater_inline_markdown(c)}</th>" for c in entetes)
            tr_html: list[str] = []
            for num_row, cellules in lignes_corps:
                td_html = "".join(f"<td>{formater_inline_markdown(c)}</td>" for c in cellules)
                tr_html.append(f'<tr id="L{num_row}">{td_html}</tr>')
            blocs.append(
                f'<div class="table-wrap"><table id="L{debut}">'
                f"<thead><tr>{th_html}</tr></thead>"
                f"<tbody>{''.join(tr_html)}</tbody></table></div>"
            )
            continue

        # Citation (> ...)
        if depouille.startswith(">"):
            debut = num
            morceaux: list[str] = []
            while i < total and lignes[i].strip().startswith(">"):
                num_q = i + 1
                texte_q = lignes[i].strip().lstrip(">").strip()
                ancre = f'<span id="L{num_q}"></span>' if num_q != debut else ""
                morceaux.append(f"{ancre}{formater_inline_markdown(texte_q)}")
                i += 1
            blocs.append(f'<blockquote id="L{debut}"><p>{"<br>".join(morceaux)}</p></blockquote>')
            continue

        # Liste non ordonnée (- / *)
        if _RE_LISTE_PUCE.match(ligne):
            items: list[str] = []
            while i < total:
                m_item = _RE_LISTE_PUCE.match(lignes[i])
                if not m_item:
                    break
                items.append(f'<li id="L{i + 1}">{formater_inline_markdown(m_item.group(1))}</li>')
                i += 1
            blocs.append("<ul>\n" + "\n".join(items) + "\n</ul>")
            continue

        # Liste ordonnée (1. 2. ...)
        if _RE_LISTE_ORD.match(ligne):
            items_ord: list[str] = []
            while i < total:
                m_item = _RE_LISTE_ORD.match(lignes[i])
                if not m_item:
                    break
                items_ord.append(
                    f'<li id="L{i + 1}">{formater_inline_markdown(m_item.group(1))}</li>'
                )
                i += 1
            blocs.append("<ol>\n" + "\n".join(items_ord) + "\n</ol>")
            continue

        # Paragraphe standard (plusieurs lignes consécutives)
        debut = num
        morceaux_p: list[str] = []
        while i < total:
            cour = lignes[i]
            cour_strip = cour.strip()
            if (
                not cour_strip
                or cour_strip.startswith("```")
                or cour_strip.startswith(">")
                or _RE_TITRE.match(cour)
                or _RE_SEPARATEUR.match(cour)
                or _RE_LISTE_PUCE.match(cour)
                or _RE_LISTE_ORD.match(cour)
                or ("|" in cour and i + 1 < total and _RE_SEP_TABLE.match(lignes[i + 1]))
            ):
                break
            num_p = i + 1
            ancre_p = f'<span id="L{num_p}"></span>' if num_p != debut else ""
            morceaux_p.append(f"{ancre_p}{formater_inline_markdown(cour_strip)}")
            i += 1
        blocs.append(f'<p id="L{debut}">{" ".join(morceaux_p)}</p>')

    return "\n".join(blocs) if blocs else "<p></p>"


def rendre_page_source_markdown(nom_corpus: str, chemin_relatif: str, contenu: str) -> str:
    """Rend une page HTML lisible d'un fichier Markdown avec surlignage sur `#L<n>`."""
    titre_html = html.escape(f"{nom_corpus}/{chemin_relatif}", quote=True)
    corps_html = convertir_markdown_en_html(contenu)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{titre_html} - kiro-local-rag</title>\n"
        "<style>\n"
        ":root { color-scheme: light dark; }\n"
        "body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; "
        "line-height: 1.65; background: Canvas; color: CanvasText; }\n"
        "header { position: sticky; top: 0; z-index: 10; display: flex; "
        "justify-content: space-between; align-items: center; gap: 1rem; "
        "padding: 0.75rem 1.25rem; border-bottom: 1px solid rgba(128,128,128,0.28); "
        "background: Canvas; }\n"
        "header h1 { margin: 0; font-size: 0.95rem; font-weight: 600; word-break: break-all; }\n"
        "nav { display: flex; gap: 1rem; white-space: nowrap; }\n"
        "nav a { font-size: 0.85rem; color: LinkText; text-decoration: none; }\n"
        "nav a:hover { text-decoration: underline; }\n"
        "main { max-width: 820px; margin: 0 auto; padding: 1.5rem 1.25rem 3.5rem; }\n"
        "h1, h2, h3, h4, h5, h6 { margin: 1.6rem 0 0.6rem; line-height: 1.3; }\n"
        "main > h1:first-child { margin-top: 0; }\n"
        "h2 { padding-bottom: 0.25rem; border-bottom: 1px solid rgba(128,128,128,0.22); }\n"
        "p { margin: 0.75rem 0; }\n"
        "ul, ol { margin: 0.75rem 0; padding-left: 1.5rem; }\n"
        "li { margin: 0.3rem 0; }\n"
        "code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.88em; "
        "padding: 0.12rem 0.35rem; border-radius: 4px; background: rgba(128,128,128,0.16); }\n"
        "pre { margin: 1rem 0; padding: 0.9rem 1rem; overflow-x: auto; border-radius: 6px; "
        "background: rgba(128,128,128,0.12); border: 1px solid rgba(128,128,128,0.22); }\n"
        "pre code { padding: 0; background: transparent; font-size: 0.88rem; }\n"
        "blockquote { margin: 1rem 0; padding: 0.25rem 1rem; "
        "border-left: 3px solid rgba(128,128,128,0.45); opacity: 0.9; }\n"
        ".table-wrap { overflow-x: auto; margin: 1rem 0; }\n"
        "table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }\n"
        "th, td { padding: 0.5rem 0.75rem; text-align: left; "
        "border: 1px solid rgba(128,128,128,0.28); }\n"
        "th { background: rgba(128,128,128,0.12); }\n"
        "hr { border: 0; border-top: 1px solid rgba(128,128,128,0.28); margin: 1.5rem 0; }\n"
        "a { color: LinkText; }\n"
        "[id^='L'] { scroll-margin-top: 4.5rem; }\n"
        ":target { background: rgba(245, 158, 11, 0.26); border-radius: 4px; "
        "outline: 4px solid rgba(245, 158, 11, 0.26); }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<header><h1>{titre_html}</h1>"
        '<nav><a href="?vue=lignes">Vue lignes</a><a href="?brut=1">Texte brut</a></nav>'
        "</header>\n"
        f"<main>\n{corps_html}\n</main>\n"
        "</body>\n"
        "</html>\n"
    )


def rendre_page_source_lignes(
    nom_corpus: str,
    chemin_relatif: str,
    contenu: str,
    est_markdown: bool = False,
) -> str:
    """Rend une page HTML numérotée ligne par ligne avec surlignage sur `#L<n>`."""
    titre_html = html.escape(f"{nom_corpus}/{chemin_relatif}", quote=True)
    lignes = contenu.splitlines() or [""]
    rangees = [
        (
            f'<tr id="L{num}">'
            f'<td class="num"><a href="#L{num}">{num}</a></td>'
            f'<td class="code">{html.escape(texte, quote=False)}</td>'
            "</tr>"
        )
        for num, texte in enumerate(lignes, start=1)
    ]
    corps_table = "\n".join(rangees)
    lien_doc = '<a href="?vue=doc">Vue document</a>' if est_markdown else ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{titre_html} - kiro-local-rag</title>\n"
        "<style>\n"
        ":root { color-scheme: light dark; }\n"
        "body { margin: 0; font-family: system-ui, -apple-system, sans-serif; "
        "line-height: 1.5; background: Canvas; color: CanvasText; }\n"
        "header { position: sticky; top: 0; display: flex; justify-content: space-between; "
        "align-items: center; gap: 1rem; padding: 0.75rem 1.25rem; "
        "border-bottom: 1px solid rgba(128,128,128,0.28); background: Canvas; }\n"
        "header h1 { margin: 0; font-size: 0.95rem; font-weight: 600; word-break: break-all; }\n"
        "nav { display: flex; gap: 1rem; white-space: nowrap; }\n"
        "nav a { font-size: 0.85rem; color: LinkText; text-decoration: none; }\n"
        "nav a:hover { text-decoration: underline; }\n"
        "main { padding: 0.75rem 0 2rem; overflow-x: auto; }\n"
        "table { width: 100%; border-collapse: collapse; "
        "font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.9rem; }\n"
        "tr { scroll-margin-top: 4rem; }\n"
        "tr:target { background: rgba(245, 158, 11, 0.28); }\n"
        "td.num { width: 3.5rem; padding: 0.05rem 0.75rem; text-align: right; "
        "user-select: none; opacity: 0.6; vertical-align: top; }\n"
        "td.num a { color: inherit; text-decoration: none; }\n"
        "td.code { padding: 0.05rem 1rem 0.05rem 0.5rem; white-space: pre-wrap; "
        "word-break: break-word; }\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<header><h1>{titre_html}</h1>"
        f'<nav>{lien_doc}<a href="?brut=1">Texte brut</a></nav></header>\n'
        f"<main><table><tbody>\n{corps_table}\n</tbody></table></main>\n"
        "</body>\n"
        "</html>\n"
    )
