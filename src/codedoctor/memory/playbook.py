from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class FixPattern:
    error_signature: str
    root_cause: str
    explanation: str
    unified_diff: str


class FixPlaybook(Protocol):
    def retrieve(self, traceback_text: str, k: int = 3) -> list[FixPattern]: ...
    def record(self, pattern: FixPattern) -> None: ...


def normalize_traceback(traceback_text: str) -> str:
    """Strip volatile line numbers/paths so similar errors match reliably."""
    lines = [
        line.strip()
        for line in traceback_text.splitlines()
        if any(tok in line for tok in ("Error", "Exception", "AssertionError", "FAILED", "E "))
    ]
    cleaned = " ".join(lines[-4:]) if lines else traceback_text[-300:]
    # Remove hex addresses, line numbers, and punctuation for clean FTS5 queries
    cleaned = re.sub(r"0x[0-9a-fA-F]+", "", cleaned)
    cleaned = re.sub(r"[^a-zA-Z0-9_ ]+", " ", cleaned)
    return " ".join(cleaned.split())[:240]


class SQLiteFixPlaybook:
    """Zero-dependency, local verified-fix memory backed by SQLite FTS5."""

    def __init__(self, db_path: str | Path = ".codedoctor_playbook.db") -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS fix_patterns USING fts5(
                    error_signature,
                    root_cause,
                    explanation,
                    unified_diff
                )
                """
            )

    def retrieve(self, traceback_text: str, k: int = 3) -> list[FixPattern]:
        tokens = normalize_traceback(traceback_text).split()[:12]
        if not tokens:
            return []
        # Match any key error terms using OR so partial stack traces still hit
        fts_query = " OR ".join(f'"{tok}"' for tok in tokens if len(tok) > 2)
        if not fts_query:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT error_signature, root_cause, explanation, unified_diff
                FROM fix_patterns
                WHERE fix_patterns MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (fts_query, k),
            ).fetchall()

        return [FixPattern(*row) for row in rows]

    def record(self, pattern: FixPattern) -> None:
        sig = normalize_traceback(pattern.error_signature)
        if not sig:
            return
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM fix_patterns WHERE error_signature = ? LIMIT 1",
                (sig,),
            ).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO fix_patterns (error_signature, root_cause, explanation, unified_diff)
                    VALUES (?, ?, ?, ?)
                    """,
                    (sig, pattern.root_cause, pattern.explanation, pattern.unified_diff[:2000]),
                )
