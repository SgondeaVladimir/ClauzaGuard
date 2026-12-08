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

-- === ADDITIVE BUSINESS MODE VECTOR & FULL-TEXT INDEXES ===

-- HNSW cosine index for PolicyStatement BAAI/bge-m3 embeddings
CREATE INDEX IF NOT EXISTS policy_statement_embedding_hnsw_idx
ON "PolicyStatement"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- HNSW cosine index for ComplianceControl BAAI/bge-m3 embeddings
CREATE INDEX IF NOT EXISTS compliance_control_embedding_hnsw_idx
ON "ComplianceControl"
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- Stored generated tsvector column for Romanian full-text search on PolicyStatement
ALTER TABLE "PolicyStatement"
ADD COLUMN IF NOT EXISTS search_vector tsvector
GENERATED ALWAYS AS (
  to_tsvector('romanian', coalesce("sectionHeading", '') || ' ' || coalesce("text", ''))
) STORED;

-- GIN index on PolicyStatement full-text search vector
CREATE INDEX IF NOT EXISTS policy_statement_fts_idx
ON "PolicyStatement" USING GIN (search_vector);
