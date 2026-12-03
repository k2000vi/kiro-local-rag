/*
  Schéma RAG autonome pour PostgreSQL 16 + pgvector (kiro-local-rag).
  - Multi-corpus via rag.corpus (par exemple exemple_demarrage, notes_projet).
  - Documents dédupliqués par (id_corpus, source) avec empreinte SHA-256.
  - Extraits vectorisés avec BGE-M3 (vector(1024)) et index plein texte français sans accents.
  - Recherche sémantique pure et recherche hybride RRF (vecteur + plein texte).
*/

BEGIN;

-- 1. Extensions requises
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- 2. Schéma dédié
CREATE SCHEMA IF NOT EXISTS rag;

COMMENT ON SCHEMA rag IS
  'Schéma RAG local : corpus, documents, extraits BGE-M3 et recherche hybride RRF.';

-- 3. Fonction IMMUTABLE pour la colonne générée tsvector (corrige unaccent STABLE)
CREATE OR REPLACE FUNCTION rag.normaliser_texte_fr(p_texte text)
RETURNS tsvector
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
AS $$
  SELECT to_tsvector(
    'pg_catalog.french',
    public.unaccent('public.unaccent', coalesce(p_texte, ''))
  );
$$;

COMMENT ON FUNCTION rag.normaliser_texte_fr(text) IS
  'Convertit un texte français en tsvector sans accents (IMMUTABLE pour colonne STORED).';

-- 4. Tables principales

CREATE TABLE IF NOT EXISTS rag.corpus (
  id_corpus      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  nom            text NOT NULL UNIQUE,
  description    text,
  tags           text[] NOT NULL DEFAULT '{}',
  cree_le        timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE rag.corpus IS
  'Liste des corpus documentaires (par exemple exemple_demarrage, notes_projet).';

CREATE TABLE IF NOT EXISTS rag.documents (
  id_document     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  id_corpus       uuid NOT NULL REFERENCES rag.corpus(id_corpus) ON DELETE CASCADE,

  source          text NOT NULL,
  type_source     text NOT NULL DEFAULT 'markdown',
  titre           text,
  langue          text NOT NULL DEFAULT 'fr',

  hash_contenu    text NOT NULL,
  version_source  text,
  metadonnees     jsonb NOT NULL DEFAULT '{}'::jsonb,

  cree_le         timestamptz NOT NULL DEFAULT now(),
  maj_le          timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT uq_documents_corpus_source UNIQUE (id_corpus, source)
);

COMMENT ON TABLE rag.documents IS
  'Documents indexés (markdown, texte brut ou PDF), dédupliqués par corpus et chemin relatif.';

CREATE INDEX IF NOT EXISTS idx_documents_id_corpus ON rag.documents (id_corpus);
CREATE INDEX IF NOT EXISTS idx_documents_hash ON rag.documents (hash_contenu);

CREATE OR REPLACE FUNCTION rag._maj_horodatage_maj_le()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.maj_le := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_documents_maj_le ON rag.documents;
CREATE TRIGGER trg_documents_maj_le
BEFORE UPDATE ON rag.documents
FOR EACH ROW
EXECUTE FUNCTION rag._maj_horodatage_maj_le();

CREATE TABLE IF NOT EXISTS rag.extraits_bge_m3 (
  id_extrait      bigserial PRIMARY KEY,
  id_document     uuid NOT NULL REFERENCES rag.documents(id_document) ON DELETE CASCADE,
  id_corpus       uuid NOT NULL REFERENCES rag.corpus(id_corpus) ON DELETE CASCADE,

  ordre           integer NOT NULL DEFAULT 0,
  contenu         text NOT NULL,

  contenu_tsv     tsvector GENERATED ALWAYS AS (
    rag.normaliser_texte_fr(contenu)
  ) STORED,

  embedding       vector(1024) NOT NULL,

  metadonnees     jsonb NOT NULL DEFAULT '{}'::jsonb,
  cree_le         timestamptz NOT NULL DEFAULT now(),

  CONSTRAINT uq_extraits_bge_m3_doc_ordre UNIQUE (id_document, ordre)
);

COMMENT ON TABLE rag.extraits_bge_m3 IS
  'Extraits (chunks) vectorisés avec BGE-M3 (vector(1024)) et indexés en plein texte français.';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE c.conname = 'uq_extraits_bge_m3_doc_ordre'
      AND n.nspname = 'rag'
      AND t.relname = 'extraits_bge_m3'
  ) THEN
    ALTER TABLE rag.extraits_bge_m3
      ADD CONSTRAINT uq_extraits_bge_m3_doc_ordre UNIQUE (id_document, ordre);
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_extraits_bge_m3_id_corpus
  ON rag.extraits_bge_m3 (id_corpus);

CREATE INDEX IF NOT EXISTS idx_extraits_bge_m3_id_document
  ON rag.extraits_bge_m3 (id_document);

CREATE INDEX IF NOT EXISTS gin_extraits_bge_m3_tsv
  ON rag.extraits_bge_m3 USING gin (contenu_tsv);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relname = 'hnsw_extraits_bge_m3_embedding'
      AND n.nspname = 'rag'
  ) THEN
    EXECUTE $q$
      CREATE INDEX hnsw_extraits_bge_m3_embedding
      ON rag.extraits_bge_m3
      USING hnsw (embedding vector_cosine_ops)
      WITH (m = 16, ef_construction = 200)
    $q$;
  END IF;
END $$;

-- 5. Fonctions de recherche

CREATE OR REPLACE FUNCTION rag.recherche_semantique_bge_m3(
  p_id_corpus uuid,
  p_embedding_requete vector(1024),
  p_k integer DEFAULT 10
)
RETURNS TABLE (
  id_extrait    bigint,
  id_document   uuid,
  nom_corpus    text,
  source        text,
  type_source   text,
  titre         text,
  ordre         integer,
  similarite    double precision,
  contenu       text,
  metadonnees   jsonb
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    e.id_extrait,
    e.id_document,
    c.nom AS nom_corpus,
    d.source,
    d.type_source,
    d.titre,
    e.ordre,
    (1.0 - (e.embedding <=> p_embedding_requete))::double precision AS similarite,
    e.contenu,
    e.metadonnees
  FROM rag.extraits_bge_m3 e
  JOIN rag.documents d ON d.id_document = e.id_document
  JOIN rag.corpus c ON c.id_corpus = e.id_corpus
  WHERE e.id_corpus = p_id_corpus
  ORDER BY e.embedding <=> p_embedding_requete
  LIMIT GREATEST(p_k, 1);
$$;

COMMENT ON FUNCTION rag.recherche_semantique_bge_m3(uuid, vector, integer) IS
  'Recherche top-k vectorielle (similarité cosinus) dans un corpus BGE-M3.';

-- Recherche hybride RRF (vecteur BGE-M3 + plein texte français).
-- Si p_id_corpus IS NULL, la recherche porte sur tous les corpus.
CREATE OR REPLACE FUNCTION rag.recherche_hybride_bge_m3(
  p_id_corpus uuid,
  p_requete_texte text,
  p_embedding_requete vector(1024),
  p_k integer DEFAULT 10,
  p_rrf_k integer DEFAULT 60,
  p_poids_vec double precision DEFAULT 0.65,
  p_poids_fts double precision DEFAULT 0.35
)
RETURNS TABLE (
  id_extrait      bigint,
  id_document     uuid,
  nom_corpus      text,
  source          text,
  type_source     text,
  titre           text,
  ordre           integer,
  similarite_vec  double precision,
  score_fts       double precision,
  score_rrf       double precision,
  contenu         text,
  metadonnees     jsonb
)
LANGUAGE plpgsql
STABLE
AS $$
BEGIN
  IF p_id_corpus IS NULL THEN
    RETURN QUERY
    WITH requete_brute AS (
      SELECT plainto_tsquery(
        'pg_catalog.french',
        public.unaccent('public.unaccent', coalesce(p_requete_texte, ''))
      ) AS q_and
    ),
    requete_fts AS (
      SELECT
        CASE
          WHEN numnode(q_and) > 0
            THEN replace(q_and::text, ' & ', ' | ')::tsquery
          ELSE NULL::tsquery
        END AS q
      FROM requete_brute
    ),
    candidats_vec AS (
      SELECT
        e.id_extrait,
        row_number() OVER (ORDER BY e.embedding <=> p_embedding_requete) AS rang_vec
      FROM rag.extraits_bge_m3 e
      ORDER BY e.embedding <=> p_embedding_requete
      LIMIT GREATEST(p_k * 3, 20)
    ),
    candidats_fts AS (
      SELECT
        e.id_extrait,
        ts_rank(e.contenu_tsv, r.q, 1)::double precision AS score_fts,
        row_number() OVER (ORDER BY ts_rank(e.contenu_tsv, r.q, 1) DESC) AS rang_fts
      FROM rag.extraits_bge_m3 e
      CROSS JOIN requete_fts r
      WHERE r.q IS NOT NULL
        AND e.contenu_tsv @@ r.q
      ORDER BY score_fts DESC
      LIMIT GREATEST(p_k * 3, 20)
    ),
    fusion AS (
      SELECT
        coalesce(v.id_extrait, f.id_extrait) AS id_extrait,
        coalesce(f.score_fts, 0.0) AS score_fts,
        (
          coalesce(p_poids_vec / (GREATEST(p_rrf_k, 1) + v.rang_vec), 0.0) +
          coalesce(p_poids_fts / (GREATEST(p_rrf_k, 1) + f.rang_fts), 0.0)
        )::double precision AS score_rrf
      FROM candidats_vec v
      FULL OUTER JOIN candidats_fts f ON f.id_extrait = v.id_extrait
    )
    SELECT
      e.id_extrait,
      e.id_document,
      c.nom AS nom_corpus,
      d.source,
      d.type_source,
      d.titre,
      e.ordre,
      (1.0 - (e.embedding <=> p_embedding_requete))::double precision AS similarite_vec,
      fu.score_fts,
      fu.score_rrf,
      e.contenu,
      e.metadonnees
    FROM fusion fu
    JOIN rag.extraits_bge_m3 e ON e.id_extrait = fu.id_extrait
    JOIN rag.documents d ON d.id_document = e.id_document
    JOIN rag.corpus c ON c.id_corpus = e.id_corpus
    ORDER BY fu.score_rrf DESC, (1.0 - (e.embedding <=> p_embedding_requete)) DESC
    LIMIT GREATEST(p_k, 1);
  ELSE
    RETURN QUERY
    WITH requete_brute AS (
      SELECT plainto_tsquery(
        'pg_catalog.french',
        public.unaccent('public.unaccent', coalesce(p_requete_texte, ''))
      ) AS q_and
    ),
    requete_fts AS (
      SELECT
        CASE
          WHEN numnode(q_and) > 0
            THEN replace(q_and::text, ' & ', ' | ')::tsquery
          ELSE NULL::tsquery
        END AS q
      FROM requete_brute
    ),
    candidats_vec AS (
      SELECT
        e.id_extrait,
        row_number() OVER (ORDER BY e.embedding <=> p_embedding_requete) AS rang_vec
      FROM rag.extraits_bge_m3 e
      WHERE e.id_corpus = p_id_corpus
      ORDER BY e.embedding <=> p_embedding_requete
      LIMIT GREATEST(p_k * 3, 20)
    ),
    candidats_fts AS (
      SELECT
        e.id_extrait,
        ts_rank(e.contenu_tsv, r.q, 1)::double precision AS score_fts,
        row_number() OVER (ORDER BY ts_rank(e.contenu_tsv, r.q, 1) DESC) AS rang_fts
      FROM rag.extraits_bge_m3 e
      CROSS JOIN requete_fts r
      WHERE e.id_corpus = p_id_corpus
        AND r.q IS NOT NULL
        AND e.contenu_tsv @@ r.q
      ORDER BY score_fts DESC
      LIMIT GREATEST(p_k * 3, 20)
    ),
    fusion AS (
      SELECT
        coalesce(v.id_extrait, f.id_extrait) AS id_extrait,
        coalesce(f.score_fts, 0.0) AS score_fts,
        (
          coalesce(p_poids_vec / (GREATEST(p_rrf_k, 1) + v.rang_vec), 0.0) +
          coalesce(p_poids_fts / (GREATEST(p_rrf_k, 1) + f.rang_fts), 0.0)
        )::double precision AS score_rrf
      FROM candidats_vec v
      FULL OUTER JOIN candidats_fts f ON f.id_extrait = v.id_extrait
    )
    SELECT
      e.id_extrait,
      e.id_document,
      c.nom AS nom_corpus,
      d.source,
      d.type_source,
      d.titre,
      e.ordre,
      (1.0 - (e.embedding <=> p_embedding_requete))::double precision AS similarite_vec,
      fu.score_fts,
      fu.score_rrf,
      e.contenu,
      e.metadonnees
    FROM fusion fu
    JOIN rag.extraits_bge_m3 e ON e.id_extrait = fu.id_extrait
    JOIN rag.documents d ON d.id_document = e.id_document
    JOIN rag.corpus c ON c.id_corpus = e.id_corpus
    ORDER BY fu.score_rrf DESC, (1.0 - (e.embedding <=> p_embedding_requete)) DESC
    LIMIT GREATEST(p_k, 1);
  END IF;
END;
$$;

COMMENT ON FUNCTION rag.recherche_hybride_bge_m3(uuid, text, vector, integer, integer, double precision, double precision) IS
  'Recherche hybride RRF combinant similarité cosinus BGE-M3 et recherche plein texte français.';

-- 6. Vue d'inventaire (sans produit cartésien)
CREATE OR REPLACE VIEW rag.v_stats_corpus AS
SELECT
  c.id_corpus,
  c.nom,
  coalesce(doc.nb_documents, 0) AS nb_documents,
  coalesce(ext.nb_extraits_bge_m3, 0) AS nb_extraits_bge_m3,
  doc.derniere_maj
FROM rag.corpus c
LEFT JOIN (
  SELECT
    id_corpus,
    count(*) AS nb_documents,
    max(maj_le) AS derniere_maj
  FROM rag.documents
  GROUP BY id_corpus
) doc ON doc.id_corpus = c.id_corpus
LEFT JOIN (
  SELECT
    id_corpus,
    count(*) AS nb_extraits_bge_m3
  FROM rag.extraits_bge_m3
  GROUP BY id_corpus
) ext ON ext.id_corpus = c.id_corpus;

COMMIT;
