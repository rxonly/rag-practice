CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    doc_id      text PRIMARY KEY,
    title       text NOT NULL,
    version     int  NOT NULL DEFAULT 1,
    sha256      text NOT NULL,
    department  text,
    acl         text[] NOT NULL DEFAULT '{all}',
    updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE chunks (
    chunk_id   bigserial PRIMARY KEY,
    doc_id     text NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    chunk_no   int  NOT NULL,
    content    text NOT NULL,
    embedding  vector(768) NOT NULL,
    tsv        tsvector GENERATED ALWAYS AS (to_tsvector('russian', content)) STORED
);

CREATE INDEX chunks_hnsw ON chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);
CREATE INDEX chunks_fts ON chunks USING gin (tsv);
