"""
Snippet creation and editing dialog for ClipDen.
Validates required fields (title, content) and returns updated data.
"""

import tkinter as tk
from typing import Callable, Optional, Tuple

from clipden.ui.styles import COLORS, FONTS
from clipden.ui.widgets import MinimalScrollbar, RoundedButton
from clipden.utils import validate_snippet


class SnippetDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        title_text: str = "New Snippet",
        initial_title: str = "",
        initial_content: str = "",
        on_save: Optional[Callable[[str, str], None]] = None,
    ):
        super().__init__(parent)
        self.transient(parent)
        self.title(title_text)
        self.geometry("720x520")
        self.minsize(520, 400)
        self.configure(bg=COLORS["bg_main"])

        self._on_save = on_save
        self._saved_data: Optional[Tuple[str, str]] = None

        self._build_ui(initial_title, initial_content)

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{max(0, px + (pw - w) // 2)}+{max(0, py + (ph - h) // 2)}")

        self.grab_set()
        self.title_entry.focus_set()

    def _build_ui(self, initial_title: str, initial_content: str) -> None:
        """Mirror the main window's detail canvas: flat surface, top action bar,
        borderless headline title and mono content area with a flush scrollbar."""
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        surface = tk.Frame(self, bg=COLORS["bg_main"], padx=28, pady=22)
        surface.pack(fill=tk.BOTH, expand=True)

        # Top bar: badge + keyboard hint (left), Cancel / Save (right)
        top_bar = tk.Frame(surface, bg=COLORS["bg_main"])
        top_bar.pack(fill=tk.X, pady=(0, 18))

        meta_left = tk.Frame(top_bar, bg=COLORS["bg_main"])
        meta_left.pack(side=tk.LEFT)
        tk.Label(
            meta_left,
            text="Snippet",
            font=(ui_font, 8, "bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_panel"],
            padx=8,
            pady=3,
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(
            meta_left,
            text="Ctrl+Enter to save · Esc to cancel",
            font=(mono_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
        ).pack(side=tk.LEFT)

        actions = tk.Frame(top_bar, bg=COLORS["bg_main"])
        actions.pack(side=tk.RIGHT)

        btn_geometry = dict(
            radius=8,
            font=(ui_font, 9, "bold"),
            icon_size=18,
            gap=8,
            padx=16,
            height=34,
            border_color=None,
            parent_bg=COLORS["bg_main"],
        )
        cancel_btn = RoundedButton(
            actions,
            text="Cancel",
            icon="close",
            command=self.destroy,
            bg_color=COLORS["bg_main"],
            hover_color=COLORS["bg_elevated"],
            active_color=COLORS["bg_highest"],
            fg_color=COLORS["text_secondary"],
            hover_fg=COLORS["text_primary"],
            **btn_geometry,
        )
        cancel_btn.pack(side=tk.LEFT, padx=(0, 8))

        save_btn = RoundedButton(
            actions,
            text="Save",
            icon="check",
            command=self._handle_save,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            fg_color=COLORS["on_accent"],
            **btn_geometry,
        )
        save_btn.pack(side=tk.LEFT)

        # Borderless headline title with a subtle underline that appears on focus
        self.title_var = tk.StringVar(value=initial_title)
        self.title_entry = tk.Entry(
            surface,
            textvariable=self.title_var,
            font=(ui_font, 18, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["on_accent"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.title_entry.pack(fill=tk.X)
        title_rule = tk.Frame(surface, bg=COLORS["bg_main"], height=1)
        title_rule.pack(fill=tk.X, pady=(4, 14))

        self._title_placeholder = "Snippet title..."
        self._title_placeholder_active = False
        if not initial_title:
            self._show_title_placeholder()

        def title_focus_in(_):
            title_rule.config(bg=COLORS["border"])

        def title_key_press(event):
            if self._title_placeholder_active and event.char and event.char.isprintable():
                self._title_placeholder_active = False
                self.title_var.set("")
                self.title_entry.config(fg=COLORS["text_primary"])

        def title_focus_out(_):
            title_rule.config(bg=COLORS["bg_main"])
            if not self.title_var.get():
                self._show_title_placeholder()

        self.title_entry.bind("<FocusIn>", title_focus_in)
        self.title_entry.bind("<KeyPress>", title_key_press)
        self.title_entry.bind("<FocusOut>", title_focus_out)

        # Mono content area on the same surface, scrollbar flush to the right edge
        content_wrap = tk.Frame(surface, bg=COLORS["bg_main"])
        content_wrap.pack(fill=tk.BOTH, expand=True)

        self.content_text = tk.Text(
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
            padx=0,
            pady=4,
            undo=True,
        )
        content_scroll = MinimalScrollbar(
            content_wrap,
            command=self.content_text.yview,
            parent_bg=COLORS["bg_main"],
            width=5,
        )
        self.content_text.configure(yscrollcommand=content_scroll.set)
        content_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.content_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._content_placeholder = "Paste or type your snippet content..."
        self._content_placeholder_active = False
        if initial_content:
            self.content_text.insert("1.0", initial_content)
        else:
            self._show_content_placeholder()

        def content_focus_in(_):
            if self._content_placeholder_active:
                self._content_placeholder_active = False
                self.content_text.delete("1.0", tk.END)
            self.content_text.config(fg=COLORS["text_primary"])

        def content_focus_out(_):
            if not self.content_text.get("1.0", tk.END).strip():
                self._show_content_placeholder()
            else:
                self.content_text.config(fg=COLORS["text_secondary"])

        self.content_text.bind("<FocusIn>", content_focus_in)
        self.content_text.bind("<FocusOut>", content_focus_out)

        # Validation message
        self.error_label = tk.Label(
            surface,
            text="",
            fg=COLORS["error"],
            bg=COLORS["bg_main"],
            font=(ui_font, 9),
            anchor=tk.W,
        )
        self.error_label.pack(fill=tk.X, pady=(8, 0))

        self.bind("<Control-Return>", lambda _: self._handle_save())
        self.bind("<Escape>", lambda _: self.destroy())

    def _show_title_placeholder(self) -> None:
        self._title_placeholder_active = True
        self.title_var.set(self._title_placeholder)
        self.title_entry.config(fg=COLORS["text_muted"])

    def _show_content_placeholder(self) -> None:
        self._content_placeholder_active = True
        self.content_text.delete("1.0", tk.END)
        self.content_text.insert("1.0", self._content_placeholder)
        self.content_text.config(fg=COLORS["text_muted"])

    def _handle_save(self) -> None:
        title = "" if self._title_placeholder_active else self.title_var.get()
        content = "" if self._content_placeholder_active else self.content_text.get("1.0", tk.END).strip()

        is_valid, err_msg = validate_snippet(title, content)
        if not is_valid:
            self.error_label.config(text=err_msg)
            return

        self.error_label.config(text="")
        self._saved_data = (title.strip(), content)

        if self._on_save:
            self._on_save(title.strip(), content)

        self.destroy()

    @property
    def result(self) -> Optional[Tuple[str, str]]:
        return self._saved_data
