"""
Settings dialog for ClipDen.
Displays local SQLite storage location and allows configuring clipboard polling interval.
"""

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from clipden.config import config
from clipden.ui.styles import COLORS, FONTS


class SettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        db_path: Optional[str] = None,
        on_settings_updated: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.transient(parent)
        self.title("Settings")
        self.geometry("540x320")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg_main"])

        self._db_path = db_path or config.db_path
        self._on_settings_updated = on_settings_updated
        self._build_ui()

        # Center relative to parent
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
        self.poll_entry.focus_set()

    def _build_ui(self) -> None:
        ui_font = FONTS["ui"]
        mono_font = FONTS["mono"]

        frame = ttk.Frame(self, padding=22, style="Main.TFrame")
        frame.pack(fill=tk.BOTH, expand=True)

        header = tk.Label(
            frame,
            text="Local Storage & Preferences",
            font=(ui_font, 13, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_primary"],
            anchor=tk.W,
        )
        header.pack(fill=tk.X, pady=(0, 4))

        desc = tk.Label(
            frame,
            text="All clipboard history is stored locally and offline on this device.",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_main"],
            anchor=tk.W,
        )
        desc.pack(fill=tk.X, pady=(0, 18))

        # Local SQLite database path (informational)
        db_lbl = tk.Label(
            frame,
            text="Database Location",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        )
        db_lbl.pack(fill=tk.X, pady=(0, 6))

        self.db_path_var = tk.StringVar(value=self._db_path)
        db_entry = tk.Entry(
            frame,
            textvariable=self.db_path_var,
            state="readonly",
            readonlybackground=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            font=(mono_font, 9),
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        db_entry.pack(fill=tk.X, ipady=6, pady=(0, 16))

        # Clipboard polling interval
        poll_lbl = tk.Label(
            frame,
            text="Clipboard Poll Interval (seconds)",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        )
        poll_lbl.pack(fill=tk.X, pady=(0, 6))

        self.poll_var = tk.StringVar(value=str(config.poll_interval))
        self.poll_entry = ttk.Entry(
            frame,
            textvariable=self.poll_var,
            style="Dark.TEntry",
            font=(ui_font, 10),
        )
        self.poll_entry.pack(fill=tk.X, pady=(0, 10))

        self.error_label = tk.Label(
            frame,
            text="",
            fg=COLORS["error"],
            bg=COLORS["bg_main"],
            font=(ui_font, 9),
            anchor=tk.W,
        )
        self.error_label.pack(fill=tk.X, pady=(0, 10))

        # Buttons
        btn_frame = ttk.Frame(frame, style="Main.TFrame")
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        close_btn = ttk.Button(
            btn_frame,
            text="Cancel",
            style="Secondary.TButton",
            command=self.destroy,
        )
        close_btn.pack(side=tk.RIGHT, padx=(8, 0))

        save_btn = ttk.Button(
            btn_frame,
            text="Save Settings",
            style="Primary.TButton",
            command=self._handle_save,
        )
        save_btn.pack(side=tk.RIGHT)

        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: self._handle_save())

    def _handle_save(self) -> None:
        raw_interval = self.poll_var.get().strip()
        try:
            poll_interval = float(raw_interval)
            if poll_interval <= 0:
                raise ValueError("Poll interval must be positive.")
        except ValueError:
            self.error_label.config(
                text="Enter a positive number in seconds (e.g. 0.35)."
            )
            return

        self.error_label.config(text="")
        config.update_settings(poll_interval=poll_interval)

        if self._on_settings_updated:
            self._on_settings_updated()

        self.destroy()
