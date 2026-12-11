-- Run once, before creating the JDBC sink connector.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
  chunk_id         text PRIMARY KEY,
  doc_id           text NOT NULL,
  ordinal          int  NOT NULL,
  text             text NOT NULL,
  token_count      int  NOT NULL,
  tokenizer        text NOT NULL,
  heading_path     text,
  source_authority text NOT NULL CHECK (source_authority IN ('platform', 'upstream')),
  product          text NOT NULL,
  version          text,
  url              text NOT NULL,
  license          text NOT NULL,
  model_version    text NOT NULL,
  content_hash     text NOT NULL,
  embedding_txt    text NOT NULL,
  embedding        vector(384)
    GENERATED ALWAYS AS (embedding_txt::vector(384)) STORED
);

CREATE INDEX IF NOT EXISTS chunks_platform_hnsw ON chunks
  USING hnsw (embedding vector_cosine_ops) WHERE source_authority = 'platform';
CREATE INDEX IF NOT EXISTS chunks_upstream_hnsw ON chunks
  USING hnsw (embedding vector_cosine_ops) WHERE source_authority = 'upstream';
-- used only by the runs without quota
CREATE INDEX IF NOT EXISTS chunks_all_hnsw ON chunks
  USING hnsw (embedding vector_cosine_ops);
