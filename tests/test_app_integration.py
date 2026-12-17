"""
Integration tests for ClipDenApp, SettingsDialog, ClipboardMonitor, and SQLite DatabaseService.
"""

import time
import tkinter as tk
from clipden.clipboard_monitor import ClipboardMonitor
from clipden.config import config
from clipden.database import DatabaseService
from clipden.ui.app import ClipDenApp
from clipden.ui.settings_dialog import SettingsDialog


def _pump_events(root: tk.Tk, iterations: int = 8, delay: float = 0.02) -> None:
    for _ in range(iterations):
        root.update()
        time.sleep(delay)


def test_app_startup_search_filter_and_shutdown(tmp_path):
    db_file = tmp_path / "app_test.db"
    db = DatabaseService(db_path=str(db_file))
    db.create_snippet(title="Manual Note", content="Alpha local snippet", source="manual")
    db.create_snippet(title="Clipboard Note", content="Beta copied text", source="clipboard")

    root = tk.Tk()
    root.withdraw()
    app = ClipDenApp(root, database=db)
    _pump_events(root)

    assert "Local SQLite" in app.conn_status_lbl.cget("text")
    assert len(app.tree.get_children()) == 2

    # Filter by source
    app.filter_var.set("Manual")
    app.refresh_snippets()
    _pump_events(root)
    assert len(app.tree.get_children()) == 1
    assert app.snippets[0]["source"] == "manual"

    # Search query
    app.filter_var.set("All")
    app.search_var.set("Beta")
    app.refresh_snippets()
    _pump_events(root)
    assert len(app.tree.get_children()) == 1
    assert app.snippets[0]["title"] == "Clipboard Note"

    # Graceful and idempotent shutdown
    app.on_closing()
    app.on_closing()
    assert app.monitor.is_worker_alive is False
    assert db._conn is None


def test_clipboard_monitor_persists_and_drains_on_stop(tmp_path):
    db_file = tmp_path / "monitor_test.db"
    db = DatabaseService(db_path=str(db_file))

    monitor = ClipboardMonitor()
    monitor.set_db_service(db)
    monitor.set_clipboard_reader(lambda: None)
    monitor.start()

    # Enqueue clipboard text and stop immediately to verify queue drain before DB close
    monitor._handle_new_clipboard_text("Persisted offline snippet")
    monitor.stop()
    monitor.stop()  # Repeated stop must be safe

    rows = db.get_snippets(source_filter="clipboard")
    assert len(rows) == 1
    assert rows[0]["content"] == "Persisted offline snippet"
    db.close()


def test_settings_dialog_updates_poll_interval(tmp_path, monkeypatch):
    db_file = tmp_path / "settings_test.db"
    db = DatabaseService(db_path=str(db_file))

    original_interval = config.poll_interval
    monkeypatch.setattr("clipden.ui.settings_dialog.messagebox.showinfo", lambda *args, **kwargs: None)

    root = tk.Tk()
    root.withdraw()
    app = ClipDenApp(root, database=db)
    _pump_events(root)

    try:
        updated_called = []
        dialog = SettingsDialog(
            parent=root,
            db_path=db.db_path,
            on_settings_updated=lambda: updated_called.append(True),
        )
        assert dialog.db_path_var.get() == str(db_file)
        dialog.poll_var.set("0.5")
        dialog._handle_save()

        assert config.poll_interval == 0.5
        assert updated_called == [True]
    finally:
        config.update_settings(poll_interval=original_interval)
        app.on_closing()
