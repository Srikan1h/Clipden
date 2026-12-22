"""
Integration tests for ClipDenApp, SettingsDialog, ClipboardMonitor, and SQLite DatabaseService.
"""

import time
import tkinter as tk
from types import SimpleNamespace
from clipden.clipboard_monitor import ClipboardMonitor
from clipden.config import config
from clipden.database import DatabaseService
from clipden.ui.app import ClipDenApp
from clipden.ui.settings_dialog import SettingsDialog


def _pump_events(root: tk.Tk, iterations: int = 8, delay: float = 0.02) -> None:
    for _ in range(iterations):
        root.update()
        time.sleep(delay)


def _pump_until(root: tk.Tk, predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return True
        time.sleep(0.02)
    root.update()
    return predicate()


def test_sidebar_canvas_rows_bootstrap_and_survive_refresh(tmp_path, monkeypatch):
    from clipden.ui import app as app_module

    db = DatabaseService(db_path=str(tmp_path / "sidebar-render.db"))
    for index in range(8):
        content = "Short content" if index % 2 else "Long content line.\n" * 8
        db.create_snippet(
            title=f"Fixture {index}",
            content=content,
            source="manual" if index % 2 else "clipboard",
        )

    root = tk.Tk()
    root.clipboard_get = lambda: ""
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    root.deiconify()
    try:
        assert _pump_until(root, lambda: len(app._row_widgets) == 8)

        def assert_rows_are_mapped():
            root.update_idletasks()
            assert len(app._row_widgets) == min(app._render_next_index, len(app.snippets))
            for row in app._row_widgets.values():
                assert app.list_canvas.type(row["card"]) == "polygon"
                bounds = app.list_canvas.bbox(row["card"])
                assert bounds is not None
                assert bounds[3] - bounds[1] >= row["assigned_height"] - 2
            bounds = app.list_canvas.bbox("all")
            assert bounds is not None
            assert bounds[3] > 0

        assert_rows_are_mapped()
        assert app.list_canvas.bbox("all")[3] > app.list_canvas.winfo_height()
        first_bounds = app._row_widgets[app.snippets[0]["id"]]["bounds"]
        app._on_list_canvas_click(SimpleNamespace(
            x=(first_bounds[0] + first_bounds[2]) // 2,
            y=(first_bounds[1] + first_bounds[3]) // 2,
        ))
        assert app.detail_title.cget("text") == app.snippets[0]["title"]

        app.refresh_snippets()
        assert _pump_until(root, lambda: len(app._row_widgets) == 8)
        assert_rows_are_mapped()

        # Exercise the real manual-save callback path without opening a dialog.
        class FakeSnippetDialog:
            def __init__(self, parent, title_text, on_save, **_kwargs):
                on_save("Manual created", "Created through the manual callback")

        monkeypatch.setattr(app_module, "SnippetDialog", FakeSnippetDialog)
        app.open_new_snippet_dialog()
        assert _pump_until(root, lambda: any(
            snippet["title"] == "Manual created" for snippet in app.snippets
        ))
        assert_rows_are_mapped()
        app._scroll_snippet_list("moveto", 1.0)
        assert len(app._row_widgets) == 9
        assert_rows_are_mapped()

        # Exercise clipboard queue -> SQLite -> UI callback -> refresh.
        app.monitor._handle_new_clipboard_text("Captured through clipboard pipeline")
        assert _pump_until(
            root,
            lambda: any(
                snippet["content"] == "Captured through clipboard pipeline"
                for snippet in app.snippets
            ),
        )
        assert_rows_are_mapped()
        app._scroll_snippet_list("moveto", 1.0)
        current_last = app.snippets[app._render_next_index - 1]["id"]
        app._focus_adjacent_snippet(current_last, 1)
        assert len(app._row_widgets) == 10

        app.filter_var.set("Manual")
        app.refresh_snippets()
        assert _pump_until(root, lambda: app.snippets and all(
            item["source"] == "manual" for item in app.snippets
        ))
        assert_rows_are_mapped()
        app.filter_var.set("Clipboard")
        app.refresh_snippets()
        assert _pump_until(root, lambda: app.snippets and all(
            item["source"] == "clipboard" for item in app.snippets
        ))
        assert_rows_are_mapped()

        app.filter_var.set("All")
        app.search_var.set("Captured through clipboard")
        app.refresh_snippets()
        assert _pump_until(root, lambda: len(app._row_widgets) == 1)
        assert app.snippets[0]["content"] == "Captured through clipboard pipeline"
        assert_rows_are_mapped()

        app.search_var.set("")
        app.refresh_snippets()
        assert _pump_until(root, lambda: len(app._row_widgets) == app._render_batch_size)
        app._render_more_snippets()
        assert len(app._row_widgets) == 10
        assert app.list_canvas.bbox("all")[3] > app.list_canvas.winfo_height()
        app.list_canvas.yview_moveto(0)
        app._on_mousewheel(SimpleNamespace(num=5, delta=0, widget=app.list_canvas))
        assert app.list_canvas.yview()[0] > 0

        original_canvas_height = app.list_canvas.winfo_height()
        root.geometry("780x500")
        _pump_events(root, iterations=10, delay=0.01)
        assert_rows_are_mapped()
        assert app.list_canvas.winfo_height() < original_canvas_height
        root.geometry("1350x800")
        _pump_events(root, iterations=10, delay=0.01)
        assert_rows_are_mapped()
    finally:
        app.on_closing()


def test_large_history_renders_in_batches_and_cancels_stale_rows(tmp_path):
    db = DatabaseService(db_path=str(tmp_path / "incremental-render.db"))
    for index in range(30):
        db.create_snippet(
            title=f"History item {index}",
            content=("A longer preview line\n" * 4) if index % 2 else "Short preview",
            source="manual" if index % 2 else "clipboard",
        )
    rows = db.get_snippets()

    root = tk.Tk()
    root.withdraw()
    root.clipboard_get = lambda: ""
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    try:
        # A large result starts with one usable row and yields to Tk immediately.
        app._apply_snippets_to_ui(rows)
        assert len(app._row_widgets) == app._render_batch_size
        app._render_more_snippets()
        assert len(app._row_widgets) == app._render_batch_size * 2

        # Applying a newer result resets pagination to its first page.
        newest = [rows[-1]]
        app._apply_snippets_to_ui(newest)
        assert list(app._row_widgets) == [newest[0]["id"]]
        assert app.snippets == newest
    finally:
        app.on_closing()


def test_ui_dispatch_does_not_read_clipboard_on_tk_thread(tmp_path):
    db = DatabaseService(db_path=str(tmp_path / "no-ui-clipboard.db"))
    root = tk.Tk()
    root.withdraw()
    clipboard_calls = []
    root.clipboard_get = lambda: clipboard_calls.append(True) or ""
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    try:
        _pump_events(root, iterations=8, delay=0.02)
        assert clipboard_calls == []
    finally:
        app.on_closing()


def test_clipboard_is_imported_when_clipden_regains_focus(tmp_path):
    from types import SimpleNamespace

    db = DatabaseService(db_path=str(tmp_path / "focus-import.db"))
    root = tk.Tk()
    root.withdraw()
    root.clipboard_get = lambda: "Copied while ClipDen was in the background"
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    app.monitor._monitoring_error = "unsupported compositor"
    captured = []
    app.monitor._handle_new_clipboard_text = lambda content, allow_when_paused=False: captured.append(
        (content, allow_when_paused)
    )
    try:
        app._on_main_window_focus(SimpleNamespace(widget=root))
        _pump_events(root, iterations=4, delay=0.02)
        assert captured == [("Copied while ClipDen was in the background", True)]
    finally:
        app.on_closing()


def test_app_startup_search_filter_and_shutdown(tmp_path):
    db_file = tmp_path / "app_test.db"
    db = DatabaseService(db_path=str(db_file))
    db.create_snippet(title="Manual Note", content="Alpha local snippet", source="manual")
    db.create_snippet(title="Clipboard Note", content="Beta copied text", source="clipboard")

    root = tk.Tk()
    root.withdraw()
    root.clipboard_get = lambda: ""
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    _pump_events(root)

    from clipden.ui.widgets import MinimalScrollbar
    assert isinstance(app.list_scroll, MinimalScrollbar)
    assert isinstance(app.content_scroll, MinimalScrollbar)
    assert int(app.list_scroll.cget("width")) == int(app.content_scroll.cget("width")) == 5
    app.content_view.config(state=tk.NORMAL)
    app.content_view.insert("1.0", "Long description line.\n" * 100)
    app.content_view.config(state=tk.DISABLED)
    _pump_events(root, iterations=2, delay=0)
    assert app.content_view.yview()[1] < 1.0
    routed_scrolls = []
    app.content_view.yview_scroll = lambda *args: routed_scrolls.append(args)
    app._on_mousewheel(SimpleNamespace(num=5, delta=0, widget=app.content_view))
    assert routed_scrolls == [(1, "units")]
    assert app._on_content_key(SimpleNamespace(keysym="Down")) == "break"
    assert routed_scrolls[-1] == (1, "units")
    app.content_scroll._command("moveto", 1.0)
    assert app.content_view.yview()[1] == 1.0
    app._clear_detail_view()

    assert "Monitoring active" in app.monitoring_footer_lbl.cget("text")
    assert len(app._row_widgets) == 2
    assert all(
        button.cget("state") == tk.DISABLED
        for button in (app.copy_btn, app.edit_btn, app.delete_btn)
    )
    assert all(
        button._current_colors() == ("#282A30", "#8C909F", "#424754")
        for button in (app.copy_btn, app.edit_btn, app.delete_btn)
    )
    activated = []
    action_buttons = (app.copy_btn, app.edit_btn, app.delete_btn)
    for name, button in zip(("copy", "edit", "delete"), action_buttons):
        button._command = lambda name=name: activated.append(name)
        button._on_enter()
        button._on_press()
        button._on_release()
        button._on_key_activate()
    assert activated == []

    app._select_snippet(app.snippets[0])
    assert all(
        button.cget("state") == tk.NORMAL
        for button in action_buttons
    )
    assert app.copy_btn._current_colors() == ("#ADC6FF", "#002E6A", "#ADC6FF")
    assert app.edit_btn._current_colors() == ("#282A30", "#E2E2EB", "#424754")
    assert app.delete_btn._current_colors() == ("#111319", "#FFB4AB", "#111319")
    app._clear_detail_view()
    assert all(
        button.cget("state") == tk.DISABLED
        for button in action_buttons
    )

    # Filter by source
    app.filter_var.set("Manual")
    app.refresh_snippets()
    _pump_events(root)
    assert len(app._row_widgets) == 1
    assert app.snippets[0]["source"] == "manual"

    # Search query
    app.filter_var.set("All")
    app.search_var.set("Beta")
    app.refresh_snippets()
    _pump_events(root)
    assert len(app._row_widgets) == 1
    assert app.snippets[0]["title"] == "Clipboard Note"

    # Graceful and idempotent shutdown
    app.on_closing()
    app.on_closing()
    assert app.monitor.is_worker_alive is False
    assert db._conn is None


def test_filter_dropdown_popup_position_selection_and_dismissal():
    from clipden.ui.widgets import RoundedDropdown

    root = tk.Tk()
    root.geometry("600x420+80+80")
    sidebar = tk.Frame(root, width=260, bg="#1C1F26")
    sidebar.pack(side=tk.LEFT, fill=tk.Y)
    sidebar.pack_propagate(False)
    top_row = tk.Frame(sidebar, bg="#1C1F26")
    top_row.pack(padx=12, pady=16)
    variable = tk.StringVar(value="All")
    selected = []
    dropdown = RoundedDropdown(
        top_row,
        variable=variable,
        options=["All", "Manual", "Clipboard"],
        on_select=selected.append,
        width=105,
    )
    dropdown.pack()
    root.update()

    dropdown._open_menu()
    root.update()
    popup = dropdown._popup
    assert popup is not None
    assert popup.winfo_rootx() >= sidebar.winfo_rootx()
    assert popup.winfo_rootx() + popup.winfo_width() <= (
        sidebar.winfo_rootx() + sidebar.winfo_width()
    )
    assert popup.winfo_rooty() == dropdown.winfo_rooty() + dropdown.winfo_height() + 3

    row = popup.winfo_children()[0].inner.winfo_children()[2]
    row.winfo_children()[1].event_generate("<Button-1>")
    root.update()
    assert variable.get() == "Clipboard"
    assert selected == ["Clipboard"]
    assert dropdown._popup is None

    dropdown._open_menu()
    root.update()
    dropdown._on_popup_click(SimpleNamespace(x_root=500, y_root=300))
    assert dropdown._popup is None

    dropdown._open_menu()
    root.update()
    dropdown._popup.event_generate("<Escape>")
    root.update()
    assert dropdown._popup is None
    root.destroy()


def test_borderless_snippet_rows_preserve_hover_and_selection(tmp_path):
    db = DatabaseService(db_path=str(tmp_path / "rows.db"))
    db.create_snippet(title="First", content="First preview", source="manual")
    db.create_snippet(title="Second", content="Second preview", source="manual")
    long_title = "A title that should be shortened to fit the available sidebar row width"
    db.create_snippet(
        title=long_title,
        content="A preview with many words that must wrap into two lines and then truncate cleanly. More words beyond two lines.",
        source="manual",
    )
    root = tk.Tk()
    root.withdraw()
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
    _pump_events(root)

    rows_by_title = {snippet["title"]: snippet for snippet in app.snippets}
    first, second = rows_by_title["First"], rows_by_title["Second"]
    first_row = app._row_widgets[first["id"]]
    second_row = app._row_widgets[second["id"]]
    assert app.list_canvas.itemcget(first_row["card"], "fill") == "#191B22"
    assert app.list_canvas.itemcget(first_row["card"], "outline") == "#282A30"
    assert first_row["assigned_height"] > 20
    long_snippet = rows_by_title[long_title]
    long_row = app._row_widgets[long_snippet["id"]]
    root.update_idletasks()
    truncated_title = app._truncate_to_width(
        long_row["title"], long_row["title_font"], 60
    )
    assert truncated_title.endswith("…")
    wrapped = app._wrap_preview_to_width(long_row["preview"], long_row["preview_font"], 60)
    assert len(wrapped.splitlines()) <= 2
    assert wrapped.endswith("…")
    assert long_row["assigned_height"] > 20

    app._select_snippet(first)
    app._on_row_focus(first["id"], True)
    assert app.list_canvas.itemcget(first_row["card"], "outline") == "#282A30"
    app._on_row_focus(first["id"], False)
    assert app.list_canvas.itemcget(first_row["card"], "outline") == "#282A30"
    app._on_row_hover(second["id"], True)
    assert app.list_canvas.itemcget(first_row["card"], "fill") == "#282A30"
    assert app.list_canvas.itemcget(second_row["card"], "fill") == "#282A30"
    app._hovered_snippet_ids.discard(second["id"])
    app._refresh_row_style(second["id"])
    assert app.list_canvas.itemcget(first_row["card"], "fill") == "#282A30"
    assert app.list_canvas.itemcget(first_row["card"], "outline") == "#282A30"
    assert app.list_canvas.itemcget(second_row["card"], "fill") == "#191B22"

    app.on_closing()


def test_minimal_scrollbar_has_rounded_thumb_and_drag_support():
    from clipden.ui.widgets import MinimalScrollbar

    root = tk.Tk()
    root.geometry("160x180+30+30")
    commands = []
    scrollbar = MinimalScrollbar(root, command=lambda *args: commands.append(args))
    scrollbar.pack(fill=tk.Y)
    root.update()
    scrollbar.set("0.0", "0.25")
    root.update()
    assert int(scrollbar.cget("width")) == 5
    assert scrollbar._thumb_id is not None
    scrollbar._on_press(SimpleNamespace(y=scrollbar._thumb_top + 1))
    scrollbar._on_drag(SimpleNamespace(y=scrollbar._thumb_top + 20))
    assert commands and commands[-1][0] == "moveto"
    scrollbar._on_press(SimpleNamespace(y=scrollbar._thumb_bottom + 2))
    assert commands[-1] == ("scroll", 1, "pages")
    root.destroy()


def test_sidebar_mousewheel_supports_linux_and_touchpad_deltas():
    calls = []

    class ScrollCanvas:
        def yview_scroll(self, amount, unit):
            calls.append((amount, unit))

    canvas = ScrollCanvas()
    pagination_checks = []
    app = SimpleNamespace(
        list_canvas=canvas,
        _wheel_target=lambda _event: canvas,
        _maybe_render_more_snippets=lambda: pagination_checks.append(True),
    )
    ClipDenApp._on_mousewheel(app, SimpleNamespace(num=4, delta=0))
    ClipDenApp._on_mousewheel(app, SimpleNamespace(num=5, delta=0))
    ClipDenApp._on_mousewheel(app, SimpleNamespace(num="??", delta=120))
    ClipDenApp._on_mousewheel(app, SimpleNamespace(num="??", delta=-120))
    ClipDenApp._on_mousewheel(app, SimpleNamespace(num="??", delta=1))
    assert calls == [(-1, "units"), (1, "units"), (-1, "units"), (1, "units"), (-1, "units")]
    assert len(pagination_checks) == len(calls)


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


def test_settings_dialog_updates_poll_interval(tmp_path):
    db_file = tmp_path / "settings_test.db"
    db = DatabaseService(db_path=str(db_file))

    original_interval = config.poll_interval

    root = tk.Tk()
    root.withdraw()
    app = ClipDenApp(root, database=db, clipboard_reader=lambda: "")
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
