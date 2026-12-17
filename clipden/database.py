"""
Database service wrapping local SQLite operations for ClipDen.
Provides thread-safe CRUD operations and search for clipboard snippets.
"""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
import uuid

from clipden.config import config
from clipden.utils import validate_snippet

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


class DatabaseService:
    def __init__(self, db_path: Optional[str] = None):
        self._db_path = db_path or config.db_path
        self._lock = threading.Lock()
        self._conn: Optional[sqlite3.Connection] = None
        self._init_db()

    @property
    def db_path(self) -> str:
        return self._db_path

    def _init_db(self) -> None:
        """Initialize SQLite connection and ensure schema exists."""
        if not self._db_path:
            return

        try:
            if self._db_path != ":memory:":
                Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)

            conn = sqlite3.connect(self._db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            if self._db_path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.executescript(_SCHEMA_SQL)
            conn.commit()
            self._conn = conn
        except Exception as e:
            print(f"[DatabaseService] Init SQLite failed: {e}")
            self._conn = None

    def reload_db_path(self, db_path: str) -> Tuple[bool, str]:
        """Switch to a new SQLite database path and test connectivity."""
        clean_path = db_path.strip()
        if not clean_path:
            return False, "Database path cannot be empty."

        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
            self._db_path = clean_path
            self._init_db()

        return self.test_connection()

    def test_connection(self) -> Tuple[bool, str]:
        """Test database connection by querying the snippets table."""
        with self._lock:
            if not self._conn:
                return False, "SQLite database is not initialized."

            try:
                self._conn.execute("SELECT id FROM snippets LIMIT 1").fetchone()
                return True, f"Connected to local SQLite database ({self._db_path})."
            except Exception as e:
                return False, f"Database error: {e}"

    def create_snippet(self, title: str, content: str, source: str = "manual") -> Dict[str, Any]:
        """
        Create a new snippet in SQLite.
        Validates title and content before insertion.
        Source must be 'manual' or 'clipboard'.
        """
        is_valid, err_msg = validate_snippet(title, content)
        if not is_valid:
            raise ValueError(err_msg)

        if source not in ("manual", "clipboard"):
            source = "manual"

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
        clauses: List[str] = []
        params: List[Any] = []

        if source_filter and source_filter in ("manual", "clipboard"):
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
                return []
            try:
                rows = self._conn.execute(sql, params).fetchall()
                return [dict(row) for row in rows]
            except Exception as e:
                print(f"[DatabaseService] get_snippets error: {e}")
                raise

    def update_snippet(self, snippet_id: str, title: str, content: str) -> Dict[str, Any]:
        """
        Update an existing snippet's title and content.
        Sets updated_at timestamp to now.
        """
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

