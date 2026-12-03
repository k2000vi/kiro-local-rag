"""Découpage structuré de documents Markdown, texte brut et PDF."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kiro_local_rag.extracteurs import DocumentExtrait, PageDocument

MOTIF_TITRE_MD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
MOTIF_OUVERTURE_CODE = re.compile(r"^\s*(`{3,}|~{3,})")


@dataclass(frozen=True)
class ExtraitDocument:
    """Un morceau (chunk) prêt à être vectorisé et stocké dans PostgreSQL."""

    ordre: int
    contenu: str
    titre_section: str
    chemin_titres: list[str]
    ligne_debut: int | None = None
    page: int | None = None


def _valider_parametres_decoupage(taille_cible: int, chevauchement: int) -> None:
    """Valide les bornes des paramètres de découpage."""
    if taille_cible < 100:
        raise ValueError("`taille_cible` doit être au moins égal à 100 caractères.")
    if chevauchement < 0 or chevauchement >= taille_cible:
        raise ValueError("`chevauchement` doit être compris entre 0 et `taille_cible - 1`.")


def _est_fermeture_code(ligne: str, marqueur: str, longueur: int) -> bool:
    """Vérifie une clôture CommonMark (même caractère répété >= longueur, rien d'autre)."""
    epuree = ligne.strip()
    return len(epuree) >= longueur and set(epuree) == {marqueur}


def _suivre_bloc_code(
    ligne: str,
    dans_code: bool,
    marqueur: str,
    longueur: int,
) -> tuple[bool, str, int, str]:
    """Met à jour l'état de bloc de code CommonMark et retourne l'action observée."""
    if not dans_code:
        correspondance = MOTIF_OUVERTURE_CODE.match(ligne)
        if correspondance:
            sequence = correspondance.group(1)
            return True, sequence[0], len(sequence), "ouverture"
        return False, "", 0, "aucune"

    if _est_fermeture_code(ligne, marqueur, longueur):
        return False, "", 0, "fermeture"
    return True, marqueur, longueur, "aucune"


def extraire_titre_markdown(texte: str, nom_repli: str) -> str:
    """Extrait le premier titre H1 hors bloc de code, sinon renvoie `nom_repli`."""
    dans_code = False
    marqueur = ""
    longueur = 0
    for ligne in texte.splitlines():
        dans_code, marqueur, longueur, action = _suivre_bloc_code(
            ligne, dans_code, marqueur, longueur
        )
        if action != "aucune" or dans_code:
            continue
        correspondance_titre = MOTIF_TITRE_MD.match(ligne)
        if correspondance_titre and len(correspondance_titre.group(1)) == 1:
            return correspondance_titre.group(2).strip()
    return nom_repli


def _decouper_en_blocs_logiques(corps: str) -> list[str]:
    """Découpe un texte en paragraphes tout en gardant les blocs de code intacts."""
    blocs: list[str] = []
    tampon: list[str] = []
    dans_code = False
    marqueur = ""
    longueur = 0

    for ligne in corps.splitlines():
        dans_code, marqueur, longueur, action = _suivre_bloc_code(
            ligne, dans_code, marqueur, longueur
        )
        if action == "ouverture":
            if tampon and any(x.strip() for x in tampon):
                blocs.append("\n".join(tampon).strip())
                tampon = []
            tampon.append(ligne)
            continue
        if action == "fermeture":
            tampon.append(ligne)
            blocs.append("\n".join(tampon).strip())
            tampon = []
            continue

        if dans_code:
            tampon.append(ligne)
        elif not ligne.strip():
            if tampon and any(x.strip() for x in tampon):
                blocs.append("\n".join(tampon).strip())
                tampon = []
        else:
            tampon.append(ligne)

    if tampon and any(x.strip() for x in tampon):
        blocs.append("\n".join(tampon).strip())

    return blocs


def _extraire_reprise_propre(texte: str, chevauchement: int) -> str:
    """Extrait la queue d'un texte sans couper au milieu d'un mot."""
    if chevauchement <= 0 or len(texte) <= chevauchement:
        return ""
    extrait = texte[-chevauchement:]
    if texte[-chevauchement - 1].isspace():
        return extrait.lstrip()
    for idx, ch in enumerate(extrait):
        if ch.isspace():
            return extrait[idx:].lstrip()
    return ""


def _decouper_texte_long(texte: str, taille_cible: int, chevauchement: int) -> list[str]:
    """Découpe un bloc unique trop volumineux en tranches propres avec chevauchement."""
    if len(texte) <= taille_cible:
        return [texte]

    morceaux: list[str] = []
    pas = max(taille_cible - chevauchement, 1)
    debut = 0
    longueur = len(texte)

    while debut < longueur:
        fin = min(debut + taille_cible, longueur)
        if fin < longueur:
            coupure = texte.rfind("\n", debut + pas // 2, fin)
            if coupure == -1:
                coupure = texte.rfind(" ", debut + pas // 2, fin)
            if coupure > debut:
                fin = coupure
        tranche = texte[debut:fin].strip()
        if tranche:
            morceaux.append(tranche)
        if fin >= longueur:
            break
        prochain_debut = max(fin - chevauchement, debut + 1)
        if prochain_debut > 0 and not texte[prochain_debut - 1].isspace():
            espace = texte.find(" ", prochain_debut, fin)
            if espace != -1 and espace + 1 < fin:
                prochain_debut = espace + 1
        debut = prochain_debut

    return morceaux


def _assembler_blocs(blocs: list[str], budget_corps: int, chevauchement: int) -> list[str]:
    """Regroupe des paragraphes jusqu'à `budget_corps` avec recouvrement propre."""
    morceaux: list[str] = []
    courant = ""

    for bloc in blocs:
        if len(bloc) > budget_corps:
            if courant:
                morceaux.append(courant)
                courant = ""
            morceaux.extend(_decouper_texte_long(bloc, budget_corps, chevauchement))
            continue

        candidat = f"{courant}\n\n{bloc}" if courant else bloc
        if len(candidat) <= budget_corps:
            courant = candidat
        else:
            morceaux.append(courant)
            reprise = _extraire_reprise_propre(courant, chevauchement)
            if reprise and len(reprise) + len(bloc) + 2 <= budget_corps:
                courant = f"{reprise}\n\n{bloc}"
            else:
                courant = bloc

    if courant:
        morceaux.append(courant)
    return morceaux


def decouper_markdown(
    texte: str,
    taille_cible: int = 1500,
    chevauchement: int = 200,
    titre_document: str = "",
) -> list[ExtraitDocument]:
    """Découpe un document Markdown en extraits hiérarchiques par titres et paragraphes."""
    _valider_parametres_decoupage(taille_cible, chevauchement)

    sections: list[tuple[list[str], int, list[str]]] = []
    pile_titres: list[tuple[int, str]] = []
    lignes_courantes: list[str] = []
    ligne_debut_section = 1
    dans_code = False
    marqueur = ""
    longueur = 0

    def fermer_section() -> None:
        if any(ligne.strip() for ligne in lignes_courantes):
            chemin = [t for _, t in pile_titres]
            sections.append((chemin, ligne_debut_section, list(lignes_courantes)))

    for numero_ligne, ligne in enumerate(texte.splitlines(), start=1):
        dans_code, marqueur, longueur, action = _suivre_bloc_code(
            ligne, dans_code, marqueur, longueur
        )
        if action != "aucune" or dans_code:
            lignes_courantes.append(ligne)
            continue

        correspondance_titre = MOTIF_TITRE_MD.match(ligne)
        if correspondance_titre:
            fermer_section()
            niveau = len(correspondance_titre.group(1))
            intitule = correspondance_titre.group(2).strip()
            while pile_titres and pile_titres[-1][0] >= niveau:
                pile_titres.pop()
            pile_titres.append((niveau, intitule))
            lignes_courantes = []
            ligne_debut_section = numero_ligne
            continue

        lignes_courantes.append(ligne)

    fermer_section()

    extraits: list[ExtraitDocument] = []
    ordre = 0

    for chemin, ligne_debut, lignes in sections:
        corps = "\n".join(lignes).strip()
        if not corps:
            continue

        chemin_effectif = chemin if chemin else ([titre_document] if titre_document else [])
        titre_section = chemin_effectif[-1] if chemin_effectif else "Introduction"
        entete = f"[Section : {' > '.join(chemin_effectif)}]\n" if chemin_effectif else ""
        budget_corps = max(taille_cible - len(entete), 120)

        blocs = _decouper_en_blocs_logiques(corps)
        for morceau in _assembler_blocs(blocs, budget_corps, chevauchement):
            ordre += 1
            extraits.append(
                ExtraitDocument(
                    ordre=ordre,
                    contenu=f"{entete}{morceau}".strip(),
                    titre_section=titre_section,
                    chemin_titres=chemin_effectif,
                    ligne_debut=ligne_debut,
                )
            )

    return extraits


def decouper_texte_brut(
    texte: str,
    taille_cible: int = 1500,
    chevauchement: int = 200,
    titre_document: str = "",
) -> list[ExtraitDocument]:
    """Découpe un fichier texte brut (`.txt`) en extraits cohérents par paragraphes."""
    _valider_parametres_decoupage(taille_cible, chevauchement)

    corps = texte.strip()
    if not corps:
        return []

    chemin_effectif = [titre_document] if titre_document else []
    titre_section = titre_document or "Document"
    entete = f"[Section : {titre_section}]\n" if titre_document else ""
    budget_corps = max(taille_cible - len(entete), 120)

    blocs = _decouper_en_blocs_logiques(corps)
    extraits: list[ExtraitDocument] = []
    for ordre, morceau in enumerate(_assembler_blocs(blocs, budget_corps, chevauchement), start=1):
        extraits.append(
            ExtraitDocument(
                ordre=ordre,
                contenu=f"{entete}{morceau}".strip(),
                titre_section=titre_section,
                chemin_titres=chemin_effectif,
                ligne_debut=1,
            )
        )
    return extraits


def decouper_pages_pdf(
    pages: list[PageDocument],
    taille_cible: int = 1500,
    chevauchement: int = 200,
    titre_document: str = "",
) -> list[ExtraitDocument]:
    """Découpe les pages extraites d'un PDF en conservant le numéro de page exact."""
    _valider_parametres_decoupage(taille_cible, chevauchement)

    extraits: list[ExtraitDocument] = []
    ordre = 0

    for page in pages:
        corps = page.texte.strip()
        if not corps:
            continue

        titre_page = f"Page {page.numero_page}"
        chemin = [titre_document, titre_page] if titre_document else [titre_page]
        entete = f"[Section : {' > '.join(chemin)}]\n"
        budget_corps = max(taille_cible - len(entete), 120)

        blocs = _decouper_en_blocs_logiques(corps)
        for morceau in _assembler_blocs(blocs, budget_corps, chevauchement):
            ordre += 1
            extraits.append(
                ExtraitDocument(
                    ordre=ordre,
                    contenu=f"{entete}{morceau}".strip(),
                    titre_section=titre_page,
                    chemin_titres=chemin,
                    page=page.numero_page,
                )
            )

    return extraits


def decouper_document(
    document: DocumentExtrait,
    taille_cible: int = 1500,
    chevauchement: int = 200,
) -> list[ExtraitDocument]:
    """Découpe un `DocumentExtrait` selon son type (`markdown`, `txt` ou `pdf`)."""
    if document.type_source == "markdown":
        return decouper_markdown(
            document.texte_brut,
            taille_cible=taille_cible,
            chevauchement=chevauchement,
            titre_document=document.titre,
        )
    if document.type_source == "txt":
        return decouper_texte_brut(
            document.texte_brut,
            taille_cible=taille_cible,
            chevauchement=chevauchement,
            titre_document=document.titre,
        )
    if document.type_source == "pdf":
        return decouper_pages_pdf(
            document.pages,
            taille_cible=taille_cible,
            chevauchement=chevauchement,
            titre_document=document.titre,
        )
    raise ValueError(f"Type de source inconnu : '{document.type_source}'.")
