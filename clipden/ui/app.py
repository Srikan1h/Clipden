"""
Main Desktop Application Window for ClipDen.
Dark-first Linux clipboard manager with local SQLite persistence.
"""

import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont
from typing import Any, Callable, Dict, List, Optional

from clipden.clipboard_monitor import ClipboardMonitor
from clipden.database import db_service
from clipden.ui.icons import get_icon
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
            icon="delete",
            command=self._confirm,
            radius=8,
            bg_color=COLORS["danger_bg"],
            hover_color=COLORS["danger_hover"],
            active_color=COLORS["danger_hover"],
            border_color=None,
            fg_color=COLORS["on_danger"],
            font=(ui_font, 9, "bold"),
            padx=16,
            height=34,
            parent_bg=COLORS["bg_panel"],
        )
        delete_btn.pack(side=tk.RIGHT)

        cancel_btn = RoundedButton(
            btn_frame,
            text="Cancel",
            command=self.destroy,
            radius=8,
            bg_color=COLORS["bg_panel"],
            hover_color=COLORS["bg_elevated"],
            active_color=COLORS["bg_highest"],
            border_color=None,
            fg_color=COLORS["text_secondary"],
            hover_fg=COLORS["text_primary"],
            font=(ui_font, 9, "bold"),
            padx=16,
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
    def __init__(
        self,
        root: tk.Tk,
        database=None,
        clipboard_reader: Optional[Callable[[], Optional[str]]] = None,
    ):
        self.root = root
        self.root.title("clipden")
        self.root.geometry("1040x700")
        self.root.minsize(780, 500)
        self.root.configure(bg=COLORS["bg_main"])

        app_root = getattr(
            sys,
            "_MEIPASS",
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
        )
        window_icon_path = os.path.join(app_root, "assets", "clipden.png")
        if os.path.isfile(window_icon_path):
            self._window_icon = tk.PhotoImage(file=window_icon_path)
            self.root.iconphoto(True, self._window_icon)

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
        self._refresh_generation = 0
        self._render_generation = 0
        self._render_batch_size = 8
        self._render_next_index = 0
        self._rendered_height = 10
        self._empty_message: Optional[str] = None
        self._last_list_canvas_size: Optional[tuple] = None

        # Clipboard Monitor
        self.monitor = ClipboardMonitor(
            on_snippet_saved=self._on_snippet_captured_callback,
            on_status_change=self._on_monitor_status_change_callback,
        )
        self.monitor.set_db_service(self._db_service)
        if clipboard_reader is not None:
            self.monitor.set_clipboard_reader(clipboard_reader)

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
        self.root.bind("<FocusIn>", self._on_main_window_focus, add="+")

        # Verify local SQLite storage before loading snippets and starting monitor
        db_ok, db_msg = self._db_service.test_connection()
        if db_ok:
            self.refresh_snippets()
            self.monitor.start()
        else:
            self._set_status("Storage unavailable", COLORS["error"])
            messagebox.showerror(
                "Storage Error",
                f"ClipDen could not initialize local storage:\n\n{db_msg}",
                parent=self.root,
            )

    def _schedule_ui_queue_processor(self) -> None:
        """Process background notifications on Tk's thread without blocking on clipboard I/O."""
        while not self.ui_queue.empty():
            try:
                task = self.ui_queue.get_nowait()
                task()
            except Exception as e:
                print(f"[ClipDen] UI dispatch error: {e}")

        if not self._is_shutting_down:
            self._ui_queue_after_id = self.root.after(100, self._schedule_ui_queue_processor)

    def dispatch_to_ui(self, func: Callable[[], None]) -> None:
        """Enqueue a callable to be executed safely on the Tkinter main thread."""
        self.ui_queue.put(func)

    # ------------------------------------------------------------------
    # Layout Builders
    # ------------------------------------------------------------------

    def _build_header(self) -> None:
        """Header is integrated into the left sidebar in the Stitch 2-column layout."""
        pass

    def _set_filter(self, filter_value: str) -> None:
        """Update the active segmented filter tab and refresh the snippet list."""
        self.filter_var.set(filter_value)
        ui_font = FONTS["ui"]
        for val, btn in getattr(self, "_filter_tab_btns", {}).items():
            is_active = val == filter_value
            btn._bg_color = COLORS["bg_elevated"] if is_active else COLORS["bg_main"]
            btn._fg_color = COLORS["text_primary"] if is_active else COLORS["text_muted"]
            btn._font = (ui_font, 9, "bold" if is_active else "normal")
            btn._redraw()
        self.refresh_snippets()

    def _build_main_panes(self) -> None:
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]
        wordmark_font = FONTS["wordmark"]

        shell = tk.Frame(self.root, bg=COLORS["bg_main"])
        shell.pack(fill=tk.BOTH, expand=True)

        # ── Left Sidebar (320px tonal plane) ──
        sidebar = tk.Frame(shell, bg=COLORS["bg_panel"], width=320)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, expand=False)
        sidebar.pack_propagate(False)

        sidebar_inner = tk.Frame(sidebar, bg=COLORS["bg_panel"])
        sidebar_inner.pack(fill=tk.BOTH, expand=True, padx=16, pady=(16, 8))

        # Compact App Header: wordmark + New + Settings
        sb_header = tk.Frame(sidebar_inner, bg=COLORS["bg_panel"])
        sb_header.pack(fill=tk.X, pady=(0, 14))

        wordmark = tk.Label(
            sb_header,
            text="clipden",
            font=(wordmark_font, 18),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_panel"],
        )
        wordmark.pack(side=tk.LEFT)

        sb_actions = tk.Frame(sb_header, bg=COLORS["bg_panel"])
        sb_actions.pack(side=tk.RIGHT)

        new_btn = RoundedButton(
            sb_actions,
            text="New",
            icon="add",
            icon_size=18,
            command=self.open_new_snippet_dialog,
            radius=8,
            bg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_highest"],
            active_color=COLORS["bg_highest"],
            border_color=COLORS["bg_elevated"],
            fg_color=COLORS["text_primary"],
            font=(ui_font, 9, "bold"),
            padx=12,
            gap=4,
            height=30,
            parent_bg=COLORS["bg_panel"],
        )
        new_btn.pack(side=tk.LEFT, padx=(0, 4))

        self.settings_btn = RoundedButton(
            sb_actions,
            text="Settings",
            display_text="",
            icon="settings",
            icon_size=20,
            command=self.open_settings_dialog,
            radius=8,
            bg_color=COLORS["bg_panel"],
            hover_color=COLORS["bg_elevated"],
            active_color=COLORS["bg_highest"],
            border_color=COLORS["bg_panel"],
            fg_color=COLORS["text_secondary"],
            hover_fg=COLORS["text_primary"],
            width=30,
            height=30,
            parent_bg=COLORS["bg_panel"],
            tooltip="Settings",
        )
        self.settings_btn.pack(side=tk.LEFT)

        # Search Input
        self._search_box = RoundedFrame(
            sidebar_inner,
            radius=8,
            bg_color=COLORS["bg_main"],
            border_color=COLORS["bg_main"],
            parent_bg=COLORS["bg_panel"],
            padding=8,
            height=40,
        )
        self._search_box.pack(fill=tk.X, pady=(0, 10))

        self._search_icon = tk.Label(
            self._search_box.inner,
            image=get_icon(self.root, "search", 18, COLORS["text_muted"], COLORS["bg_main"]),
            bg=COLORS["bg_main"],
            padx=4,
        )
        self._search_icon.pack(side=tk.LEFT)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search_changed)

        self.search_entry = tk.Entry(
            self._search_box.inner,
            textvariable=self.search_var,
            font=(ui_font, 9),
            bg=COLORS["bg_main"],
            fg=COLORS["text_muted"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["on_accent"],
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
            text="Ctrl+K",
            font=(mono_font, 8),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_elevated"],
            padx=5,
            pady=1,
        )
        self.search_hint_lbl.pack(side=tk.RIGHT)

        close_icon = get_icon(self.root, "close", 16, COLORS["text_muted"], COLORS["bg_main"])
        close_icon_hover = get_icon(self.root, "close", 16, COLORS["text_primary"], COLORS["bg_main"])
        self.clear_search_btn = tk.Label(
            self._search_box.inner,
            image=close_icon,
            bg=COLORS["bg_main"],
            cursor="hand2",
            padx=4,
        )
        self.clear_search_btn.bind("<Button-1>", lambda _: self._clear_search())
        self.clear_search_btn.bind("<Enter>", lambda _: self.clear_search_btn.config(image=close_icon_hover))
        self.clear_search_btn.bind("<Leave>", lambda _: self.clear_search_btn.config(image=close_icon))

        # Segmented Filter Tabs (All | Clipboard | Snippets)
        self.filter_var = tk.StringVar(value="All")
        tabs_box = RoundedFrame(
            sidebar_inner,
            radius=8,
            bg_color=COLORS["bg_main"],
            border_color=COLORS["bg_main"],
            parent_bg=COLORS["bg_panel"],
            padding=3,
            height=34,
        )
        tabs_box.pack(fill=tk.X, pady=(0, 10))
        for col in range(3):
            tabs_box.inner.columnconfigure(col, weight=1)

        self._filter_tab_btns: Dict[str, RoundedButton] = {}
        for col, (label, val) in enumerate([("All", "All"), ("Clipboard", "Clipboard"), ("Snippets", "Manual")]):
            is_active = val == "All"
            tab_btn = RoundedButton(
                tabs_box.inner,
                text=label,
                command=lambda v=val: self._set_filter(v),
                radius=6,
                bg_color=COLORS["bg_elevated"] if is_active else COLORS["bg_main"],
                hover_color=COLORS["bg_elevated"],
                active_color=COLORS["bg_highest"],
                border_color=None,
                fg_color=COLORS["text_primary"] if is_active else COLORS["text_muted"],
                hover_fg=COLORS["text_primary"],
                font=(ui_font, 9, "bold" if is_active else "normal"),
                width=90,
                height=28,
                parent_bg=COLORS["bg_main"],
            )
            tab_btn.grid(row=0, column=col, sticky="ew", padx=1)
            self._filter_tab_btns[val] = tab_btn

        # Scrollable snippet list
        list_container = tk.Frame(sidebar_inner, bg=COLORS["bg_panel"])
        list_container.pack(fill=tk.BOTH, expand=True)

        self.list_canvas = tk.Canvas(
            list_container,
            bg=COLORS["bg_panel"],
            highlightthickness=0,
            bd=0,
            takefocus=1,
        )
        self.list_scroll = MinimalScrollbar(
            list_container,
            command=self._scroll_snippet_list,
            parent_bg=COLORS["bg_panel"],
            width=5,
        )
        self.list_canvas.configure(yscrollcommand=self.list_scroll.set)

        self.list_scroll.pack(side=tk.RIGHT, fill=tk.Y, padx=0)
        self.list_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.list_canvas.bind("<Configure>", self._on_list_canvas_configure)
        self.list_canvas.bind("<Button-1>", self._on_list_canvas_click)
        self.list_canvas.bind("<Motion>", self._on_list_canvas_motion)
        self.list_canvas.bind("<Leave>", self._on_list_canvas_leave)
        self.list_canvas.bind("<Up>", lambda event: self._focus_adjacent_snippet(self._focused_snippet_id, -1))
        self.list_canvas.bind("<Down>", lambda event: self._focus_adjacent_snippet(self._focused_snippet_id, 1))
        self.list_canvas.bind("<Return>", self._select_focused_snippet)
        self.list_canvas.bind("<space>", self._select_focused_snippet)
        self.list_canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.list_canvas.bind_all("<Button-5>", self._on_mousewheel)
        self.list_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Minimal Monitoring Status Footer in Sidebar
        sb_footer = tk.Frame(sidebar_inner, bg=COLORS["bg_panel"], pady=6)
        sb_footer.pack(fill=tk.X)

        self.status_dot_lbl = tk.Label(
            sb_footer,
            image=get_icon(self.root, "circle_filled", 10, COLORS["success"], COLORS["bg_panel"]),
            bg=COLORS["bg_panel"],
            cursor="hand2",
        )
        self.status_dot_lbl.pack(side=tk.LEFT, padx=(0, 6))
        self.status_dot_lbl.bind("<Button-1>", lambda _: self._toggle_monitoring())

        self.monitoring_footer_lbl = tk.Label(
            sb_footer,
            text="Monitoring active",
            font=(ui_font, 9),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_panel"],
            cursor="hand2",
        )
        self.monitoring_footer_lbl.pack(side=tk.LEFT)
        self.monitoring_footer_lbl.bind("<Button-1>", lambda _: self._toggle_monitoring())

        self.count_lbl = tk.Label(
            sb_footer,
            text="0",
            font=(mono_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
        )
        self.count_lbl.pack(side=tk.LEFT, padx=(8, 0))

        self.pause_resume_btn = RoundedButton(
            sb_footer,
            text="Pause",
            display_text="",
            icon="pause",
            icon_size=18,
            command=self._toggle_monitoring,
            radius=6,
            bg_color=COLORS["bg_panel"],
            hover_color=COLORS["bg_elevated"],
            active_color=COLORS["bg_highest"],
            border_color=COLORS["bg_panel"],
            fg_color=COLORS["text_secondary"],
            hover_fg=COLORS["text_primary"],
            width=28,
            height=28,
            parent_bg=COLORS["bg_panel"],
            tooltip="Pause monitoring",
            tooltip_position="above",
        )
        self.pause_resume_btn.pack(side=tk.RIGHT)

        # ── Right Canvas: Open, borderless reading & inline editing surface ──
        right_canvas = tk.Frame(shell, bg=COLORS["bg_main"], padx=36, pady=28)
        right_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top Metadata & Inline Actions
        top_bar = tk.Frame(right_canvas, bg=COLORS["bg_main"])
        top_bar.pack(fill=tk.X, pady=(0, 20))

        meta_left = tk.Frame(top_bar, bg=COLORS["bg_main"])
        meta_left.pack(side=tk.LEFT)

        self.detail_badge = tk.Label(
            meta_left,
            text="Snippet",
            font=(ui_font, 8, "bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_panel"],
            padx=8,
            pady=3,
        )
        self.detail_badge.pack(side=tk.LEFT, padx=(0, 10))

        self.detail_meta = tk.Label(
            meta_left,
            text="",
            font=(mono_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
        )
        self.detail_meta.pack(side=tk.LEFT)

        actions_right = tk.Frame(top_bar, bg=COLORS["bg_main"])
        actions_right.pack(side=tk.RIGHT)

        # Copy & Delete share identical geometry (padx/height/gap/icon size);
        # hover only changes colours, never size or padding.
        action_btn_geometry = dict(
            radius=8,
            font=(ui_font, 9, "bold"),
            icon_size=18,
            gap=8,
            padx=16,
            height=34,
            border_color=None,
            parent_bg=COLORS["bg_main"],
            disabled_bg=COLORS["bg_elevated"],
            state=tk.DISABLED,
        )

        self.copy_btn = RoundedButton(
            actions_right,
            text="Copy",
            icon="content_copy",
            command=self.copy_selected_to_clipboard,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            fg_color=COLORS["on_accent"],
            **action_btn_geometry,
        )
        self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))

        # Hidden compatibility button for tests (UI uses inline editing)
        self.edit_btn = RoundedButton(
            actions_right,
            text="Edit",
            command=self.edit_selected_snippet,
            radius=8,
            width=76,
            height=32,
            parent_bg=COLORS["bg_main"],
            disabled_bg=COLORS["bg_elevated"],
            state=tk.DISABLED,
        )

        self.delete_btn = RoundedButton(
            actions_right,
            text="Delete",
            icon="delete",
            command=self.delete_selected_snippet,
            bg_color=COLORS["bg_main"],
            hover_color=COLORS["danger_bg"],
            active_color=COLORS["danger_hover"],
            fg_color=COLORS["error"],
            hover_fg=COLORS["on_danger"],
            **action_btn_geometry,
        )
        self.delete_btn.pack(side=tk.LEFT)

        # Inline Editable Title (borderless on surface)
        self.detail_title_var = tk.StringVar(value="Select a snippet")

        class _InlineTitleEntry(tk.Entry):
            def cget(self, key):
                if key == "text":
                    return self.get()
                return super().cget(key)

        self.detail_title_entry = _InlineTitleEntry(
            right_canvas,
            textvariable=self.detail_title_var,
            font=(ui_font, 18, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_primary"],
            disabledbackground=COLORS["bg_main"],
            disabledforeground=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["on_accent"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            state=tk.DISABLED,
        )
        self.detail_title_entry.pack(fill=tk.X, pady=(0, 6))
        self.detail_title = self.detail_title_entry
        self.detail_title_entry.bind("<FocusOut>", lambda _: self._save_inline_edits())
        self.detail_title_entry.bind("<Return>", lambda _: self._save_inline_edits())

        self.empty_hint_lbl = tk.Label(
            right_canvas,
            text="Choose an item from the list to view, copy, or edit.",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
            anchor=tk.W,
        )
        self.empty_hint_lbl.pack(fill=tk.X, pady=(0, 14))

        # Inline Editable Content (borderless on surface)
        content_wrap = tk.Frame(right_canvas, bg=COLORS["bg_main"])
        content_wrap.pack(fill=tk.BOTH, expand=True)

        self.content_scroll = MinimalScrollbar(
            content_wrap,
            command=self._scroll_content,
            parent_bg=COLORS["bg_main"],
            width=5,
        )
        self.content_view = tk.Text(
            content_wrap,
            wrap=tk.WORD,
            font=(mono_font, 10),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["on_accent"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            yscrollcommand=self.content_scroll.set,
            padx=0,
            pady=4,
        )
        self.content_scroll.pack(side=tk.RIGHT, fill=tk.Y, padx=0)
        self.content_view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.content_view.config(state=tk.DISABLED)
        self.content_view.bind("<FocusOut>", lambda _: self._save_inline_edits())
        for sequence in ("<Prior>", "<Next>", "<Up>", "<Down>", "<Home>", "<End>"):
            self.content_view.bind(sequence, self._on_content_key)

        # Flash status message (without brand footer)
        self.flash_msg_lbl = tk.Label(
            right_canvas,
            text="",
            font=(ui_font, 9, "bold"),
            fg=COLORS["accent"],
            bg=COLORS["bg_main"],
            anchor=tk.W,
        )
        self.flash_msg_lbl.pack(fill=tk.X, pady=(8, 0))

    def _build_footer(self) -> None:
        """Footer is integrated into the sidebar and right canvas in the Stitch 2-column layout."""
        pass

    # ------------------------------------------------------------------
    # Search, Navigation, List Rendering & Interactions
    # ------------------------------------------------------------------

    def _get_search_query(self) -> str:
        if self._placeholder_active:
            return ""
        return self.search_var.get().strip()

    def _on_search_focus_in(self, _=None) -> None:
        if self._placeholder_active:
            self._placeholder_active = False
            self.search_entry.delete(0, tk.END)
            self.search_entry.config(fg=COLORS["text_primary"])

    def _on_search_focus_out(self, _=None) -> None:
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

    def _set_status(self, text: str, dot_color: str) -> None:
        """Update the sidebar footer status text and its Material circle indicator."""
        self.monitoring_footer_lbl.config(text=text)
        self.status_dot_lbl.config(
            image=get_icon(self.root, "circle_filled", 10, dot_color, COLORS["bg_panel"])
        )

    def _update_monitoring_ui(self, is_active: bool) -> None:
        if is_active:
            self.pause_resume_btn.config(
                text="Pause",
                icon="pause",
                tooltip="Pause monitoring",
            )
            self._set_status("Monitoring active", COLORS["success"])
            self.show_flash_message("Monitoring resumed")
        else:
            if self.monitor.monitoring_error:
                self.pause_resume_btn.config(
                    text="Import",
                    icon="content_copy",
                    tooltip="Import current clipboard text",
                    command=self._import_clipboard_from_window,
                )
                self._set_status("Capture on return", COLORS["text_secondary"])
                self.show_flash_message(
                    "Return to ClipDen after copying to import clipboard text",
                    duration_ms=6000,
                )
                return

            self.pause_resume_btn.config(
                text="Resume",
                icon="play_arrow",
                tooltip="Resume monitoring",
            )
            self._set_status("Monitoring paused", COLORS["text_muted"])
            self.show_flash_message("Monitoring paused")

    def _on_monitor_status_change_callback(self, is_active: bool) -> None:
        self.dispatch_to_ui(lambda: self._update_monitoring_ui(is_active))

    def _on_main_window_focus(self, event=None) -> None:
        """Import the current text clipboard when GNOME returns focus to ClipDen."""
        if self.monitor.monitoring_error and event.widget.winfo_toplevel() == self.root:
            self.root.after_idle(self._import_clipboard_from_window)

    def _import_clipboard_from_window(self) -> None:
        """Read clipboard through Tk while this window is focused, without wl-paste polling."""
        try:
            content = self.root.clipboard_get()
        except tk.TclError:
            return
        if content:
            self.monitor._handle_new_clipboard_text(content, allow_when_paused=True)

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
        current_selected_id = self.selected_snippet.get("id") if self.selected_snippet else None

        self._render_generation += 1
        render_generation = self._render_generation
        self._render_next_index = 0

        # A filtered or searched result can be much shorter than the previous
        # scrollregion; return to the start so the new rows remain in the viewport.
        self.list_canvas.yview_moveto(0)
        self.list_canvas.delete("snippet_row", "list_message")
        self._row_widgets.clear()
        self._hovered_snippet_ids.clear()
        self._focused_snippet_id = None
        self._rendered_height = 10
        self._empty_message = None
        self.list_canvas.configure(scrollregion=(0, 0, max(1, self.list_canvas.winfo_width()), 1))

        self.count_lbl.config(text=f"{len(items)} snippet{'s' if len(items) != 1 else ''}")

        if not items:
            empty_text = (
                "No matching snippets."
                if self._get_search_query() or self.filter_var.get() != "All"
                else "No snippets yet.\nCopy text or click + New Snippet."
            )
            self._empty_message = empty_text
            self._draw_empty_message()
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
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all") or (0, 0, 1, 1))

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

    def _on_list_canvas_configure(self, event) -> None:
        size = (max(1, event.width), max(1, event.height))
        if size == self._last_list_canvas_size:
            return
        previous_size = self._last_list_canvas_size
        self._last_list_canvas_size = size
        if self._empty_message is not None:
            self._draw_empty_message()
        elif self._row_widgets and (
            previous_size is None or size[0] != previous_size[0]
        ):
            visible_count = len(self._row_widgets)
            scroll_position = self.list_canvas.yview()[0]
            self.list_canvas.delete("snippet_row")
            self._row_widgets.clear()
            self._rendered_height = 10
            for snippet in self.snippets[:visible_count]:
                self._create_snippet_row(snippet)
                if snippet["id"] == (self.selected_snippet or {}).get("id"):
                    self._refresh_row_style(snippet["id"])
            self._render_next_index = visible_count
            self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all") or (0, 0, 1, 1))
            self.list_canvas.yview_moveto(scroll_position)

    def _draw_empty_message(self) -> None:
        if self._empty_message is None:
            return
        width = max(1, self.list_canvas.winfo_width())
        height = max(1, self.list_canvas.winfo_height())
        self.list_canvas.delete("list_message")
        self.list_canvas.create_text(
            width // 2,
            max(30, height // 2),
            text=self._empty_message,
            width=max(1, width - 32),
            font=(FONTS["ui"], 10),
            fill=COLORS["text_muted"],
            justify=tk.CENTER,
            tags=("list_message",),
        )
        self.list_canvas.configure(scrollregion=(0, 0, width, height))

    def _create_snippet_row(self, snippet: Dict[str, Any]) -> None:
        s_id = snippet["id"]
        title = snippet.get("title") or "Untitled"
        source_key = (snippet.get("source") or "clipboard").lower()
        source = source_key.capitalize()
        preview = get_snippet_preview(title, snippet.get("content", ""), source_key)
        ts = format_relative_timestamp(snippet.get("created_at", ""))
        width = self.list_canvas.winfo_width()
        if width <= 1:
            width = self.list_canvas.winfo_reqwidth()
        width = max(240, width)
        card_left = 8
        card_right = width - 8
        text_left = card_left + 10
        text_width = max(80, card_right - text_left - 10)
        title_text = self._truncate_to_width(title, self._row_title_font, text_width)
        preview_text = self._wrap_preview_to_width(preview, self._row_preview_font, text_width)
        title_height = self._row_title_font.metrics("linespace")
        preview_height = (
            self._row_preview_font.metrics("linespace") * len(preview_text.splitlines())
            if preview_text
            else 0
        )
        meta_height = self._row_meta_font.metrics("linespace")
        top_padding, bottom_padding = 10, 10
        meta_gap = 4 if preview_text else 2
        row_height = (
            top_padding
            + title_height
            + (2 if preview_text else 4)
            + preview_height
            + meta_gap
            + meta_height
            + bottom_padding
        )
        row_top = self._rendered_height
        row_bottom = row_top + row_height
        row_tag = f"snippet:{s_id}"
        card_id = self.list_canvas.create_polygon(
            self._rounded_rect_points(card_left, row_top, card_right, row_bottom, 8),
            smooth=True,
            fill=COLORS["bg_panel"],
            outline=COLORS["bg_panel"],
            width=1,
            tags=("snippet_row", row_tag),
        )
        title_id = self.list_canvas.create_text(
            text_left,
            row_top + top_padding,
            text=title_text,
            font=self._row_title_font,
            fill=COLORS["text_primary"],
            anchor=tk.NW,
            tags=("snippet_row", row_tag),
        )
        preview_id = None
        preview_top = row_top + top_padding + title_height + 2
        if preview_text:
            preview_id = self.list_canvas.create_text(
                text_left,
                preview_top,
                text=preview_text,
                font=self._row_preview_font,
                fill=COLORS["text_secondary"],
                anchor=tk.NW,
                justify=tk.LEFT,
                tags=("snippet_row", row_tag),
            )
        meta_top = row_bottom - bottom_padding - meta_height
        source_width = self._row_meta_font.measure(source)
        timestamp_text = self._truncate_to_width(
            ts, self._row_meta_font, max(0, text_width - source_width - 12)
        )
        source_id = self.list_canvas.create_text(
            text_left,
            meta_top,
            text=source,
            font=self._row_meta_font,
            fill=COLORS["text_muted"],
            anchor=tk.NW,
            tags=("snippet_row", row_tag),
        )
        timestamp_id = self.list_canvas.create_text(
            card_right - 10,
            meta_top,
            text=timestamp_text,
            font=self._row_meta_font,
            fill=COLORS["text_muted"],
            anchor=tk.NE,
            tags=("snippet_row", row_tag),
        )
        self._row_widgets[s_id] = {
            "card": card_id,
            "labels": tuple(
                item for item in (title_id, preview_id, source_id, timestamp_id)
                if item is not None
            ),
            "title_label": title_id,
            "preview_label": preview_id,
            "meta_row": None,
            "timestamp_label": timestamp_id,
            "members": (card_id, title_id, preview_id, source_id, timestamp_id),
            "title": title,
            "preview": preview_text,
            "title_font": self._row_title_font,
            "preview_font": self._row_preview_font,
            "meta_font": self._row_meta_font,
            "source": source,
            "timestamp": timestamp_text,
            "assigned_height": row_height,
            "bounds": (card_left, row_top, card_right, row_bottom),
        }
        self._rendered_height = row_bottom + 5

    @staticmethod
    def _rounded_rect_points(
        x1: float, y1: float, x2: float, y2: float, radius: float
    ) -> List[float]:
        radius = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
        return [
            x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
            x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
            x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
        ]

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

    def _on_row_focus(self, s_id: str, focused: bool) -> None:
        if focused:
            self._focused_snippet_id = s_id
        elif self._focused_snippet_id == s_id:
            self._focused_snippet_id = None
        self._refresh_row_style(s_id)

    def _focus_adjacent_snippet(self, s_id: Optional[str], direction: int):
        ids = [snippet["id"] for snippet in self.snippets if snippet["id"] in self._row_widgets]
        try:
            current = ids.index(s_id) if s_id in ids else (0 if direction > 0 else len(ids) - 1)
            if direction > 0 and current >= len(ids) - 1 and self._render_next_index < len(self.snippets):
                self._render_more_snippets()
                ids = [
                    snippet["id"] for snippet in self.snippets
                    if snippet["id"] in self._row_widgets
                ]
            next_id = ids[max(0, min(len(ids) - 1, current + direction))]
            self._focused_snippet_id = next_id
            self.list_canvas.focus_set()
            snippet = next(item for item in self.snippets if item["id"] == next_id)
            self._select_snippet(snippet)
            self._scroll_row_into_view(next_id)
        except (ValueError, IndexError):
            pass
        return "break"

    def _select_focused_snippet(self, _event=None):
        s_id = self._focused_snippet_id
        if s_id is None and self.selected_snippet:
            s_id = self.selected_snippet.get("id")
        snippet = next((item for item in self.snippets if item["id"] == s_id), None)
        if snippet:
            self._select_snippet(snippet)
        return "break"

    def _scroll_row_into_view(self, s_id: str) -> None:
        row = self._row_widgets.get(s_id)
        if not row:
            return
        _x1, y1, _x2, y2 = row["bounds"]
        height = max(1, self.list_canvas.winfo_height())
        first, last = self.list_canvas.yview()
        top, bottom = first * self._rendered_height, last * self._rendered_height
        if y1 < top:
            self.list_canvas.yview_moveto(y1 / self._rendered_height)
        elif y2 > bottom:
            self.list_canvas.yview_moveto(max(0, (y2 - height) / self._rendered_height))

    def _row_id_at(self, x: int, y: int) -> Optional[str]:
        for item_id in reversed(self.list_canvas.find_overlapping(x, y, x, y)):
            for tag in self.list_canvas.gettags(item_id):
                if tag.startswith("snippet:"):
                    return tag.removeprefix("snippet:")
        return None

    def _on_list_canvas_click(self, event) -> None:
        s_id = self._row_id_at(event.x, event.y)
        if s_id is None:
            return
        snippet = next((item for item in self.snippets if item["id"] == s_id), None)
        if snippet:
            self._focused_snippet_id = s_id
            self.list_canvas.focus_set()
            self._select_snippet(snippet)

    def _on_list_canvas_motion(self, event) -> None:
        s_id = self._row_id_at(event.x, event.y)
        if s_id == getattr(self, "_canvas_hovered_id", None):
            return
        previous = getattr(self, "_canvas_hovered_id", None)
        self._canvas_hovered_id = s_id
        if previous:
            self._on_row_hover(previous, False)
        if s_id:
            self._on_row_hover(s_id, True)
        self.list_canvas.configure(cursor="hand2" if s_id else "arrow")

    def _on_list_canvas_leave(self, _event=None) -> None:
        previous = getattr(self, "_canvas_hovered_id", None)
        self._canvas_hovered_id = None
        if previous:
            self._hovered_snippet_ids.discard(previous)
            self._refresh_row_style(previous)

    def _on_row_hover(self, s_id: str, entering: bool) -> None:
        if entering:
            self._hovered_snippet_ids.add(s_id)
            self._refresh_row_style(s_id)
        elif s_id in self._row_widgets:
            self._hovered_snippet_ids.discard(s_id)
            self._refresh_row_style(s_id)

    def _sync_row_hover(self, s_id: str) -> None:
        if self._canvas_hovered_id == s_id:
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
        # No outline on click/focus: the border always matches the row fill.
        self.list_canvas.itemconfigure(widgets["card"], fill=bg, outline=bg)

    def _update_row_selection_styles(self, selected_id: Optional[str]) -> None:
        for s_id in self._row_widgets:
            self._refresh_row_style(s_id)

    def _select_snippet(self, snippet: Dict[str, Any]) -> None:
        self.selected_snippet = snippet
        self._update_row_selection_styles(snippet.get("id"))
        self._populate_detail_view(snippet)

    def _populate_detail_view(self, snippet: Dict[str, Any]) -> None:
        self.detail_title_entry.config(state=tk.NORMAL)
        self.detail_title_var.set(snippet.get("title", "Untitled Snippet"))

        source_raw = (snippet.get("source") or "clipboard").lower()
        badge_text = "Snippet" if source_raw == "manual" else "Clipboard"
        self.detail_badge.config(text=badge_text)

        rel_time = format_relative_timestamp(snippet.get("updated_at") or snippet.get("created_at", ""))
        char_count = len(snippet.get("content", ""))
        self.detail_meta.config(text=f"{rel_time} · {char_count} chars")

        self.content_view.config(state=tk.NORMAL)
        self.content_view.delete("1.0", tk.END)
        self.content_view.insert("1.0", snippet.get("content", ""))

        self.empty_hint_lbl.pack_forget()
        self.copy_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.delete_btn.pack(side=tk.LEFT)
        self.copy_btn.config(state=tk.NORMAL)
        self.edit_btn.config(state=tk.NORMAL)
        self.delete_btn.config(state=tk.NORMAL)

    def _clear_detail_view(self) -> None:
        self.selected_snippet = None
        self.detail_title_var.set("Select a snippet")
        self.detail_title_entry.config(state=tk.DISABLED)
        self.detail_badge.config(text="Snippet")
        self.detail_meta.config(text="")
        self.empty_hint_lbl.pack(fill=tk.X, pady=(0, 14), after=self.detail_title_entry)
        self.content_view.config(state=tk.NORMAL)
        self.content_view.delete("1.0", tk.END)
        self.content_view.config(state=tk.DISABLED)

        self.copy_btn.pack_forget()
        self.delete_btn.pack_forget()
        self.copy_btn.config(state=tk.DISABLED)
        self.edit_btn.config(state=tk.DISABLED)
        self.delete_btn.config(state=tk.DISABLED)

    def _save_inline_edits(self) -> None:
        """Persist inline edits made to the selected snippet's title or content."""
        if not self.selected_snippet:
            return
        snippet_id = self.selected_snippet.get("id")
        if snippet_id is None:
            return

        new_title = self.detail_title_var.get().strip() or "Untitled Snippet"
        new_content = self.content_view.get("1.0", "end-1c")
        if (
            new_title == self.selected_snippet.get("title", "")
            and new_content == self.selected_snippet.get("content", "")
        ):
            return

        try:
            self._db_service.update_snippet(snippet_id, title=new_title, content=new_content)
            self.selected_snippet["title"] = new_title
            self.selected_snippet["content"] = new_content
            self.refresh_snippets()
        except Exception as e:
            print(f"[ClipDen] Inline save error: {e}")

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
