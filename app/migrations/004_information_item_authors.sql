ALTER TABLE information_items
    ADD COLUMN IF NOT EXISTS author_id BIGINT;
ALTER TABLE information_items
    ADD COLUMN IF NOT EXISTS author_name TEXT;

CREATE INDEX IF NOT EXISTS information_items_recent_idx
    ON information_items(guild_id, created_at DESC);
