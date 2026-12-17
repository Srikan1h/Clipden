"""
Settings dialog for ClipDen.
Displays local SQLite storage location and allows configuring clipboard polling interval.
"""

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Optional

from clipden.config import config
from clipden.ui.styles import COLORS


class SettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        db_path: Optional[str] = None,
        on_settings_updated: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self.transient(parent)
        self.title("ClipDen Settings")
        self.geometry("540x310")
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

    def _build_ui(self) -> None:
        frame = ttk.Frame(self, padding=20, style="Main.TFrame")
        frame.pack(fill=tk.BOTH, expand=True)

        header = ttk.Label(
            frame,
            text="Local Storage & Preferences",
            font=("Ubuntu", 12, "bold"),
            background=COLORS["bg_main"],
        )
        header.pack(anchor=tk.W, pady=(0, 6))

        desc = ttk.Label(
            frame,
            text="ClipDen stores your clipboard snippets locally and offline using SQLite.",
            font=("Ubuntu", 9),
            foreground=COLORS["text_muted"],
            background=COLORS["bg_main"],
        )
        desc.pack(anchor=tk.W, pady=(0, 16))

        # Local SQLite database path (informational)
        db_lbl = ttk.Label(
            frame,
            text="SQLite Database Location",
            font=("Ubuntu", 10, "bold"),
            background=COLORS["bg_main"],
        )
        db_lbl.pack(anchor=tk.W, pady=(0, 4))

        self.db_path_var = tk.StringVar(value=self._db_path)
        db_entry = ttk.Entry(
            frame,
            textvariable=self.db_path_var,
            state="readonly",
            font=("Ubuntu", 9),
        )
        db_entry.pack(fill=tk.X, pady=(0, 14))

        # Clipboard polling interval
        poll_lbl = ttk.Label(
            frame,
            text="Clipboard Poll Interval (seconds)",
            font=("Ubuntu", 10, "bold"),
            background=COLORS["bg_main"],
        )
        poll_lbl.pack(anchor=tk.W, pady=(0, 4))

        self.poll_var = tk.StringVar(value=str(config.poll_interval))
        self.poll_entry = ttk.Entry(frame, textvariable=self.poll_var, font=("Ubuntu", 10))
        self.poll_entry.pack(fill=tk.X, pady=(0, 14))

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
        save_btn.pack(side=tk.RIGHT, padx=(8, 0))

    def _handle_save(self) -> None:
        raw_interval = self.poll_var.get().strip()
        try:
            poll_interval = float(raw_interval)
            if poll_interval <= 0:
                raise ValueError("Poll interval must be positive.")
        except ValueError:
            messagebox.showwarning(
                "Invalid Poll Interval",
                "Please enter a positive number in seconds (e.g. 0.35).",
                parent=self,
            )
            return

        config.update_settings(poll_interval=poll_interval)

        if self._on_settings_updated:
            self._on_settings_updated()

        messagebox.showinfo("Saved", "Settings updated successfully.", parent=self)
        self.destroy()

