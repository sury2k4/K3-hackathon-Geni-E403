DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='scan_state' AND column_name='source_channel_id'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='scan_state' AND column_name='guild_id'
    ) THEN
        ALTER TABLE scan_state RENAME TO scan_state_legacy;
        CREATE TABLE scan_state (
            guild_id BIGINT NOT NULL,
            channel_id BIGINT NOT NULL,
            last_message_id BIGINT,
            scanned_at TIMESTAMPTZ,
            PRIMARY KEY(guild_id, channel_id)
        );
    END IF;
END $$;

ALTER TABLE information_items ADD COLUMN IF NOT EXISTS guild_id BIGINT;
ALTER TABLE deadlines ADD COLUMN IF NOT EXISTS guild_id BIGINT;

ALTER TABLE information_items
    DROP CONSTRAINT IF EXISTS information_items_source_message_id_item_type_key;
CREATE UNIQUE INDEX IF NOT EXISTS information_items_guild_source_type_unique
    ON information_items(guild_id, source_message_id, item_type);

ALTER TABLE deadlines
    DROP CONSTRAINT IF EXISTS deadlines_deadline_key_key;
CREATE UNIQUE INDEX IF NOT EXISTS deadlines_guild_key_unique
    ON deadlines(guild_id, deadline_key);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_name='user_preferences'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='user_preferences' AND column_name='guild_id'
    ) THEN
        ALTER TABLE user_preferences RENAME TO user_preferences_legacy;
        CREATE TABLE user_preferences (
            guild_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            item_type TEXT NOT NULL,
            muted BOOLEAN NOT NULL DEFAULT FALSE,
            PRIMARY KEY(guild_id, user_id, item_type)
        );
    END IF;
END $$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_name='reminders'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name='reminders' AND column_name='user_id'
    ) THEN
        ALTER TABLE reminders RENAME TO reminders_legacy;
        CREATE TABLE reminders (
            user_id BIGINT NOT NULL,
            deadline_id BIGINT NOT NULL REFERENCES deadlines(id) ON DELETE CASCADE,
            reminder_kind TEXT NOT NULL,
            sent_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY(user_id, deadline_id, reminder_kind)
        );
    END IF;
END $$;
