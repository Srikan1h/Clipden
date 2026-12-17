"""
Unit and integration tests for local SQLite database operations in ClipDen.
"""

import os
import stat
import threading
import pytest
from clipden.database import DatabaseService


@pytest.fixture
def temp_db(tmp_path):
    db_file = tmp_path / "clipden_data" / "test_clipden.db"
    service = DatabaseService(db_path=str(db_file))
    yield service
    service.close()


def test_database_initialization_and_permissions(tmp_path):
    db_dir = tmp_path / "secure_dir"
    db_file = db_dir / "clipden.db"
    service = DatabaseService(db_path=str(db_file))
    try:
        connected, msg = service.test_connection()
        assert connected is True, f"Database connection failed: {msg}"
        assert "SQLite" in msg

        if os.name == "posix":
            dir_mode = stat.S_IMODE(db_dir.stat().st_mode)
            file_mode = stat.S_IMODE(db_file.stat().st_mode)
            assert dir_mode == 0o700
            assert file_mode == 0o600
    finally:
        service.close()


def test_in_memory_database_initialization():
    service = DatabaseService(db_path=":memory:")
    try:
        connected, _ = service.test_connection()
        assert connected is True
        created = service.create_snippet(title="Mem", content="In-memory snippet", source="manual")
        assert len(service.get_snippets()) == 1
        assert service.delete_snippet(created["id"]) is True
    finally:
        service.close()


def test_empty_path_rejected():
    with pytest.raises(ValueError):
        DatabaseService(db_path="   ")


def test_database_crud_lifecycle(temp_db):
    # 1. Create
    snippet = temp_db.create_snippet(
        title="Integration Test Snippet",
        content="Testing CRUD operations against local SQLite",
        source="manual",
    )
    assert snippet is not None
    snippet_id = snippet["id"]
    assert snippet["title"] == "Integration Test Snippet"
    assert snippet["source"] == "manual"

    # 2. Read / Search
    results = temp_db.get_snippets(search_query="Integration Test Snippet")
    assert any(s["id"] == snippet_id for s in results)

    # 3. Update
    updated = temp_db.update_snippet(
        snippet_id=snippet_id,
        title="Updated Title",
        content="Updated Content",
    )
    assert updated["title"] == "Updated Title"
    assert updated["content"] == "Updated Content"
    assert updated["updated_at"] >= snippet["created_at"]

    # 4. Delete
    deleted = temp_db.delete_snippet(snippet_id)
    assert deleted is True

    # Verify deletion
    verify = temp_db.get_snippets(search_query="Updated Title")
    assert not any(s["id"] == snippet_id for s in verify)


def test_source_filter_and_like_escaping(temp_db):
    temp_db.create_snippet(title="Manual Note", content="100% local_storage", source="manual")
    temp_db.create_snippet(title="Copied Text", content="plain text", source="clipboard")

    manual_only = temp_db.get_snippets(source_filter="manual")
    assert len(manual_only) == 1
    assert manual_only[0]["source"] == "manual"

    clipboard_only = temp_db.get_snippets(source_filter="clipboard")
    assert len(clipboard_only) == 1
    assert clipboard_only[0]["source"] == "clipboard"

    # Wildcard characters % and _ should match literally
    pct_results = temp_db.get_snippets(search_query="100%")
    assert len(pct_results) == 1
    assert pct_results[0]["title"] == "Manual Note"


def test_validation_errors(temp_db):
    with pytest.raises(ValueError):
        temp_db.create_snippet(title="", content="some content")

    with pytest.raises(ValueError):
        temp_db.create_snippet(title="Valid title", content="   ")

    with pytest.raises(ValueError):
        temp_db.create_snippet(title="Valid", content="Body", source="invalid")

    with pytest.raises(ValueError):
        temp_db.get_snippets(limit=0)

    with pytest.raises(ValueError):
        temp_db.get_snippets(limit=True)

    with pytest.raises(ValueError):
        temp_db.get_snippets(source_filter="unknown")

    with pytest.raises(ValueError):
        temp_db.update_snippet(snippet_id="", title="Title", content="Body")

    with pytest.raises(ValueError):
        temp_db.delete_snippet(snippet_id="   ")


def test_reload_db_path_preserves_existing_connection_on_failure(temp_db, tmp_path):
    original = temp_db.create_snippet(title="Keep Me", content="Still here", source="manual")

    # Point to a path whose parent is an existing regular file so mkdir/connect fails
    blocking_file = tmp_path / "not_a_dir"
    blocking_file.write_text("blocker")
    bad_path = str(blocking_file / "clipden.db")

    ok, msg = temp_db.reload_db_path(bad_path)
    assert ok is False
    assert "Database error" in msg

    # Existing connection and data must remain intact
    rows = temp_db.get_snippets()
    assert len(rows) == 1
    assert rows[0]["id"] == original["id"]


def test_thread_safe_operations(temp_db):
    errors = []

    def worker(idx: int):
        try:
            temp_db.create_snippet(
                title=f"Thread {idx}",
                content=f"Content from worker {idx}",
                source="clipboard",
            )
            temp_db.get_snippets(search_query="worker")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    all_snippets = temp_db.get_snippets()
    assert len(all_snippets) == 10

