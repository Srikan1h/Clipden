"""
Settings dialog for ClipDen.
Displays local SQLite storage location and allows configuring clipboard polling interval.
"""

import tkinter as tk
from typing import Callable, Optional

from clipden.config import config
from clipden.ui.styles import COLORS, FONTS
from clipden.ui.widgets import RoundedButton, RoundedFrame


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
        self.geometry("540x330")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg_main"])

        self._db_path = db_path or config.db_path
        self._on_settings_updated = on_settings_updated
        self._build_ui()

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{max(0, px + (pw - w) // 2)}+{max(0, py + (ph - h) // 2)}")

        self.grab_set()
        self.poll_entry.focus_set()

    def _build_ui(self) -> None:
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

        tk.Label(
            card.inner,
            text="Local Storage & Preferences",
            font=(ui_font, 13, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_primary"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 4))

        tk.Label(
            card.inner,
            text="All clipboard history is stored locally and offline on this device.",
            font=(ui_font, 9),
            fg=COLORS["text_muted"],
            bg=COLORS["bg_panel"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 16))

        # Local SQLite database path (informational)
        tk.Label(
            card.inner,
            text="Database Location",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 6))

        db_box = RoundedFrame(
            card.inner,
            radius=9,
            bg_color=COLORS["bg_main"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_panel"],
            padding=6,
            height=34,
        )
        db_box.pack(fill=tk.X, pady=(0, 14))

        self.db_path_var = tk.StringVar(value=self._db_path)
        tk.Entry(
            db_box.inner,
            textvariable=self.db_path_var,
            state="readonly",
            readonlybackground=COLORS["bg_main"],
            fg=COLORS["text_secondary"],
            font=(mono_font, 9),
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        ).pack(fill=tk.BOTH, expand=True, padx=4)

        # Clipboard polling interval
        tk.Label(
            card.inner,
            text="Clipboard Poll Interval (seconds)",
            font=(ui_font, 10, "bold"),
            bg=COLORS["bg_panel"],
            fg=COLORS["text_secondary"],
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(0, 6))

        poll_box = RoundedFrame(
            card.inner,
            radius=9,
            bg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_panel"],
            padding=6,
            height=36,
        )
        poll_box.pack(fill=tk.X, pady=(0, 8))

        self.poll_var = tk.StringVar(value=str(config.poll_interval))
        self.poll_entry = tk.Entry(
            poll_box.inner,
            textvariable=self.poll_var,
            font=(ui_font, 10),
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent"],
            selectforeground=COLORS["on_accent"],
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
        )
        self.poll_entry.pack(fill=tk.BOTH, expand=True, padx=4)
        self.poll_entry.bind(
            "<FocusIn>", lambda _: poll_box.set_colors(border_color=COLORS["accent"])
        )
        self.poll_entry.bind(
            "<FocusOut>", lambda _: poll_box.set_colors(border_color=COLORS["border"])
        )

        self.error_label = tk.Label(
            card.inner,
            text="",
            fg=COLORS["error"],
            bg=COLORS["bg_panel"],
            font=(ui_font, 9),
            anchor=tk.W,
        )
        self.error_label.pack(fill=tk.X, pady=(0, 8))

        # Buttons
        btn_frame = tk.Frame(card.inner, bg=COLORS["bg_panel"])
        btn_frame.pack(fill=tk.X, side=tk.BOTTOM)

        save_btn = RoundedButton(
            btn_frame,
            text="Save Settings",
            icon="check",
            command=self._handle_save,
            radius=8,
            bg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            active_color=COLORS["accent_active"],
            border_color=None,
            fg_color=COLORS["on_accent"],
            font=(ui_font, 9, "bold"),
            padx=16,
            height=34,
            parent_bg=COLORS["bg_panel"],
        )
        save_btn.pack(side=tk.RIGHT)

        close_btn = RoundedButton(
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
        close_btn.pack(side=tk.RIGHT, padx=(0, 8))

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
