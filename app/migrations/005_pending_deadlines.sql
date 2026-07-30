CREATE TABLE IF NOT EXISTS pending_deadlines (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    deadline_key TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'other',
    title TEXT NOT NULL,
    due_at TIMESTAMPTZ,
    source_url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    confidence TEXT NOT NULL DEFAULT 'low',
    verified_source_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(guild_id, deadline_key)
);
CREATE INDEX IF NOT EXISTS pending_deadlines_lookup_idx
    ON pending_deadlines(guild_id, status, updated_at DESC);
