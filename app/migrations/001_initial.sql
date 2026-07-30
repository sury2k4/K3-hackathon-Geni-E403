CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id BIGINT PRIMARY KEY,
    source_channel_id BIGINT NOT NULL,
    destination_channel_id BIGINT NOT NULL,
    qa_channel_id BIGINT,
    timezone TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    configured_by BIGINT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS scan_state (
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    last_message_id BIGINT,
    scanned_at TIMESTAMPTZ,
    PRIMARY KEY(guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS briefing_cache (
    batch_key TEXT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    response_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS information_items (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    source_message_id BIGINT NOT NULL,
    item_type TEXT NOT NULL,
    priority TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    source_url TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    UNIQUE(guild_id, source_message_id, item_type)
);

CREATE TABLE IF NOT EXISTS message_index (
    message_id BIGINT PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    channel_id BIGINT NOT NULL,
    author_id BIGINT NOT NULL,
    author_name TEXT NOT NULL,
    content TEXT NOT NULL,
    normalized_content TEXT NOT NULL,
    jump_url TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    is_question BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS message_index_guild_channel_idx
    ON message_index(guild_id, channel_id, created_at DESC);
CREATE INDEX IF NOT EXISTS message_index_trgm_idx
    ON message_index USING GIN(normalized_content gin_trgm_ops);

CREATE TABLE IF NOT EXISTS deadlines (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    deadline_key TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    due_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    source_url TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(guild_id, deadline_key)
);

CREATE TABLE IF NOT EXISTS deadline_versions (
    id BIGSERIAL PRIMARY KEY,
    deadline_id BIGINT NOT NULL REFERENCES deadlines(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    action TEXT NOT NULL,
    due_at TIMESTAMPTZ,
    source_url TEXT NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS user_deadlines (
    user_id BIGINT NOT NULL,
    deadline_id BIGINT NOT NULL REFERENCES deadlines(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'confirmed',
    confirmed_at TIMESTAMPTZ NOT NULL,
    snoozed_until TIMESTAMPTZ,
    PRIMARY KEY(user_id, deadline_id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id BIGSERIAL PRIMARY KEY,
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    deadline_id BIGINT REFERENCES deadlines(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'todo',
    estimated_minutes INTEGER NOT NULL DEFAULT 60,
    due_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS tasks_user_due_idx
    ON tasks(user_id, status, due_at);

CREATE TABLE IF NOT EXISTS reminders (
    user_id BIGINT NOT NULL,
    deadline_id BIGINT NOT NULL REFERENCES deadlines(id) ON DELETE CASCADE,
    reminder_kind TEXT NOT NULL,
    sent_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY(user_id, deadline_id, reminder_kind)
);

CREATE TABLE IF NOT EXISTS user_preferences (
    guild_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    item_type TEXT NOT NULL,
    muted BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY(guild_id, user_id, item_type)
);
