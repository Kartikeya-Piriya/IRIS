"""One SQLite file holds documents, the search index and finished files."""
from __future__ import annotations

import sqlite3
import threading
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
  document_id TEXT PRIMARY KEY, filename TEXT, kind TEXT, size_bytes INTEGER, pages INTEGER, chunks INTEGER,
  used_ocr INTEGER, search TEXT, created_at TEXT, path TEXT);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, document_id TEXT, page INTEGER, text TEXT, embedding BLOB);
CREATE INDEX IF NOT EXISTS chunks_document ON chunks(document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_words USING fts5(text);
CREATE TABLE IF NOT EXISTS files(
  file_id TEXT PRIMARY KEY, run_id TEXT, filename TEXT, kind TEXT, size_bytes INTEGER, verified INTEGER, path TEXT);
"""


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Store:
    def __init__(self, folder: Path):
        self.folder = folder
        self.uploads, self.outputs = folder / "uploads", folder / "outputs"
        for path in (self.uploads, self.outputs):
            path.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(folder / "iris.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def all(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args)]

    def one(self, sql: str, args=()) -> dict | None:
        rows = self.all(sql, args)
        return rows[0] if rows else None

    def run(self, *statements: tuple) -> None:
        """Run statements in one transaction: all of them happen, or none."""
        with self._lock, self._db:
            for sql, args in statements:
                self._db.execute(sql, args)

    def add_document(self, doc: dict, chunks: list[tuple]) -> None:
        """chunks: (page, text, embedding bytes or None)"""
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO documents VALUES(:document_id,:filename,:kind,:size_bytes,:pages,:chunks,:used_ocr,:search,:created_at,:path)",
                doc,
            )
            for page, text, embedding in chunks:
                row = self._db.execute(
                    "INSERT INTO chunks(document_id,page,text,embedding) VALUES(?,?,?,?)",
                    (doc["document_id"], page, text, embedding),
                )
                self._db.execute("INSERT INTO chunk_words(rowid,text) VALUES(?,?)", (row.lastrowid, text))
