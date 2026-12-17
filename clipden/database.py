"""
Database service wrapping local SQLite operations for ClipDen.
Provides thread-safe CRUD operations and search for clipboard snippets.
"""

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
import uuid

from clipden.config import config
from clipden.utils import validate_snippet

_VALID_SOURCES = ("manual", "clipboard")
_MAX_QUERY_LIMIT = 10000

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS snippets (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'clipboard')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snippets_created_at ON snippets(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_snippets_source ON snippets(source);
"""


def _escape_like(term: str) -> str:
    """Escape SQLite LIKE wildcard characters."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_memory_db(db_path: str) -> bool:
    """Return True when db_path refers to an in-memory SQLite database."""
    return db_path == ":memory:" or db_path.startswith("file::memory:")


def _restrict_permissions(path: Path, mode: int) -> None:
    """Apply restrictive POSIX permissions where supported by the platform."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


class DatabaseService:
    def __init__(self, db_path: Optional[str] = None):
        raw_path = config.db_path if db_path is None else db_path
        clean_path = raw_path.strip()
        if not clean_path:
            raise ValueError("SQLite database path cannot be empty.")

        self._db_path = clean_path
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = self._create_connection(self._db_path)

    @property
    def db_path(self) -> str:
        with self._lock:
            return self._db_path

    def _create_connection(self, db_path: str) -> sqlite3.Connection:
        """Open a SQLite connection, apply restrictive permissions, and ensure schema exists."""
        is_memory = _is_memory_db(db_path)
        db_file = Path(db_path)

        if not is_memory:
            db_dir = db_file.parent
            db_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            _restrict_permissions(db_dir, 0o700)

        conn = sqlite3.connect(db_path, check_same_thread=False)
        try:
            conn.row_factory = sqlite3.Row
            if not is_memory:
                conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.executescript(_SCHEMA_SQL)
            conn.commit()
            if not is_memory and db_file.exists():
                _restrict_permissions(db_file, 0o600)
            return conn
        except Exception:
            conn.close()
            raise

    def reload_db_path(self, db_path: str) -> Tuple[bool, str]:
        """Switch to a new SQLite database path, keeping the current connection on failure."""
        clean_path = (db_path or "").strip()
        if not clean_path:
            return False, "Database path cannot be empty."

        try:
            new_conn = self._create_connection(clean_path)
            new_conn.execute("SELECT id FROM snippets LIMIT 1").fetchone()
        except Exception as e:
            return False, f"Database error: {type(e).__name__}: {e}"

        with self._lock:
            old_conn = self._conn
            self._conn = new_conn
            self._db_path = clean_path

        if old_conn is not None:
            try:
                old_conn.close()
            except Exception:
                pass

        return True, f"Connected to local SQLite database ({clean_path})."

    def test_connection(self) -> Tuple[bool, str]:
        """Test database connection by querying the snippets table."""
        with self._lock:
            if not self._conn:
                return False, "SQLite database is not initialized."

            try:
                self._conn.execute("SELECT id FROM snippets LIMIT 1").fetchone()
                return True, f"Connected to local SQLite database ({self._db_path})."
            except Exception as e:
                return False, f"Database error: {type(e).__name__}: {e}"

    def create_snippet(self, title: str, content: str, source: str = "manual") -> Dict[str, Any]:
        """
        Create a new snippet in SQLite.
        Validates title, content, and source before insertion.
        Source must be 'manual' or 'clipboard'.
        """
        is_valid, err_msg = validate_snippet(title, content)
        if not is_valid:
            raise ValueError(err_msg)

        if source not in _VALID_SOURCES:
            raise ValueError("Source must be 'manual' or 'clipboard'.")

        snippet_id = str(uuid.uuid4())
        clean_title = title.strip()
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._lock:
            if not self._conn:
                raise ConnectionError("SQLite database is not initialized.")

            self._conn.execute(
                """
                INSERT INTO snippets (id, title, content, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (snippet_id, clean_title, content, source, now_iso, now_iso),
            )
            self._conn.commit()

        return {
            "id": snippet_id,
            "title": clean_title,
            "content": content,
            "source": source,
            "created_at": now_iso,
            "updated_at": now_iso,
        }

    def get_snippets(
        self,
        search_query: Optional[str] = None,
        source_filter: Optional[str] = None,
        limit: int = 150,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve snippets ordered by newest first.
        Supports search across title and content, and filtering by source.
        """
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > _MAX_QUERY_LIMIT:
            raise ValueError(f"limit must be an integer between 1 and {_MAX_QUERY_LIMIT}.")

        if source_filter is not None and source_filter not in _VALID_SOURCES:
            raise ValueError("source_filter must be 'manual', 'clipboard', or None.")

        clauses: List[str] = []
        params: List[Any] = []

        if source_filter is not None:
            clauses.append("source = ?")
            params.append(source_filter)

        if search_query and search_query.strip():
            escaped = _escape_like(search_query.strip())
            pattern = f"%{escaped}%"
            clauses.append("(title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')")
            params.extend([pattern, pattern])

        sql = "SELECT id, title, content, source, created_at, updated_at FROM snippets"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            if not self._conn:
                raise ConnectionError("SQLite database is not initialized.")
            try:
                rows = self._conn.execute(sql, params).fetchall()
                return [dict(row) for row in rows]
            except Exception as e:
                print(f"[DatabaseService] get_snippets error: {type(e).__name__}")
                raise

    def update_snippet(self, snippet_id: str, title: str, content: str) -> Dict[str, Any]:
        """
        Update an existing snippet's title and content.
        Sets updated_at timestamp to now.
        """
        if not isinstance(snippet_id, str) or not snippet_id.strip():
            raise ValueError("Snippet ID cannot be empty.")

        is_valid, err_msg = validate_snippet(title, content)
        if not is_valid:
            raise ValueError(err_msg)

        clean_title = title.strip()
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._lock:
            if not self._conn:
                raise ConnectionError("SQLite database is not initialized.")

            cursor = self._conn.execute(
                """
                UPDATE snippets
                SET title = ?, content = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_title, content, now_iso, snippet_id),
            )
            self._conn.commit()
            if cursor.rowcount == 0:
                raise RuntimeError(f"Snippet with ID {snippet_id} not found or update failed.")

            row = self._conn.execute(
                "SELECT id, title, content, source, created_at, updated_at FROM snippets WHERE id = ?",
                (snippet_id,),
            ).fetchone()
            return dict(row)

    def delete_snippet(self, snippet_id: str) -> bool:
        """Delete a snippet by ID."""
        if not isinstance(snippet_id, str) or not snippet_id.strip():
            raise ValueError("Snippet ID cannot be empty.")

        with self._lock:
            if not self._conn:
                raise ConnectionError("SQLite database is not initialized.")

            cursor = self._conn.execute("DELETE FROM snippets WHERE id = ?", (snippet_id,))
            self._conn.commit()
            return cursor.rowcount > 0

    def close(self) -> None:
        """Close the SQLite database connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


# Global database service instance
db_service = DatabaseService()

