"""
Snippet creation and editing dialog for ClipDen.
Validates required fields (title, content) and returns updated data.
"""

import tkinter as tk
from tkinter.scrolledtext import ScrolledText
from typing import Callable, Optional, Tuple

from clipden.ui.styles import COLORS, FONTS
from clipden.ui.widgets import RoundedButton, RoundedFrame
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
        self.geometry("560x530")
        self.minsize(460, 410)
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
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        outer = tk.Frame(self, bg=COLORS["bg_main"], padx=14, pady=14)
        outer.pack(fill=tk.BOTH, expand=True)

        card = RoundedFrame(
            outer,
            radius=12,
            bg_color=COLORS["bg_panel"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=18,
        )
        card.pack(fill=tk.BOTH, expand=True)

        # Title Label & Rounded Entry
        tk.Label(
            card.inner,
            text="Title",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 6))

        title_box = RoundedFrame(
            card.inner,
            radius=9,
            bg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_panel"],
            padding=6,
            height=36,
        )
        title_box.pack(fill=tk.X, pady=(0, 14))

        self.title_var = tk.StringVar(value=initial_title)
        self.title_entry = tk.Entry(
            title_box.inner,
            textvariable=self.title_var,
            font=(ui_font, 11),
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.title_entry.pack(fill=tk.BOTH, expand=True, padx=4)
        self.title_entry.bind(
            "<FocusIn>", lambda _: title_box.set_colors(border_color=COLORS["accent"])
        )
        self.title_entry.bind(
            "<FocusOut>", lambda _: title_box.set_colors(border_color=COLORS["border"])
        )

        # Content Label & Rounded Text Box
        tk.Label(
            card.inner,
            text="Content",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 6))

        content_box = RoundedFrame(
            card.inner,
            radius=9,
            bg_color=COLORS["bg_main"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_panel"],
            padding=6,
        )
        content_box.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        self.content_text = ScrolledText(
            content_box.inner,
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
            padx=6,
            pady=6,
        )
        self.content_text.pack(fill=tk.BOTH, expand=True)
        if initial_content:
            self.content_text.insert("1.0", initial_content)
        self.content_text.bind(
            "<FocusIn>", lambda _: content_box.set_colors(border_color=COLORS["accent"])
        )
        self.content_text.bind(
            "<FocusOut>", lambda _: content_box.set_colors(border_color=COLORS["border"])
        )

        # Error / Validation Label
        self.error_label = tk.Label(
            card.inner,
            text="",
            fg=COLORS["error"],
            bg=COLORS["bg_panel"],
            font=(ui_font, 9),
            anchor=tk.W,
        )
        self.error_label.pack(fill=tk.X, pady=(0, 10))

        # Button Bar
        btn_frame = tk.Frame(card.inner, bg=COLORS["bg_panel"])
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        save_btn = RoundedButton(
            btn_frame,
            text="Save Snippet",
            command=self._handle_save,
            radius=9,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            border_color=COLORS["accent"],
            fg_color=COLORS["text_primary"],
            font=(ui_font, 10, "bold"),
            width=124,
            height=36,
            parent_bg=COLORS["bg_panel"],
        )
        save_btn.pack(side=tk.RIGHT)

        cancel_btn = RoundedButton(
            btn_frame,
            text="Cancel",
            command=self.destroy,
            radius=9,
            width=90,
            height=36,
            parent_bg=COLORS["bg_panel"],
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(0, 8))

        self.bind("<Control-Return>", lambda _: self._handle_save())
        self.bind("<Escape>", lambda _: self.destroy())

    def _handle_save(self) -> None:
        title = self.title_var.get()
        content = self.content_text.get("1.0", tk.END).strip()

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
