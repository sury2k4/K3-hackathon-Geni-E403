from pathlib import Path

import psycopg
from psycopg.rows import dict_row


class Database:
    def __init__(self, database_url: str):
        self.connection = psycopg.connect(database_url, row_factory=dict_row)

    def migrate(self) -> None:
        migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
        with self.connection.transaction():
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
            )
            applied = {
                row["version"]
                for row in self.connection.execute(
                    "SELECT version FROM schema_migrations"
                ).fetchall()
            }
            for migration in sorted(migrations_dir.glob("*.sql")):
                if migration.name in applied:
                    continue
                self.connection.execute(migration.read_text(encoding="utf-8"))
                self.connection.execute(
                    "INSERT INTO schema_migrations(version) VALUES (%s)",
                    (migration.name,),
                )
