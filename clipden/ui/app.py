"""
Main Desktop Application Window for ClipDen.
Dark-first Linux clipboard manager with local SQLite persistence.
"""

import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont
from typing import Any, Callable, Dict, List, Optional

from clipden.clipboard_monitor import ClipboardMonitor
from clipden.database import db_service
from clipden.ui.settings_dialog import SettingsDialog
from clipden.ui.snippet_dialog import SnippetDialog
from clipden.ui.styles import COLORS, FONTS, apply_styles
from clipden.ui.widgets import MinimalScrollbar, RoundedButton, RoundedDropdown, RoundedFrame
from clipden.utils import format_relative_timestamp, format_timestamp, get_snippet_preview

_SEARCH_PLACEHOLDER = "Search snippets..."


class _DeleteConfirmDialog(tk.Toplevel):
    """Dark-themed rounded confirmation dialog for destructive snippet deletion."""

    def __init__(self, parent: tk.Tk, title: str):
        super().__init__(parent)
        self.transient(parent)
        self.title("Delete Snippet")
        self.geometry("430x180")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg_main"])
        self.confirmed = False

        ui_font = FONTS["ui"]
        outer = tk.Frame(self, bg=COLORS["bg_main"], padx=14, pady=14)
        outer.pack(fill=tk.BOTH, expand=True)

        card = RoundedFrame(
            outer,
            radius=12,
            bg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=16,
        )
        card.pack(fill=tk.BOTH, expand=True)

        heading = tk.Label(
            card.inner,
            text="Delete snippet?",
            font=(ui_font, 12, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            anchor=tk.W,
        )
        heading.pack(fill=tk.X, pady=(0, 6))

        msg = tk.Label(
            card.inner,
            text=f"Permanently delete '{title}'? This cannot be undone.",
            font=(ui_font, 9),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
            wraplength=360,
            justify=tk.LEFT,
        )
        msg.pack(fill=tk.X, pady=(0, 14))

        btn_frame = tk.Frame(card.inner, bg=COLORS["bg_panel"])
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        delete_btn = RoundedButton(
            btn_frame,
            text="Delete",
            command=self._confirm,
            radius=9,
            bg_color=COLORS["danger_bg"],
            hover_color=COLORS["danger_hover"],
            active_color=COLORS["danger_hover"],
            border_color=COLORS["error"],
            fg_color=COLORS["error"],
            font=(ui_font, 10, "bold"),
            width=90,
            height=34,
            parent_bg=COLORS["bg_panel"],
        )
        delete_btn.pack(side=tk.RIGHT)

        cancel_btn = RoundedButton(
            btn_frame,
            text="Cancel",
            command=self.destroy,
            radius=9,
            width=90,
            height=34,
            parent_bg=COLORS["bg_panel"],
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(0, 8))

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
        self.root.minsize(780, 500)
        self.root.configure(bg=COLORS["bg_main"])

        self._db_service = database or db_service

        # Thread-safe UI dispatch queue
        self.ui_queue: queue.Queue = queue.Queue()
        self._is_shutting_down = False
        self._ui_queue_after_id: Optional[str] = None
        self._schedule_ui_queue_processor()

        # Setup styling & fonts
        self.style = apply_styles(self.root)
        ui_font = FONTS["ui"]
        self._row_title_font = tkfont.Font(root=self.root, font=(ui_font, 10, "bold"))
        self._row_preview_font = tkfont.Font(root=self.root, font=(ui_font, 9))
        self._row_meta_font = tkfont.Font(root=self.root, font=(ui_font, 8))

        # State
        self.snippets: List[Dict[str, Any]] = []
        self.selected_snippet: Optional[Dict[str, Any]] = None
        self._row_widgets: Dict[str, Dict[str, Any]] = {}
        self._hovered_snippet_ids = set()
        self._focused_snippet_id: Optional[str] = None
        self._placeholder_active = True
        self._search_debounce_timer: Optional[threading.Timer] = None
        self._clear_msg_id: Optional[str] = None
        self._cached_clipboard_text: Optional[str] = None
        self._refresh_generation = 0
        self._render_generation = 0
        self._render_batch_size = 8
        self._render_next_index = 0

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
        self.root.bind("<Control-k>", lambda _: self._focus_search())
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
            self._ui_queue_after_id = self.root.after(100, self._schedule_ui_queue_processor)

    def dispatch_to_ui(self, func: Callable[[], None]) -> None:
        """Enqueue a callable to be executed safely on the Tkinter main thread."""
        self.ui_queue.put(func)

    # ------------------------------------------------------------------
    # Layout Builders
    # ------------------------------------------------------------------

    def _build_header(self) -> None:
        ui_font = FONTS["ui"]
        wordmark_font = FONTS["wordmark"]

        header = tk.Frame(self.root, bg=COLORS["bg_main"], padx=18, pady=12)
        header.pack(fill=tk.X)

        # LEFT: lowercase 'clipden' wordmark
        wordmark = tk.Label(
            header,
            text="clipden",
            font=(wordmark_font, 22),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_main"],
        )
        wordmark.pack(side=tk.LEFT)

        # RIGHT: Two compact, equally sized icon-only controls (Pause/Resume & Settings)
        actions = tk.Frame(header, bg=COLORS["bg_main"])
        actions.pack(side=tk.RIGHT)

        self.pause_resume_btn = RoundedButton(
            actions,
            text="⏸ Pause",
            display_text="⏸",
            command=self._toggle_monitoring,
            radius=9,
            width=38,
            height=38,
            font=(ui_font, 12),
            parent_bg=COLORS["bg_main"],
            tooltip="Pause monitoring",
        )
        self.pause_resume_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.settings_btn = RoundedButton(
            actions,
            text="⚙",
            display_text="⚙",
            command=self.open_settings_dialog,
            radius=9,
            width=38,
            height=38,
            font=(ui_font, 12),
            parent_bg=COLORS["bg_main"],
            tooltip="Settings",
        )
        self.settings_btn.pack(side=tk.LEFT)

        # CENTRE: Expanding rounded search field
        self._search_box = RoundedFrame(
            header,
            radius=10,
            bg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=6,
            height=38,
        )
        self._search_box.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(20, 14))

        self._search_icon = tk.Label(
            self._search_box.inner,
            text="🔍",
            font=(ui_font, 10),
            fg=COLORS["accent"],
            bg=COLORS["bg_elevated"],
            padx=6,
        )
        self._search_icon.pack(side=tk.LEFT)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search_changed)

        self.search_entry = tk.Entry(
            self._search_box.inner,
            textvariable=self.search_var,
            font=(ui_font, 10),
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_muted"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.search_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(2, 4))
        self.search_entry.insert(0, _SEARCH_PLACEHOLDER)
        self._placeholder_active = True

        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)

        self.search_hint_lbl = tk.Label(
            self._search_box.inner,
            text="Ctrl + K",
            font=(ui_font, 8),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_elevated"],
            padx=6,
        )
        self.search_hint_lbl.pack(side=tk.RIGHT)

        self.clear_search_btn = tk.Label(
            self._search_box.inner,
            text="×",
            font=(ui_font, 12, "bold"),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_elevated"],
            cursor="hand2",
            padx=6,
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

    def _build_main_panes(self) -> None:
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        body = tk.Frame(self.root, bg=COLORS["bg_main"], padx=18, pady=4)
        body.pack(fill=tk.BOTH, expand=True)

        # Left sidebar (rounded main panel)
        left_panel = RoundedFrame(
            body,
            radius=13,
            bg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=10,
            width=370,
        )
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 12))
        left_panel.pack_propagate(False)

        # Sidebar top row: + New Snippet (70-75%) & Filter dropdown (25-30%)
        top_row = tk.Frame(left_panel.inner, bg=COLORS["bg_panel"])
        top_row.pack(fill=tk.X, pady=(0, 10))
        top_row.columnconfigure(0, weight=7)
        top_row.columnconfigure(1, weight=3)

        new_btn = RoundedButton(
            top_row,
            text="+ New Snippet",
            command=self.open_new_snippet_dialog,
            radius=9,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            border_color=COLORS["accent"],
            fg_color=COLORS["text_primary"],
            font=(ui_font, 10, "bold"),
            width=220,
            height=36,
            parent_bg=COLORS["bg_panel"],
        )
        new_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.filter_var = tk.StringVar(value="All")
        self.filter_dropdown = RoundedDropdown(
            top_row,
            variable=self.filter_var,
            options=["All", "Manual", "Clipboard"],
            on_select=lambda _: self.refresh_snippets(),
            radius=9,
            width=105,
            height=36,
            parent_bg=COLORS["bg_panel"],
        )
        self.filter_dropdown.grid(row=0, column=1, sticky="ew")

        # Scrollable snippet list
        list_container = tk.Frame(left_panel.inner, bg=COLORS["bg_panel"])
        list_container.pack(fill=tk.BOTH, expand=True)

        self.list_canvas = tk.Canvas(
            list_container,
            bg=COLORS["bg_panel"],
            highlightthickness=0,
            bd=0,
        )
        self.list_scroll = MinimalScrollbar(
            list_container,
            command=self._scroll_snippet_list,
            parent_bg=COLORS["bg_panel"],
            width=5,
        )
        self.list_canvas.configure(yscrollcommand=self.list_scroll.set)

        self.list_scroll.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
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
        self.list_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Right panel: rounded detail panel
        right_panel = RoundedFrame(
            body,
            radius=13,
            bg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=18,
        )
        right_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        detail_header = tk.Frame(right_panel.inner, bg=COLORS["bg_panel"])
        detail_header.pack(fill=tk.X, pady=(0, 12))

        self.detail_title = tk.Label(
            detail_header,
            text="Select a snippet",
            font=(ui_font, 15, "bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
            wraplength=520,
            justify=tk.LEFT,
        )
        self.detail_title.pack(fill=tk.X)

        self.detail_meta = tk.Label(
            detail_header,
            text="Choose an item from the list to view, copy, or edit its contents.",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        self.detail_meta.pack(fill=tk.X, pady=(4, 0))

        # Action bar
        actions_bar = tk.Frame(right_panel.inner, bg=COLORS["bg_panel"])
        actions_bar.pack(fill=tk.X, pady=(0, 14))

        self.copy_btn = RoundedButton(
            actions_bar,
            text="Copy",
            command=self.copy_selected_to_clipboard,
            radius=9,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            border_color=COLORS["accent"],
            fg_color=COLORS["text_primary"],
            font=(ui_font, 10, "bold"),
            width=88,
            height=34,
            parent_bg=COLORS["bg_panel"],
            disabled_bg=COLORS["bg_elevated"],
            state=tk.DISABLED,
        )
        self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.edit_btn = RoundedButton(
            actions_bar,
            text="Edit",
            command=self.edit_selected_snippet,
            radius=9,
            width=80,
            height=34,
            parent_bg=COLORS["bg_panel"],
            disabled_bg=COLORS["bg_elevated"],
            state=tk.DISABLED,
        )
        self.edit_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.delete_btn = RoundedButton(
            actions_bar,
            text="Delete",
            command=self.delete_selected_snippet,
            radius=9,
            bg_color=COLORS["danger_bg"],
            hover_color=COLORS["danger_hover"],
            active_color=COLORS["danger_hover"],
            border_color=COLORS["error"],
            fg_color=COLORS["error"],
            font=(ui_font, 10, "bold"),
            width=88,
            height=34,
            parent_bg=COLORS["bg_panel"],
            disabled_bg=COLORS["bg_elevated"],
            state=tk.DISABLED,
        )
        self.delete_btn.pack(side=tk.LEFT)

        # Rounded detail viewer
        content_frame = RoundedFrame(
            right_panel.inner,
            radius=10,
            bg_color=COLORS["bg_main"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_panel"],
            padding=8,
        )
        content_frame.pack(fill=tk.BOTH, expand=True)

        self.content_scroll = MinimalScrollbar(
            content_frame.inner,
            command=self._scroll_content,
            parent_bg=COLORS["bg_main"],
            width=5,
        )
        self.content_view = tk.Text(
            content_frame.inner,
            wrap=tk.WORD,
            font=(mono_font, 10),
            bg=COLORS["bg_main"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            yscrollcommand=self.content_scroll.set,
            padx=8,
            pady=8,
        )
        self.content_scroll.pack(side=tk.RIGHT, fill=tk.Y, padx=(6, 0))
        self.content_view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.content_view.config(state=tk.DISABLED)
        for sequence in ("<Prior>", "<Next>", "<Up>", "<Down>", "<Home>", "<End>"):
            self.content_view.bind(sequence, self._on_content_key)

    def _build_footer(self) -> None:
        ui_font = FONTS["ui"]

        footer = tk.Frame(self.root, bg=COLORS["bg_main"], padx=20, pady=10)
        footer.pack(fill=tk.X, side=tk.BOTTOM)

        # Left: clickable monitoring indicator + count + flash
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
    # Search, Navigation, List Rendering & Interactions
    # ------------------------------------------------------------------

    def _get_search_query(self) -> str:
        if self._placeholder_active:
            return ""
        return self.search_var.get().strip()

    def _on_search_focus_in(self, _=None) -> None:
        self._search_box.set_colors(border_color=COLORS["accent"])
        if self._placeholder_active:
            self._placeholder_active = False
            self.search_entry.delete(0, tk.END)
            self.search_entry.config(fg=COLORS["text_primary"])

    def _on_search_focus_out(self, _=None) -> None:
        self._search_box.set_colors(border_color=COLORS["border"])
        if not self.search_var.get():
            self._placeholder_active = True
            self.search_entry.insert(0, _SEARCH_PLACEHOLDER)
            self.search_entry.config(fg=COLORS["text_muted"])

    def _focus_search(self) -> None:
        self.search_entry.focus_set()
        if not self._placeholder_active:
            self.search_entry.selection_range(0, tk.END)

    def _clear_search(self) -> None:
        if self._search_debounce_timer:
            self._search_debounce_timer.cancel()
            self._search_debounce_timer = None
        self._placeholder_active = False
        self.search_var.set("")
        if self.root.focus_get() != self.search_entry:
            self._placeholder_active = True
            self.search_entry.insert(0, _SEARCH_PLACEHOLDER)
            self.search_entry.config(fg=COLORS["text_muted"])
        self.refresh_snippets()

    def _on_search_changed(self, *_) -> None:
        val = self.search_var.get()
        if self._placeholder_active:
            if val == _SEARCH_PLACEHOLDER:
                return
            self._placeholder_active = False
            self.search_entry.config(fg=COLORS["text_primary"])
        has_text = bool(val)
        if has_text:
            if self.search_hint_lbl.winfo_manager():
                self.search_hint_lbl.pack_forget()
            if not self.clear_search_btn.winfo_manager():
                self.clear_search_btn.pack(side=tk.RIGHT)
        else:
            if self.clear_search_btn.winfo_manager():
                self.clear_search_btn.pack_forget()
            if not self.search_hint_lbl.winfo_manager():
                self.search_hint_lbl.pack(side=tk.RIGHT)

        if self._search_debounce_timer:
            self._search_debounce_timer.cancel()
        self._search_debounce_timer = threading.Timer(
            0.25, lambda: self.dispatch_to_ui(self.refresh_snippets)
        )
        self._search_debounce_timer.start()

    def _on_mousewheel(self, event) -> None:
        target = self._wheel_target(event)
        if event.num == 4:
            target.yview_scroll(-1, "units")
        elif event.num == 5:
            target.yview_scroll(1, "units")
        elif event.delta:
            units = -int(event.delta / 120)
            if units == 0:
                units = -1 if event.delta > 0 else 1
            target.yview_scroll(units, "units")
        if target is self.list_canvas:
            self._maybe_render_more_snippets()

    def _wheel_target(self, event):
        widget = getattr(event, "widget", None)
        pointer = self.root.winfo_containing(
            self.root.winfo_pointerx(), self.root.winfo_pointery()
        )
        for candidate in (widget, pointer):
            while candidate is not None:
                if candidate is self.content_view or candidate is self.content_scroll:
                    return self.content_view
                if candidate is self.list_canvas or candidate is self.list_scroll:
                    return self.list_canvas
                candidate = getattr(candidate, "master", None)
        return self.list_canvas

    def _scroll_content(self, *args) -> None:
        self.content_view.yview(*args)

    def _on_content_key(self, event):
        moves = {
            "Prior": (-1, "pages"),
            "Next": (1, "pages"),
            "Up": (-1, "units"),
            "Down": (1, "units"),
            "Home": ("moveto", 0),
            "End": ("moveto", 1),
        }
        move = moves.get(event.keysym)
        if not move:
            return None
        if move[0] == "moveto":
            self.content_view.yview_moveto(move[1])
        else:
            self.content_view.yview_scroll(*move)
        return "break"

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
        if focused == self.search_entry and self._get_search_query():
            self._clear_search()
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
            self.pause_resume_btn.config(
                text="⏸ Pause",
                display_text="⏸",
                tooltip="Pause monitoring",
            )
            self.monitoring_footer_lbl.config(
                text="● Monitoring active",
                fg=COLORS["success"],
            )
            self.show_flash_message("Monitoring resumed")
        else:
            self.pause_resume_btn.config(
                text="▶ Resume",
                display_text="▶",
                tooltip="Resume monitoring",
            )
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

    def refresh_snippets(self, auto_select_first: bool = False) -> None:
        """Fetch snippets from local SQLite on a background thread and update the list."""
        if self._is_shutting_down:
            return
        self._refresh_generation += 1
        refresh_generation = self._refresh_generation
        search_query = self._get_search_query()
        source_val = self.filter_var.get().lower()
        source_filter = source_val if source_val in ("clipboard", "manual") else None

        def worker():
            try:
                data = self._db_service.get_snippets(
                    search_query=search_query if search_query else None,
                    source_filter=source_filter,
                )
                if self._is_shutting_down or refresh_generation != self._refresh_generation:
                    return
                self.dispatch_to_ui(
                    lambda: self._apply_snippets_to_ui(data, auto_select_first)
                    if refresh_generation == self._refresh_generation
                    else None
                )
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

        self._render_generation += 1
        render_generation = self._render_generation
        self._render_next_index = 0

        # A filtered or searched result can be much shorter than the previous
        # scrollregion; return to the start so the new rows remain in the viewport.
        self.list_canvas.yview_moveto(0)

        for child in self.list_inner.winfo_children():
            child.destroy()
        self._row_widgets.clear()
        self._hovered_snippet_ids.clear()
        self._focused_snippet_id = None

        self.count_lbl.config(text=f"{len(items)} snippet{'s' if len(items) != 1 else ''}")

        if not items:
            empty_text = (
                "No matching snippets."
                if self._get_search_query() or self.filter_var.get() != "All"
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

        matched_snippet = next(
            (snippet for snippet in items if snippet["id"] == current_selected_id), None
        )

        if matched_snippet:
            self._select_snippet(matched_snippet)
        elif auto_select_first and items:
            self._select_snippet(items[0])
        elif not self.selected_snippet:
            self._clear_detail_view()

        self._render_snippet_batch(items, 0, render_generation)

    def _render_snippet_batch(
        self, items: List[Dict[str, Any]], start: int, generation: int
    ) -> None:
        """Create one page of rows, leaving the remaining history for scrolling."""
        if self._is_shutting_down or generation != self._render_generation:
            return

        stop = min(start + self._render_batch_size, len(items))
        selected_id = self.selected_snippet.get("id") if self.selected_snippet else None
        for snippet in items[start:stop]:
            self._create_snippet_row(snippet)
            if snippet["id"] == selected_id:
                self._refresh_row_style(snippet["id"])

        self._render_next_index = stop

    def _render_more_snippets(self) -> None:
        if self._render_next_index >= len(self.snippets):
            return
        self._render_snippet_batch(
            self.snippets, self._render_next_index, self._render_generation
        )

    def _maybe_render_more_snippets(self) -> None:
        if self._render_next_index >= len(self.snippets):
            return
        try:
            _first, last = self.list_canvas.yview()
        except tk.TclError:
            return
        if last >= 0.95:
            self._render_more_snippets()

    def _scroll_snippet_list(self, *args) -> None:
        self.list_canvas.yview(*args)
        self._maybe_render_more_snippets()

    def _create_snippet_row(self, snippet: Dict[str, Any]) -> None:
        ui_font = FONTS["ui"]
        s_id = snippet["id"]
        title = snippet.get("title") or "Untitled"
        source_key = (snippet.get("source") or "clipboard").lower()
        source = source_key.capitalize()
        preview = get_snippet_preview(title, snippet.get("content", ""), source_key)
        ts = format_relative_timestamp(snippet.get("created_at", ""))

        card = RoundedFrame(
            self.list_inner,
            radius=8,
            bg_color=COLORS["bg_panel"],
            border_color=COLORS["bg_panel"],
            parent_bg=COLORS["bg_panel"],
            padding=10,
            height=1,
            takefocus=1,
        )
        card.pack(fill=tk.X, pady=(0, 5))
        card.config(cursor="hand2")

        title_lbl = tk.Label(
            card.inner,
            text=title,
            font=(ui_font, 10, "bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        title_lbl.pack(fill=tk.X, pady=(0, 2))

        preview_lbl = None
        if preview:
            preview_lbl = tk.Label(
                card.inner,
                text=preview,
                font=(ui_font, 9),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_panel"],
                anchor=tk.NW,
                justify=tk.LEFT,
            )
            preview_lbl.pack(fill=tk.X, pady=(0, 4))

        meta_row = tk.Frame(card.inner, bg=COLORS["bg_panel"])
        meta_row.pack(fill=tk.X)
        source_lbl = tk.Label(
            meta_row,
            text=source,
            font=(ui_font, 8),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        )
        source_lbl.pack(side=tk.LEFT)
        timestamp_lbl = tk.Label(
            meta_row,
            text=ts,
            font=(ui_font, 8),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
            anchor=tk.E,
        )
        timestamp_lbl.pack(side=tk.RIGHT)

        labels = (title_lbl, source_lbl, timestamp_lbl, meta_row)
        if preview_lbl is not None:
            labels += (preview_lbl,)
        members = (card, card.inner) + labels
        self._row_widgets[s_id] = {
            "card": card,
            "labels": labels,
            "title_label": title_lbl,
            "preview_label": preview_lbl,
            "meta_row": meta_row,
            "timestamp_label": timestamp_lbl,
            "members": members,
            "title": title,
            "preview": preview,
            "title_font": self._row_title_font,
            "preview_font": self._row_preview_font,
            "meta_font": self._row_meta_font,
            "source": source,
            "timestamp": ts,
            "assigned_height": None,
        }

        for widget in members:
            widget.bind("<Button-1>", lambda _, s=snippet: self._select_snippet(s))
            widget.bind("<Enter>", lambda _, sid=s_id: self._on_row_hover(sid, True))
            widget.bind("<Leave>", lambda _, sid=s_id: self._on_row_hover(sid, False))
        # The inner frame can be clipped when a row starts shorter than its 10 px
        # inset. Measure from the row Canvas itself so first sizing does not depend
        # on a Configure event from an embedded window that cannot yet be mapped.
        card.bind(
            "<Configure>",
            lambda event, sid=s_id, inset=card._padding: self._layout_snippet_row(
                sid, max(1, event.width - 2 * inset)
            ),
            add="+",
        )
        card.bind("<FocusIn>", lambda _event, sid=s_id: self._on_row_focus(sid, True))
        card.bind("<FocusOut>", lambda _event, sid=s_id: self._on_row_focus(sid, False))
        card.bind("<Return>", lambda _event, s=snippet: self._select_snippet(s))
        card.bind("<space>", lambda _event, s=snippet: self._select_snippet(s))
        card.bind("<Up>", lambda _event, sid=s_id: self._focus_adjacent_snippet(sid, -1))
        card.bind("<Down>", lambda _event, sid=s_id: self._focus_adjacent_snippet(sid, 1))
        self._layout_snippet_row(s_id, max(1, card.inner.winfo_width()))

    @staticmethod
    def _truncate_to_width(text: str, font: tkfont.Font, width: int) -> str:
        if width <= 0:
            return ""
        if font.measure(text) <= width:
            return text
        suffix = "…"
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if font.measure(text[:middle].rstrip() + suffix) <= width:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + suffix

    def _wrap_preview_to_width(self, text: str, font: tkfont.Font, width: int) -> str:
        words = (text or "").split()
        if not words or width <= 0:
            return ""
        lines: List[str] = []
        current = ""
        truncated = False
        for word in words:
            candidate = f"{current} {word}".strip()
            if font.measure(candidate) <= width:
                current = candidate
                continue
            if current:
                if len(lines) == 1:
                    lines.append(current)
                    truncated = True
                    break
                lines.append(current)
                current = word
                continue
            clipped = self._truncate_to_width(word, font, width)
            lines.append(clipped)
            truncated = clipped != word
            if truncated:
                break
            current = ""

        if current and len(lines) < 2:
            lines.append(current)
        elif current:
            truncated = True

        if not lines:
            return ""
        if truncated:
            last = lines[-1]
            if not last.endswith("…"):
                last = self._truncate_to_width(last + "…", font, width)
                lines[-1] = last
        return "\n".join(lines[:2])

    def _layout_snippet_row(self, s_id: str, width: int) -> None:
        widgets = self._row_widgets.get(s_id)
        if not widgets or width < 24:
            return
        text_width = max(1, width)
        widgets["title_label"].configure(
            text=self._truncate_to_width(widgets["title"], widgets["title_font"], text_width)
        )
        source_width = widgets["meta_font"].measure(widgets["source"])
        timestamp_width = max(0, text_width - source_width - 12)
        widgets["timestamp_label"].configure(
            text=self._truncate_to_width(
                widgets["timestamp"], widgets["meta_font"], timestamp_width
            )
        )
        if widgets["preview_label"] is not None:
            widgets["preview_label"].configure(
                text=self._wrap_preview_to_width(
                    widgets["preview"], widgets["preview_font"], text_width
                ),
                wraplength=text_width,
            )
        self._fit_snippet_row(s_id)

    def _fit_snippet_row(self, s_id: str) -> None:
        widgets = self._row_widgets.get(s_id)
        if not widgets:
            return
        # Measure the actual rendered labels after Tk has applied wrapping and fonts.
        labels = [widgets["title_label"]]
        if widgets["preview_label"] is not None:
            labels.append(widgets["preview_label"])
        labels.append(widgets["meta_row"])
        spacing = 2 + (4 if widgets["preview_label"] is not None else 0)
        height = 20 + spacing + sum(label.winfo_reqheight() for label in labels)
        if height != widgets["assigned_height"]:
            widgets["assigned_height"] = height
            widgets["card"].configure(height=height)

    def _on_row_focus(self, s_id: str, focused: bool) -> None:
        if focused:
            self._focused_snippet_id = s_id
        elif self._focused_snippet_id == s_id:
            self._focused_snippet_id = None
        self._refresh_row_style(s_id)

    def _focus_adjacent_snippet(self, s_id: str, direction: int):
        ids = [snippet["id"] for snippet in self.snippets if snippet["id"] in self._row_widgets]
        try:
            next_id = ids[max(0, min(len(ids) - 1, ids.index(s_id) + direction))]
            self._row_widgets[next_id]["card"].focus_set()
        except (ValueError, IndexError):
            pass
        return "break"

    def _on_row_hover(self, s_id: str, entering: bool) -> None:
        if entering:
            self._hovered_snippet_ids.add(s_id)
            self._refresh_row_style(s_id)
        elif s_id in self._row_widgets:
            self.root.after_idle(lambda sid=s_id: self._sync_row_hover(sid))

    def _sync_row_hover(self, s_id: str) -> None:
        widgets = self._row_widgets.get(s_id)
        if not widgets:
            return
        pointer_widget = self.root.winfo_containing(
            self.root.winfo_pointerx(), self.root.winfo_pointery()
        )
        inside = False
        while pointer_widget is not None:
            if pointer_widget in widgets["members"]:
                inside = True
                break
            pointer_widget = getattr(pointer_widget, "master", None)
        if inside:
            self._hovered_snippet_ids.add(s_id)
        else:
            self._hovered_snippet_ids.discard(s_id)
        self._refresh_row_style(s_id)

    def _refresh_row_style(self, s_id: str) -> None:
        widgets = self._row_widgets.get(s_id)
        if not widgets:
            return
        selected_id = self.selected_snippet.get("id") if self.selected_snippet else None
        active = s_id == selected_id or s_id in self._hovered_snippet_ids
        bg = COLORS["bg_elevated"] if active else COLORS["bg_panel"]
        border = COLORS["text_muted"] if s_id == self._focused_snippet_id else COLORS["bg_panel"]
        widgets["card"].set_colors(bg_color=bg, border_color=border)
        for lbl in widgets["labels"]:
            lbl.configure(bg=bg)

    def _update_row_selection_styles(self, selected_id: Optional[str]) -> None:
        for s_id in self._row_widgets:
            self._refresh_row_style(s_id)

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

        self._render_generation += 1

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
