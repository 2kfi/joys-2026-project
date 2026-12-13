from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import uuid
from typing import Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def split_text(text: str, size: int = 1400, overlap: int = 180) -> list[str]:
    if size < 100 or overlap < 0 or overlap >= size:
        raise ValueError("invalid chunk size or overlap")
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + size, len(cleaned))
        if end < len(cleaned):
            boundary = cleaned.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(cleaned[start:end].strip())
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return [chunk for chunk in chunks if chunk]


class Database:
    """Small SQLite repository; each operation owns and closes its connection."""

    def __init__(self, path: str):
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self.path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL DEFAULT 'local',
                    device_id TEXT NOT NULL DEFAULT 'local',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks USING fts5(
                    document_id UNINDEXED, title, source, content, tokenize='unicode61'
                );
                CREATE TABLE IF NOT EXISTS devices (
                    owner_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    capabilities TEXT NOT NULL DEFAULT '[]',
                    last_seen TEXT NOT NULL,
                    PRIMARY KEY(owner_id, device_id)
                );
                CREATE TABLE IF NOT EXISTS device_tools (
                    owner_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    input_schema TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(owner_id, device_id, name),
                    FOREIGN KEY(owner_id, device_id) REFERENCES devices(owner_id, device_id)
                        ON DELETE CASCADE
                );
                """
            )
            # Preserve databases created by the first minimal-chat prototype.
            session_columns = {row["name"] for row in db.execute("PRAGMA table_info(sessions)")}
            if "owner_id" not in session_columns:
                db.execute("ALTER TABLE sessions ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'local'")
            if "device_id" not in session_columns:
                db.execute("ALTER TABLE sessions ADD COLUMN device_id TEXT NOT NULL DEFAULT 'local'")

    def create_session(
        self, session_id: str | None = None, owner_id: str = "local", device_id: str = "local"
    ) -> str:
        session_id = session_id or str(uuid.uuid4())
        with self.connect() as db:
            row = db.execute("SELECT owner_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row and row["owner_id"] != owner_id:
                raise PermissionError("Session does not belong to this account")
            db.execute(
                """
                INSERT OR IGNORE INTO sessions(id, owner_id, device_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, owner_id, device_id, utc_now()),
            )
        return session_id

    def session_exists(self, session_id: str, owner_id: str) -> bool:
        with self.connect() as db:
            return db.execute(
                "SELECT 1 FROM sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            ).fetchone() is not None

    def list_sessions(self, owner_id: str, limit: int = 50) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT s.id, s.device_id, s.created_at,
                       COUNT(m.id) AS message_count,
                       MAX(m.created_at) AS last_message_at
                FROM sessions s LEFT JOIN messages m ON m.session_id = s.id
                WHERE s.owner_id = ?
                GROUP BY s.id
                ORDER BY COALESCE(MAX(m.created_at), s.created_at) DESC
                LIMIT ?
                """,
                (owner_id, max(1, min(limit, 100))),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_session(self, session_id: str, owner_id: str) -> bool:
        with self.connect() as db:
            # Explicitly remove history as well so pre-migration databases without
            # the original foreign-key cascade are cleaned up correctly.
            db.execute(
                """
                DELETE FROM messages
                WHERE session_id = ?
                  AND EXISTS (SELECT 1 FROM sessions WHERE id = ? AND owner_id = ?)
                """,
                (session_id, session_id, owner_id),
            )
            result = db.execute(
                "DELETE FROM sessions WHERE id = ? AND owner_id = ?",
                (session_id, owner_id),
            )
            return result.rowcount > 0

    def add_message(self, session_id: str, role: str, content: str) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError("role must be user or assistant")
        with self.connect() as db:
            db.execute(
                "INSERT INTO messages(session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, content, utc_now()),
            )

    def get_messages(self, session_id: str, limit: int = 20) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT role, content, created_at
                FROM (
                    SELECT id, role, content, created_at
                    FROM messages WHERE session_id = ?
                    ORDER BY id DESC LIMIT ?
                )
                ORDER BY id ASC
                """,
                (session_id, max(1, min(limit, 100))),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_document(self, title: str, source: str, content: str) -> str:
        document_id = str(uuid.uuid4())
        chunks = split_text(content)
        if not chunks:
            raise ValueError("document content is empty")
        with self.connect() as db:
            db.execute(
                "INSERT INTO documents(id, title, source, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (document_id, title, source, content, utc_now()),
            )
            db.executemany(
                "INSERT INTO document_chunks(document_id, title, source, content) VALUES (?, ?, ?, ?)",
                [(document_id, title, source, chunk) for chunk in chunks],
            )
        return document_id

    def list_documents(self, limit: int = 100) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT id, title, source, created_at FROM documents ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def search_documents(self, query: str, limit: int = 5) -> list[dict]:
        terms = re.findall(r"[A-Za-z0-9_]+|[\u0600-\u06FF]+", query)
        if not terms:
            return []
        expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms[:24])
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT document_id, title, source, content, bm25(document_chunks) AS score
                FROM document_chunks
                WHERE document_chunks MATCH ?
                ORDER BY score LIMIT ?
                """,
                (expression, max(1, min(limit, 20))),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, document_id: str) -> bool:
        with self.connect() as db:
            db.execute("DELETE FROM document_chunks WHERE document_id = ?", (document_id,))
            cursor = db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            return cursor.rowcount > 0

    def register_device(self, owner_id: str, device_id: str, capabilities: list[str]) -> None:
        with self.connect() as db:
            db.execute(
                """
                INSERT INTO devices(owner_id, device_id, capabilities, last_seen)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(owner_id, device_id) DO UPDATE SET
                    capabilities = excluded.capabilities, last_seen = excluded.last_seen
                """,
                (owner_id, device_id, json.dumps(capabilities[:64]), utc_now()),
            )

    def list_devices(self, owner_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT device_id, capabilities, last_seen FROM devices WHERE owner_id = ? ORDER BY device_id",
                (owner_id,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["capabilities"] = json.loads(item["capabilities"])
            result.append(item)
        return result

    def replace_device_tools(self, owner_id: str, device_id: str, tools: list[dict]) -> None:
        names = []
        with self.connect() as db:
            for item in tools[:32]:
                name = item["name"]
                names.append(name)
                db.execute(
                    """
                    INSERT INTO device_tools(owner_id, device_id, name, description, input_schema, enabled, updated_at)
                    VALUES (?, ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(owner_id, device_id, name) DO UPDATE SET
                        enabled = CASE
                            WHEN device_tools.description != excluded.description
                              OR device_tools.input_schema != excluded.input_schema
                            THEN 0 ELSE device_tools.enabled END,
                        description = excluded.description,
                        input_schema = excluded.input_schema,
                        updated_at = excluded.updated_at
                    """,
                    (
                        owner_id, device_id, name, item["description"],
                        json.dumps(item["input_schema"]), utc_now(),
                    ),
                )
            if names:
                marks = ",".join("?" for _ in names)
                db.execute(
                    f"DELETE FROM device_tools WHERE owner_id = ? AND device_id = ? AND name NOT IN ({marks})",
                    (owner_id, device_id, *names),
                )
            else:
                db.execute(
                    "DELETE FROM device_tools WHERE owner_id = ? AND device_id = ?",
                    (owner_id, device_id),
                )

    def get_device_tools(self, owner_id: str, device_id: str, enabled_only: bool = True) -> list[dict]:
        query = """
            SELECT name, description, input_schema, enabled
            FROM device_tools WHERE owner_id = ? AND device_id = ?
        """
        if enabled_only:
            query += " AND enabled = 1"
        query += " ORDER BY name"
        with self.connect() as db:
            rows = db.execute(query, (owner_id, device_id)).fetchall()
        return [
            {
                "name": row["name"],
                "description": row["description"],
                "input_schema": json.loads(row["input_schema"]),
                "enabled": bool(row["enabled"]),
            }
            for row in rows
        ]

    def set_device_tool_permission(
        self, owner_id: str, device_id: str, name: str, enabled: bool
    ) -> bool:
        with self.connect() as db:
            result = db.execute(
                """
                UPDATE device_tools SET enabled = ?, updated_at = ?
                WHERE owner_id = ? AND device_id = ? AND name = ?
                """,
                (int(enabled), utc_now(), owner_id, device_id, name),
            )
            return result.rowcount > 0
