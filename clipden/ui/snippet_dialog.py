"""
Snippet creation and editing dialog for ClipDen.
Validates required fields (title, content) and returns updated data.
"""

import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from typing import Callable, Optional, Tuple

from clipden.ui.styles import COLORS, FONTS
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
        self.geometry("560x520")
        self.minsize(460, 400)
        self.configure(bg=COLORS["bg_main"])

        self._on_save = on_save
        self._saved_data: Optional[Tuple[str, str]] = None

        self._build_ui(initial_title, initial_content)

        # Center dialog relative to parent
        self.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        w = self.winfo_width()
        h = self.winfo_height()
        x = max(0, px + (pw - w) // 2)
        y = max(0, py + (ph - h) // 2)
        self.geometry(f"+{x}+{y}")

        self.grab_set()
        self.title_entry.focus_set()

    def _build_ui(self, initial_title: str, initial_content: str) -> None:
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        main_frame = ttk.Frame(self, padding=20, style="Main.TFrame")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Title Label & Entry
        title_lbl = tk.Label(
            main_frame,
            text="Title",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        )
        title_lbl.pack(fill=tk.X, pady=(0, 6))

        self.title_var = tk.StringVar(value=initial_title)
        self.title_entry = ttk.Entry(
            main_frame,
            textvariable=self.title_var,
            style="Dark.TEntry",
            font=(ui_font, 11),
        )
        self.title_entry.pack(fill=tk.X, pady=(0, 14))

        # Content Label & Text Box
        content_lbl = tk.Label(
            main_frame,
            text="Content",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        )
        content_lbl.pack(fill=tk.X, pady=(0, 6))

        self.content_text = ScrolledText(
            main_frame,
            wrap=tk.WORD,
            font=(mono_font, 10),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["text_primary"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
            padx=10,
            pady=10,
        )
        self.content_text.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        if initial_content:
            self.content_text.insert("1.0", initial_content)

        # Error / Validation Label
        self.error_label = tk.Label(
            main_frame,
            text="",
            fg=COLORS["error"],
            bg=COLORS["bg_main"],
            font=(ui_font, 9),
            anchor=tk.W,
        )
        self.error_label.pack(fill=tk.X, pady=(0, 10))

        # Button Bar
        btn_frame = ttk.Frame(main_frame, style="Main.TFrame")
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        cancel_btn = ttk.Button(
            btn_frame,
            text="Cancel",
            style="Secondary.TButton",
            command=self.destroy,
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        save_btn = ttk.Button(
            btn_frame,
            text="Save Snippet",
            style="Primary.TButton",
            command=self._handle_save,
        )
        save_btn.pack(side=tk.RIGHT)

        # Keybindings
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
