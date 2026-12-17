"""
Main Desktop Application Window for ClipDen.
Dark-first Linux clipboard manager with local SQLite persistence.
"""

import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Any, Callable, Dict, List, Optional

from clipden.clipboard_monitor import ClipboardMonitor
from clipden.database import db_service
from clipden.ui.settings_dialog import SettingsDialog
from clipden.ui.snippet_dialog import SnippetDialog
from clipden.ui.styles import COLORS, FONTS, apply_styles
from clipden.utils import format_timestamp, get_content_preview


class _DeleteConfirmDialog(tk.Toplevel):
    """Dark-themed confirmation dialog for destructive snippet deletion."""

    def __init__(self, parent: tk.Tk, title: str):
        super().__init__(parent)
        self.transient(parent)
        self.title("Delete Snippet")
        self.geometry("420x170")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg_main"])
        self.confirmed = False

        ui_font = FONTS["ui"]
        frame = ttk.Frame(self, padding=20, style="Main.TFrame")
        frame.pack(fill=tk.BOTH, expand=True)

        heading = tk.Label(
            frame,
            text="Delete snippet?",
            font=(ui_font, 12, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_primary"],
            anchor=tk.W,
        )
        heading.pack(fill=tk.X, pady=(0, 6))

        msg = tk.Label(
            frame,
            text=f"Permanently delete '{title}'? This cannot be undone.",
            font=(ui_font, 9),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
            wraplength=375,
            justify=tk.LEFT,
        )
        msg.pack(fill=tk.X, pady=(0, 16))

        btn_frame = ttk.Frame(frame, style="Main.TFrame")
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        cancel_btn = ttk.Button(
            btn_frame,
            text="Cancel",
            style="Secondary.TButton",
            command=self.destroy,
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        delete_btn = ttk.Button(
            btn_frame,
            text="Delete",
            style="Danger.TButton",
            command=self._confirm,
        )
        delete_btn.pack(side=tk.RIGHT)

        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self._confirm())

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{max(0, px + (pw - w) // 2)}+{max(0, py + (ph - h) // 2)}")
        self.grab_set()
        cancel_btn.focus_set()

    def _confirm(self) -> None:
        self.confirmed = True
        self.destroy()


class ClipDenApp:
    def __init__(self, root: tk.Tk, database=None):
        self.root = root
        self.root.title("clipden")
        self.root.geometry("1040x700")
        self.root.minsize(820, 520)
        self.root.configure(bg=COLORS["bg_main"])

        self._db_service = database or db_service

        # Thread-safe UI dispatch queue
        self.ui_queue: queue.Queue = queue.Queue()
        self._is_shutting_down = False
        self._ui_queue_after_id: Optional[str] = None
        self._schedule_ui_queue_processor()

        # Setup styling & fonts
        self.style = apply_styles(self.root)

        # State
        self.snippets: List[Dict[str, Any]] = []
        self.selected_snippet: Optional[Dict[str, Any]] = None
        self._row_widgets: Dict[str, Dict[str, Any]] = {}
        self._filter_buttons: Dict[str, tk.Button] = {}
        self._search_debounce_timer: Optional[threading.Timer] = None
        self._clear_msg_id: Optional[str] = None
        self._cached_clipboard_text: Optional[str] = None

        # Clipboard Monitor
        self.monitor = ClipboardMonitor(
            on_snippet_saved=self._on_snippet_captured_callback,
            on_status_change=self._on_monitor_status_change_callback,
        )
        self.monitor.set_db_service(self._db_service)
        self.monitor.set_clipboard_reader(self._get_clipboard_from_main_thread)

        # Build UI layout
        self._build_header()
        self._build_main_panes()
        self._build_footer()

        # Handle window close cleanly
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Keyboard shortcuts
        self.root.bind("<Control-n>", lambda _: self.open_new_snippet_dialog())
        self.root.bind("<Control-r>", lambda _: self.refresh_snippets())
        self.root.bind("<Control-f>", lambda _: self._focus_search())
        self.root.bind("<Control-c>", self._on_ctrl_c)
        self.root.bind("<Escape>", self._on_escape)

        # Verify local SQLite storage before loading snippets and starting monitor
        db_ok, db_msg = self._db_service.test_connection()
        if db_ok:
            self.refresh_snippets()
            self.monitor.start()
        else:
            self.monitoring_footer_lbl.config(
                text="● Storage unavailable",
                fg=COLORS["error"],
            )
            messagebox.showerror(
                "Storage Error",
                f"ClipDen could not initialize local storage:\n\n{db_msg}",
                parent=self.root,
            )

    def _get_clipboard_from_main_thread(self) -> Optional[str]:
        return self._cached_clipboard_text

    def _schedule_ui_queue_processor(self) -> None:
        """Process dispatched UI calls and sample clipboard safely on the Tkinter main thread."""
        while not self.ui_queue.empty():
            try:
                task = self.ui_queue.get_nowait()
                task()
            except Exception as e:
                print(f"[ClipDen] UI dispatch error: {e}")

        if hasattr(self, "monitor") and not self.monitor.is_paused and not self._is_shutting_down:
            try:
                self._cached_clipboard_text = self.root.clipboard_get()
            except Exception:
                self._cached_clipboard_text = None

        if not self._is_shutting_down:
            self._ui_queue_after_id = self.root.after(40, self._schedule_ui_queue_processor)

    def dispatch_to_ui(self, func: Callable[[], None]) -> None:
        """Enqueue a callable to be executed safely on the Tkinter main thread."""
        self.ui_queue.put(func)

    # ------------------------------------------------------------------
    # Layout Builders
    # ------------------------------------------------------------------

    def _build_header(self) -> None:
        wordmark_font = FONTS["wordmark"]

        header = tk.Frame(self.root, bg=COLORS["bg_main"], padx=20, pady=14)
        header.pack(fill=tk.X)

        # Left: lowercase 'clipden' wordmark (Bitcount Grid Double)
        wordmark = tk.Label(
            header,
            text="clipden",
            font=(wordmark_font, 22),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_main"],
        )
        wordmark.pack(side=tk.LEFT)

        # Right: Pause/Resume and Settings
        actions = tk.Frame(header, bg=COLORS["bg_main"])
        actions.pack(side=tk.RIGHT)

        settings_btn = ttk.Button(
            actions,
            text="⚙ Settings",
            style="Secondary.TButton",
            command=self.open_settings_dialog,
        )
        settings_btn.pack(side=tk.RIGHT)

        self.pause_resume_btn = ttk.Button(
            actions,
            text="⏸ Pause",
            style="Secondary.TButton",
            command=self._toggle_monitoring,
        )
        self.pause_resume_btn.pack(side=tk.RIGHT, padx=(0, 8))

        # Subtle header divider
        tk.Frame(self.root, bg=COLORS["border"], height=1).pack(fill=tk.X)

    def _build_main_panes(self) -> None:
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        body = tk.Frame(self.root, bg=COLORS["bg_main"])
        body.pack(fill=tk.BOTH, expand=True)

        # Left sidebar / snippet browser
        left_panel = tk.Frame(body, bg=COLORS["bg_panel"], width=380)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=False)
        left_panel.pack_propagate(False)

        # Sidebar top controls: + New Snippet & embedded-clear Search
        sidebar_top = tk.Frame(left_panel, bg=COLORS["bg_panel"], padx=12, pady=12)
        sidebar_top.pack(fill=tk.X)

        new_btn = ttk.Button(
            sidebar_top,
            text="+ New Snippet",
            style="Primary.TButton",
            command=self.open_new_snippet_dialog,
        )
        new_btn.pack(fill=tk.X, pady=(0, 10))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search_changed)

        self._search_box = tk.Frame(
            sidebar_top,
            bg=COLORS["bg_elevated"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
            padx=8,
            pady=4,
        )
        self._search_box.pack(fill=tk.X)

        self.search_entry = tk.Entry(
            self._search_box,
            textvariable=self.search_var,
            font=(ui_font, 10),
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=2)
        self.search_entry.bind(
            "<FocusIn>",
            lambda _: self._search_box.config(highlightbackground=COLORS["accent"]),
        )
        self.search_entry.bind(
            "<FocusOut>",
            lambda _: self._search_box.config(highlightbackground=COLORS["border"]),
        )

        self.clear_search_btn = tk.Label(
            self._search_box,
            text="×",
            font=(ui_font, 12, "bold"),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_elevated"],
            cursor="hand2",
            padx=4,
        )
        self.clear_search_btn.bind("<Button-1>", lambda _: self._clear_search())
        self.clear_search_btn.bind(
            "<Enter>",
            lambda _: self.clear_search_btn.config(fg=COLORS["text_primary"]),
        )
        self.clear_search_btn.bind(
            "<Leave>",
            lambda _: self.clear_search_btn.config(fg=COLORS["text_muted"]),
        )

        # Filter bar
        self.filter_var = tk.StringVar(value="All")
        filter_bar = tk.Frame(left_panel, bg=COLORS["bg_panel"], padx=12)
        filter_bar.pack(fill=tk.X, pady=(0, 10))

        for label in ("All", "Clipboard", "Manual"):
            btn = tk.Button(
                filter_bar,
                text=label,
                font=(ui_font, 9, "bold"),
                relief=tk.FLAT,
                bd=0,
                padx=12,
                pady=5,
                cursor="hand2",
                command=lambda v=label: self._select_filter(v),
            )
            btn.pack(side=tk.LEFT, padx=(0, 6))
            self._filter_buttons[label] = btn

        self._update_filter_buttons()
        tk.Frame(left_panel, bg=COLORS["border"], height=1).pack(fill=tk.X)

        # Scrollable snippet list
        list_container = tk.Frame(left_panel, bg=COLORS["bg_panel"])
        list_container.pack(fill=tk.BOTH, expand=True)

        self.list_canvas = tk.Canvas(
            list_container,
            bg=COLORS["bg_panel"],
            highlightthickness=0,
            bd=0,
        )
        list_scroll = ttk.Scrollbar(
            list_container,
            orient=tk.VERTICAL,
            style="Dark.Vertical.TScrollbar",
            command=self.list_canvas.yview,
        )
        self.list_canvas.configure(yscrollcommand=list_scroll.set)

        list_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.list_inner = tk.Frame(self.list_canvas, bg=COLORS["bg_panel"])
        self._canvas_window = self.list_canvas.create_window(
            (0, 0), window=self.list_inner, anchor=tk.NW
        )

        self.list_inner.bind(
            "<Configure>",
            lambda _: self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all")),
        )
        self.list_canvas.bind(
            "<Configure>",
            lambda e: self.list_canvas.itemconfigure(self._canvas_window, width=e.width),
        )
        self.list_canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.list_canvas.bind_all("<Button-5>", self._on_mousewheel)

        # Vertical divider between list and detail
        tk.Frame(body, bg=COLORS["border"], width=1).pack(side=tk.LEFT, fill=tk.Y)

        # Right panel: snippet detail
        right_panel = tk.Frame(body, bg=COLORS["bg_main"], padx=24, pady=20)
        right_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        detail_header = tk.Frame(right_panel, bg=COLORS["bg_main"])
        detail_header.pack(fill=tk.X, pady=(0, 12))

        self.detail_title = tk.Label(
            detail_header,
            text="Select a snippet",
            font=(ui_font, 15, "bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_main"],
            anchor=tk.W,
            wraplength=540,
            justify=tk.LEFT,
        )
        self.detail_title.pack(fill=tk.X)

        self.detail_meta = tk.Label(
            detail_header,
            text="Choose an item from the list to view, copy, or edit its contents.",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
            anchor=tk.W,
        )
        self.detail_meta.pack(fill=tk.X, pady=(4, 0))

        # Action bar
        actions_bar = tk.Frame(right_panel, bg=COLORS["bg_main"])
        actions_bar.pack(fill=tk.X, pady=(0, 14))

        self.copy_btn = ttk.Button(
            actions_bar,
            text="Copy",
            style="Primary.TButton",
            command=self.copy_selected_to_clipboard,
            state=tk.DISABLED,
        )
        self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.edit_btn = ttk.Button(
            actions_bar,
            text="Edit",
            style="Secondary.TButton",
            command=self.edit_selected_snippet,
            state=tk.DISABLED,
        )
        self.edit_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.delete_btn = ttk.Button(
            actions_bar,
            text="Delete",
            style="Danger.TButton",
            command=self.delete_selected_snippet,
            state=tk.DISABLED,
        )
        self.delete_btn.pack(side=tk.LEFT)

        # Content viewer
        content_frame = tk.Frame(
            right_panel,
            bg=COLORS["bg_panel"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        content_frame.pack(fill=tk.BOTH, expand=True)

        content_scroll = ttk.Scrollbar(
            content_frame,
            orient=tk.VERTICAL,
            style="Dark.Vertical.TScrollbar",
        )
        self.content_view = tk.Text(
            content_frame,
            wrap=tk.WORD,
            font=(mono_font, 10),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            yscrollcommand=content_scroll.set,
            padx=14,
            pady=14,
        )
        content_scroll.config(command=self.content_view.yview)

        content_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.content_view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.content_view.config(state=tk.DISABLED)

    def _build_footer(self) -> None:
        ui_font = FONTS["ui"]

        tk.Frame(self.root, bg=COLORS["border"], height=1).pack(fill=tk.X, side=tk.BOTTOM)
        footer = tk.Frame(self.root, bg=COLORS["bg_main"], padx=20, pady=8)
        footer.pack(fill=tk.X, side=tk.BOTTOM)

        # Left: clickable monitoring indicator
        self.monitoring_footer_lbl = tk.Label(
            footer,
            text="● Monitoring active",
            font=(ui_font, 9),
            fg=COLORS["success"],
            bg=COLORS["bg_main"],
            cursor="hand2",
        )
        self.monitoring_footer_lbl.pack(side=tk.LEFT)
        self.monitoring_footer_lbl.bind("<Button-1>", lambda _: self._toggle_monitoring())

        self.count_lbl = tk.Label(
            footer,
            text="0 snippets",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
        )
        self.count_lbl.pack(side=tk.LEFT, padx=(16, 0))

        self.flash_msg_lbl = tk.Label(
            footer,
            text="",
            font=(ui_font, 9, "bold"),
            fg=COLORS["accent"],
            bg=COLORS["bg_main"],
        )
        self.flash_msg_lbl.pack(side=tk.LEFT, padx=(16, 0))

        # Right: Softmerise attribution ("A softmerise product" on same baseline)
        brand_frame = tk.Frame(footer, bg=COLORS["bg_main"])
        brand_frame.pack(side=tk.RIGHT)

        tk.Label(
            brand_frame,
            text="A ",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
            bd=0,
            padx=0,
        ).pack(side=tk.LEFT, anchor=tk.S)

        tk.Label(
            brand_frame,
            text="softmerise",
            font=(ui_font, 9, "bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_main"],
            bd=0,
            padx=0,
        ).pack(side=tk.LEFT, anchor=tk.S)

        tk.Label(
            brand_frame,
            text=" product",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
            bd=0,
            padx=0,
        ).pack(side=tk.LEFT, anchor=tk.S)

    # ------------------------------------------------------------------
    # Navigation, List Rendering & Interactions
    # ------------------------------------------------------------------

    def _on_mousewheel(self, event) -> None:
        if event.num == 4:
            self.list_canvas.yview_scroll(-3, "units")
        elif event.num == 5:
            self.list_canvas.yview_scroll(3, "units")

    def _select_filter(self, label: str) -> None:
        self.filter_var.set(label)
        self._update_filter_buttons()
        self.refresh_snippets()

    def _update_filter_buttons(self) -> None:
        active = self.filter_var.get()
        for label, btn in self._filter_buttons.items():
            if label == active:
                btn.config(
                    bg=COLORS["bg_elevated"],
                    fg=COLORS["accent"],
                    activebackground=COLORS["bg_elevated"],
                    activeforeground=COLORS["accent"],
                )
            else:
                btn.config(
                    bg=COLORS["bg_panel"],
                    fg=COLORS["text_secondary"],
                    activebackground=COLORS["bg_elevated"],
                    activeforeground=COLORS["text_primary"],
                )

    def _focus_search(self) -> None:
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)

    def _on_ctrl_c(self, _=None):
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
            try:
                if focused.selection_present():
                    return None
            except Exception:
                pass
            if isinstance(focused, tk.Text):
                try:
                    if focused.tag_ranges(tk.SEL):
                        return None
                except Exception:
                    pass
        if self.selected_snippet:
            self.copy_selected_to_clipboard()
            return "break"
        return None

    def _on_escape(self, _=None) -> None:
        focused = self.root.focus_get()
        if focused == self.search_entry and self.search_var.get():
            self.search_var.set("")
            return
        self._clear_detail_view()
        self._update_row_selection_styles(None)

    def show_flash_message(self, text: str, duration_ms: int = 3000) -> None:
        """Display a temporary non-intrusive status message in the footer."""
        if self._clear_msg_id:
            try:
                self.root.after_cancel(self._clear_msg_id)
            except Exception:
                pass
        self.flash_msg_lbl.config(text=text)
        self._clear_msg_id = self.root.after(
            duration_ms, lambda: self.flash_msg_lbl.config(text="")
        )

    def _toggle_monitoring(self) -> None:
        self.monitor.toggle_pause()

    def _update_monitoring_ui(self, is_active: bool) -> None:
        if is_active:
            self.pause_resume_btn.config(text="⏸ Pause")
            self.monitoring_footer_lbl.config(
                text="● Monitoring active",
                fg=COLORS["success"],
            )
            self.show_flash_message("Monitoring resumed")
        else:
            self.pause_resume_btn.config(text="▶ Resume")
            self.monitoring_footer_lbl.config(
                text="● Monitoring paused",
                fg=COLORS["accent"],
            )
            self.show_flash_message("Monitoring paused")

    def _on_monitor_status_change_callback(self, is_active: bool) -> None:
        self.dispatch_to_ui(lambda: self._update_monitoring_ui(is_active))

    def _on_snippet_captured_callback(self, snippet: dict) -> None:
        def on_ui():
            self.show_flash_message(f"Captured: {snippet.get('title', 'New Snippet')}")
            self.refresh_snippets(auto_select_first=False)

        self.dispatch_to_ui(on_ui)

    def _clear_search(self) -> None:
        if self._search_debounce_timer:
            self._search_debounce_timer.cancel()
            self._search_debounce_timer = None
        self.search_var.set("")
        self.refresh_snippets()

    def _on_search_changed(self, *_) -> None:
        has_text = bool(self.search_var.get())
        if has_text:
            if not self.clear_search_btn.winfo_ismapped():
                self.clear_search_btn.pack(side=tk.RIGHT)
        else:
            if self.clear_search_btn.winfo_ismapped():
                self.clear_search_btn.pack_forget()

        if self._search_debounce_timer:
            self._search_debounce_timer.cancel()
        self._search_debounce_timer = threading.Timer(
            0.25, lambda: self.dispatch_to_ui(self.refresh_snippets)
        )
        self._search_debounce_timer.start()

    def refresh_snippets(self, auto_select_first: bool = False) -> None:
        """Fetch snippets from local SQLite on a background thread and update the list."""
        if self._is_shutting_down:
            return
        self._update_filter_buttons()
        search_query = self.search_var.get().strip()
        source_val = self.filter_var.get().lower()
        source_filter = source_val if source_val in ("clipboard", "manual") else None

        def worker():
            try:
                data = self._db_service.get_snippets(
                    search_query=search_query if search_query else None,
                    source_filter=source_filter,
                )
                if self._is_shutting_down:
                    return
                self.dispatch_to_ui(lambda: self._apply_snippets_to_ui(data, auto_select_first))
            except Exception as e:
                if self._is_shutting_down:
                    return
                print(f"[ClipDen] Fetch error: {type(e).__name__}")

        threading.Thread(target=worker, daemon=True).start()

    def _apply_snippets_to_ui(
        self, items: List[Dict[str, Any]], auto_select_first: bool = False
    ) -> None:
        self.snippets = items
        ui_font = FONTS["ui"]
        current_selected_id = self.selected_snippet.get("id") if self.selected_snippet else None

        for child in self.list_inner.winfo_children():
            child.destroy()
        self._row_widgets.clear()

        self.count_lbl.config(text=f"{len(items)} snippet{'s' if len(items) != 1 else ''}")

        if not items:
            empty_text = (
                "No matching snippets."
                if self.search_var.get().strip() or self.filter_var.get() != "All"
                else "No snippets yet.\nCopy text or click + New Snippet."
            )
            tk.Label(
                self.list_inner,
                text=empty_text,
                font=(ui_font, 10),
                fg=COLORS["text_muted"],
                bg=COLORS["bg_panel"],
                justify=tk.CENTER,
                pady=40,
            ).pack(fill=tk.X, padx=16)
            self._clear_detail_view()
            return

        matched_snippet = None
        for s in items:
            s_id = s["id"]
            if s_id == current_selected_id:
                matched_snippet = s
            self._create_snippet_row(s)

        if matched_snippet:
            self._select_snippet(matched_snippet)
        elif auto_select_first and items:
            self._select_snippet(items[0])
        elif not self.selected_snippet:
            self._clear_detail_view()

    def _create_snippet_row(self, snippet: Dict[str, Any]) -> None:
        ui_font = FONTS["ui"]
        s_id = snippet["id"]
        title = snippet.get("title") or "Untitled"
        preview = get_content_preview(snippet.get("content", ""), max_chars=72)
        source = (snippet.get("source") or "clipboard").capitalize()
        ts = format_timestamp(snippet.get("created_at", ""))

        row = tk.Frame(self.list_inner, bg=COLORS["bg_panel"], cursor="hand2")
        row.pack(fill=tk.X)

        accent_bar = tk.Frame(row, bg=COLORS["bg_panel"], width=3)
        accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        content_box = tk.Frame(row, bg=COLORS["bg_panel"], padx=12, pady=10)
        content_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        title_lbl = tk.Label(
            content_box,
            text=title,
            font=(ui_font, 10, "bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        title_lbl.pack(fill=tk.X)

        preview_lbl = tk.Label(
            content_box,
            text=preview,
            font=(ui_font, 9),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        preview_lbl.pack(fill=tk.X, pady=(2, 4))

        meta_lbl = tk.Label(
            content_box,
            text=f"{source}  •  {ts}",
            font=(ui_font, 8),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        meta_lbl.pack(fill=tk.X)

        tk.Frame(self.list_inner, bg=COLORS["border"], height=1).pack(fill=tk.X)

        self._row_widgets[s_id] = {
            "row": row,
            "accent": accent_bar,
            "box": content_box,
            "labels": (title_lbl, preview_lbl, meta_lbl),
        }

        for widget in (row, content_box, title_lbl, preview_lbl, meta_lbl):
            widget.bind("<Button-1>", lambda _, s=snippet: self._select_snippet(s))
            widget.bind("<Enter>", lambda _, sid=s_id: self._on_row_hover(sid, True))
            widget.bind("<Leave>", lambda _, sid=s_id: self._on_row_hover(sid, False))

    def _on_row_hover(self, s_id: str, entering: bool) -> None:
        if self.selected_snippet and self.selected_snippet.get("id") == s_id:
            return
        widgets = self._row_widgets.get(s_id)
        if not widgets:
            return
        bg = COLORS["bg_elevated"] if entering else COLORS["bg_panel"]
        widgets["row"].config(bg=bg)
        widgets["box"].config(bg=bg)
        for lbl in widgets["labels"]:
            lbl.config(bg=bg)

    def _update_row_selection_styles(self, selected_id: Optional[str]) -> None:
        for s_id, widgets in self._row_widgets.items():
            is_selected = s_id == selected_id
            bg = COLORS["selected_bg"] if is_selected else COLORS["bg_panel"]
            bar_bg = COLORS["accent"] if is_selected else COLORS["bg_panel"]
            widgets["row"].config(bg=bg)
            widgets["box"].config(bg=bg)
            widgets["accent"].config(bg=bar_bg)
            for lbl in widgets["labels"]:
                lbl.config(bg=bg)

    def _select_snippet(self, snippet: Dict[str, Any]) -> None:
        self.selected_snippet = snippet
        self._update_row_selection_styles(snippet.get("id"))
        self._populate_detail_view(snippet)

    def _populate_detail_view(self, snippet: Dict[str, Any]) -> None:
        self.detail_title.config(text=snippet.get("title", "Untitled Snippet"))

        source = (snippet.get("source") or "clipboard").capitalize()
        created = format_timestamp(snippet.get("created_at", ""))
        updated = format_timestamp(snippet.get("updated_at", ""))

        meta_text = f"{source}   •   Created {created}"
        if updated and updated != created:
            meta_text += f"   •   Updated {updated}"
        self.detail_meta.config(text=meta_text)

        self.content_view.config(state=tk.NORMAL)
        self.content_view.delete("1.0", tk.END)
        self.content_view.insert("1.0", snippet.get("content", ""))
        self.content_view.config(state=tk.DISABLED)

        self.copy_btn.config(state=tk.NORMAL)
        self.edit_btn.config(state=tk.NORMAL)
        self.delete_btn.config(state=tk.NORMAL)

    def _clear_detail_view(self) -> None:
        self.selected_snippet = None
        self.detail_title.config(text="Select a snippet")
        self.detail_meta.config(
            text="Choose an item from the list to view, copy, or edit its contents."
        )
        self.content_view.config(state=tk.NORMAL)
        self.content_view.delete("1.0", tk.END)
        self.content_view.config(state=tk.DISABLED)

        self.copy_btn.config(state=tk.DISABLED)
        self.edit_btn.config(state=tk.DISABLED)
        self.delete_btn.config(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # CRUD & Dialog Actions
    # ------------------------------------------------------------------

    def copy_selected_to_clipboard(self) -> None:
        """Copy current snippet's content to system clipboard without triggering re-capture."""
        if not self.selected_snippet:
            return

        content = self.selected_snippet.get("content", "")
        if not content:
            return

        success = self.monitor.copy_to_system_clipboard(content)
        if success:
            self.show_flash_message("Copied to clipboard")
        else:
            self.show_flash_message("Failed to copy to clipboard", duration_ms=4000)

    def open_new_snippet_dialog(self) -> None:
        """Open dialog to manually create a new snippet."""
        def save_worker(title: str, content: str):
            try:
                self._db_service.create_snippet(title=title, content=content, source="manual")
                self.dispatch_to_ui(lambda: self.show_flash_message("Snippet created"))
                self.dispatch_to_ui(lambda: self.refresh_snippets(auto_select_first=True))
            except Exception as e:
                self.dispatch_to_ui(
                    lambda err=e: messagebox.showerror(
                        "Save Error", f"Could not create snippet:\n{err}", parent=self.root
                    )
                )

        SnippetDialog(
            parent=self.root,
            title_text="New Snippet",
            on_save=lambda t, c: threading.Thread(
                target=save_worker, args=(t, c), daemon=True
            ).start(),
        )

    def edit_selected_snippet(self) -> None:
        """Open dialog to edit title and content of selected snippet."""
        if not self.selected_snippet:
            return

        snippet_id = self.selected_snippet["id"]

        def save_worker(title: str, content: str):
            try:
                self._db_service.update_snippet(
                    snippet_id=snippet_id, title=title, content=content
                )
                self.dispatch_to_ui(lambda: self.show_flash_message("Snippet updated"))
                self.dispatch_to_ui(self.refresh_snippets)
            except Exception as e:
                self.dispatch_to_ui(
                    lambda err=e: messagebox.showerror(
                        "Update Error", f"Could not update snippet:\n{err}", parent=self.root
                    )
                )

        SnippetDialog(
            parent=self.root,
            title_text="Edit Snippet",
            initial_title=self.selected_snippet.get("title", ""),
            initial_content=self.selected_snippet.get("content", ""),
            on_save=lambda t, c: threading.Thread(
                target=save_worker, args=(t, c), daemon=True
            ).start(),
        )

    def delete_selected_snippet(self) -> None:
        """Prompt user with dark confirmation dialog and delete selected snippet."""
        if not self.selected_snippet:
            return

        title = self.selected_snippet.get("title", "this snippet")
        dialog = _DeleteConfirmDialog(self.root, title=title)
        self.root.wait_window(dialog)
        if not dialog.confirmed:
            return

        snippet_id = self.selected_snippet["id"]

        def delete_worker():
            try:
                self._db_service.delete_snippet(snippet_id)
                self.dispatch_to_ui(lambda: self.show_flash_message("Snippet deleted"))
                self.dispatch_to_ui(self.refresh_snippets)
            except Exception as e:
                self.dispatch_to_ui(
                    lambda err=e: messagebox.showerror(
                        "Delete Error", f"Could not delete snippet:\n{err}", parent=self.root
                    )
                )

        threading.Thread(target=delete_worker, daemon=True).start()

    def open_settings_dialog(self) -> None:
        """Open settings dialog for local storage info and clipboard preferences."""
        SettingsDialog(
            parent=self.root,
            db_path=self._db_service.db_path,
            on_settings_updated=lambda: self.show_flash_message("Settings updated"),
        )

    def on_closing(self) -> None:
        """Clean shutdown hook when closing main window."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True

        if self._search_debounce_timer:
            try:
                self._search_debounce_timer.cancel()
            except Exception:
                pass
            self._search_debounce_timer = None

        if self._ui_queue_after_id:
            try:
                self.root.after_cancel(self._ui_queue_after_id)
            except Exception:
                pass
            self._ui_queue_after_id = None

        if self._clear_msg_id:
            try:
                self.root.after_cancel(self._clear_msg_id)
            except Exception:
                pass
            self._clear_msg_id = None

        try:
            self.monitor.stop()
        except Exception:
            pass

        try:
            self._db_service.close()
        except Exception:
            pass

        try:
            self.root.destroy()
        except tk.TclError:
            pass
