-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- HNSW index for fast cosine similarity search over BAAI/bge-m3 (1024-d) embeddings
CREATE INDEX IF NOT EXISTS legal_statute_embedding_hnsw_idx
ON "LegalStatuteChunk"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- Stored generated tsvector column for Romanian full-text search (hybrid RRF retrieval)
ALTER TABLE "LegalStatuteChunk"
ADD COLUMN IF NOT EXISTS search_vector tsvector
GENERATED ALWAYS AS (
  to_tsvector('romanian', coalesce("statuteTitle", '') || ' ' || coalesce("articleNumber", '') || ' ' || coalesce("content", ''))
) STORED;

-- GIN index on full-text search vector
CREATE INDEX IF NOT EXISTS legal_statute_fts_idx
ON "LegalStatuteChunk" USING GIN (search_vector);
