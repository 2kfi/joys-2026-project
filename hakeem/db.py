from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import os
import re
import sqlite3
import uuid
from typing import Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def split_text(text: str, size: int = 1400, overlap: int = 180) -> list[str]:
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
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session
                    ON messages(session_id, id);

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks USING fts5(
                    document_id UNINDEXED,
                    title,
                    source,
                    content,
                    tokenize='unicode61'
                );
                """
            )

    def create_session(self, session_id: str | None = None) -> str:
        session_id = session_id or str(uuid.uuid4())
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO sessions(id, created_at) VALUES (?, ?)",
                (session_id, utc_now()),
            )
        return session_id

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
                    FROM messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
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

    def search_documents(self, query: str, limit: int = 5) -> list[dict]:
        terms = re.findall(r"[A-Za-z0-9_]+|[\u0600-\u06FF]+", query)
        if not terms:
            return []
        expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms[:24])
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT document_id, title, source, content,
                       bm25(document_chunks) AS score
                FROM document_chunks
                WHERE document_chunks MATCH ?
                ORDER BY score
                LIMIT ?
                """,
                (expression, max(1, min(limit, 20))),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, document_id: str) -> bool:
        with self.connect() as db:
            db.execute("DELETE FROM document_chunks WHERE document_id = ?", (document_id,))
            cursor = db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            return cursor.rowcount > 0
