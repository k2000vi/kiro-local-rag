# Organiser ses notes et ses corpus documentaires

La qualité des réponses d'un système RAG local dépend autant de la structure des documents sources que du modèle de langage choisi.

## Découper ses dossiers par thématique

Il est recommandé de créer un sous-dossier par domaine clair dans `donnees/`, avec des noms simples en minuscules sans accents ni espaces (par exemple `donnees/notes_equipe/`, `donnees/procedures_internes/` ou `donnees/veille_tech/`).

Cette séparation offre deux avantages concrets :

- des recherches plus précises lorsque vous sélectionnez `rag:procedures_internes` dans Kiro ;
- la possibilité de croiser plusieurs bases à la demande via `rag:tous`.

## Bonnes pratiques pour les fichiers Markdown

Le découpeur Markdown respecte la hiérarchie des titres de niveau `#` à `######` et préserve intégralement les blocs de code délimités par trois accents graves.

Pour obtenir des citations claires :

- donnez un titre `#` explicite au début de chaque fichier ;
- utilisez des sous-titres `##` et `###` descriptifs (par exemple `## Procédure de sauvegarde` plutôt que `## Divers`) ;
- privilégiez des paragraphes courts et autonomes plutôt qu'un unique bloc de texte de plusieurs pages.

## Points d'attention pour les fichiers PDF et texte brut

- Les fichiers `.pdf` sont extraits page par page afin d'indiquer le numéro de page exact dans les sources citées (`manuel.pdf (p. 4)`).
- Les PDF issus d'un scan image sans reconnaissance optique de caractères (OCR) ne contiennent pas de texte extractible : ils sont signalés et ignorés sans bloquer le reste de l'indexation.
- Les PDF protégés par mot de passe ne peuvent pas être lus et remontent une erreur explicite dans le rapport d'indexation.
- Les fichiers `.txt` sont découpés par paragraphes et utilisent leur première ligne courte comme titre de document.
