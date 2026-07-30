CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE message_index
    ADD COLUMN IF NOT EXISTS search_tokens TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE message_index
    ADD COLUMN IF NOT EXISTS embedding VECTOR(1536);

CREATE INDEX IF NOT EXISTS message_index_search_tokens_idx
    ON message_index USING GIN(search_tokens);
CREATE INDEX IF NOT EXISTS message_index_embedding_hnsw_idx
    ON message_index USING HNSW(embedding vector_cosine_ops);
