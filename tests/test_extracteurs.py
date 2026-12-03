"""Tests unitaires des extracteurs Markdown, texte brut et PDF."""

from __future__ import annotations

from pathlib import Path

import pytest

from kiro_local_rag.extracteurs import (
    ErreurExtraction,
    calculer_sha256_octets,
    extraire_document,
)


def _construire_pdf_minimal(lignes_par_page: list[str]) -> bytes:
    """Construit un PDF minimal valide lisible par pypdf sans dépendance externe."""
    objets: list[bytes] = []

    nb_pages = len(lignes_par_page)
    ids_pages = [3 + 2 * i for i in range(nb_pages)]
    kids = " ".join(f"{pid} 0 R" for pid in ids_pages)

    objets.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objets.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {nb_pages} >>\nendobj\n".encode("ascii")
    )

    id_police = 3 + 2 * nb_pages
    for i, texte in enumerate(lignes_par_page):
        id_page = 3 + 2 * i
        id_contenu = id_page + 1
        echappe = texte.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        flux = f"BT /F1 12 Tf 72 720 Td ({echappe}) Tj ET".encode("latin-1")
        objets.append(
            (
                f"{id_page} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {id_police} 0 R >> >> "
                f"/Contents {id_contenu} 0 R >>\nendobj\n"
            ).encode("ascii")
        )
        objets.append(
            f"{id_contenu} 0 obj\n<< /Length {len(flux)} >>\nstream\n".encode("ascii")
            + flux
            + b"\nendstream\nendobj\n"
        )

    obj_police = (
        f"{id_police} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    objets.append(obj_police.encode("ascii"))

    entete = b"%PDF-1.4\n"
    offsets: list[int] = [0]
    corps = bytearray(entete)
    for obj in objets:
        offsets.append(len(corps))
        corps.extend(obj)

    pos_xref = len(corps)
    corps.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    corps.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        corps.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    fin = f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{pos_xref}\n%%EOF\n"
    corps.extend(fin.encode("ascii"))
    return bytes(corps)


def test_extraire_markdown(tmp_path: Path) -> None:
    fichier = tmp_path / "guide.md"
    contenu = "# Titre principal\n\nParagraphe de test.\n"
    fichier.write_text(contenu, encoding="utf-8", newline="\n")

    doc = extraire_document(fichier)
    assert doc.type_source == "markdown"
    assert doc.titre == "Titre principal"
    assert doc.hash_contenu == calculer_sha256_octets(contenu.encode("utf-8"))


def test_extraire_texte_brut(tmp_path: Path) -> None:
    fichier = tmp_path / "notes.txt"
    fichier.write_text("Notes rapides\n\nContenu détaillé du fichier texte.\n", encoding="utf-8")

    doc = extraire_document(fichier)
    assert doc.type_source == "txt"
    assert doc.titre == "Notes rapides"
    assert "Contenu détaillé" in doc.texte_brut


def test_extraire_pdf_multi_pages(tmp_path: Path) -> None:
    fichier = tmp_path / "manuel.pdf"
    fichier.write_bytes(_construire_pdf_minimal(["Bonjour Kiro page 1", "Suite page 2"]))

    doc = extraire_document(fichier)
    assert doc.type_source == "pdf"
    assert doc.nb_pages == 2
    assert len(doc.pages) == 2
    assert doc.pages[0].numero_page == 1
    assert "Bonjour Kiro page 1" in doc.pages[0].texte
    assert doc.pages[1].numero_page == 2
    assert "Suite page 2" in doc.pages[1].texte


def test_extraire_pdf_corrompu_leve_erreur(tmp_path: Path) -> None:
    fichier = tmp_path / "casse.pdf"
    fichier.write_bytes(b"pas un vrai pdf")

    with pytest.raises(ErreurExtraction, match="Impossible de lire le PDF"):
        extraire_document(fichier)


def test_extension_non_supportee_rejetee(tmp_path: Path) -> None:
    fichier = tmp_path / "archive.zip"
    fichier.write_bytes(b"PK")

    with pytest.raises(ErreurExtraction, match="Format non pris en charge"):
        extraire_document(fichier)


def test_extraire_markdown_bom_utf8_et_nul(tmp_path: Path) -> None:
    fichier = tmp_path / "windows_bom.md"
    octets = b"\xef\xbb\xbf# Titre avec BOM\r\n\r\nTexte avec\x00nul.\r\n"
    fichier.write_bytes(octets)

    doc = extraire_document(fichier)
    assert doc.titre == "Titre avec BOM"
    assert "\ufeff" not in doc.texte_brut
    assert "\x00" not in doc.texte_brut
    assert doc.hash_contenu == calculer_sha256_octets(octets)
