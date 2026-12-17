"""
Dark-first theme, color tokens, and typography definitions for ClipDen.
"""

import ctypes
import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Dict

# Design tokens
COLORS: Dict[str, str] = {
    "bg_main": "#14161A",
    "bg_panel": "#1C1F26",
    "bg_elevated": "#242832",
    "border": "#303540",
    "accent": "#F47216",
    "accent_hover": "#E0620C",
    "accent_active": "#C85509",
    "text_primary": "#F4F4F5",
    "text_secondary": "#A1A1AA",
    "text_muted": "#858A96",
    "success": "#3FB950",
    "error": "#E05252",
    "danger_bg": "#3A1D1F",
    "danger_hover": "#4D2528",
    "selected_bg": "#242832",
}

FONTS: Dict[str, str] = {
    "wordmark": "TkFixedFont",
    "ui": "TkDefaultFont",
    "mono": "TkFixedFont",
}


def _register_bundled_fonts() -> None:
    """Register bundled TTF fonts with fontconfig on Linux before Tk resolves families."""
    base_dir = getattr(sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    font_path = os.path.join(base_dir, "assets", "fonts", "BitcountGridDouble-Regular.ttf")
    if not os.path.exists(font_path):
        return
    try:
        fc = ctypes.CDLL("libfontconfig.so.1")
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fc.FcConfigAppFontAddFile.restype = ctypes.c_int
        fc.FcConfigAppFontAddFile(None, font_path.encode("utf-8"))
    except Exception:
        pass


def resolve_fonts(root: tk.Tk) -> Dict[str, str]:
    """Resolve preferred fonts with graceful system fallbacks."""
    _register_bundled_fonts()
    try:
        available = set(tkfont.families(root))
    except Exception:
        available = set()

    def pick(candidates, default):
        for name in candidates:
            if name in available:
                return name
        return default

    FONTS["wordmark"] = pick(
        ("Bitcount Grid Double", "JetBrains Mono", "DejaVu Sans Mono", "Monospace"),
        "TkFixedFont",
    )
    FONTS["ui"] = pick(
        ("Inter", "Helvetica Neue", "Arial", "DejaVu Sans", "Ubuntu"),
        "TkDefaultFont",
    )
    FONTS["mono"] = pick(
        ("JetBrains Mono", "Fira Code", "DejaVu Sans Mono", "Ubuntu Mono", "Monospace"),
        "TkFixedFont",
    )
    return FONTS


def apply_styles(root: tk.Tk) -> ttk.Style:
    """Apply dark-first ttk theme styles."""
    resolve_fonts(root)
    ui_font = FONTS["ui"]

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    # Frames
    style.configure("Main.TFrame", background=COLORS["bg_main"])
    style.configure("Panel.TFrame", background=COLORS["bg_panel"])
    style.configure("Elevated.TFrame", background=COLORS["bg_elevated"])
    style.configure("Border.TFrame", background=COLORS["border"])

    # Labels
    style.configure(
        "Main.TLabel",
        background=COLORS["bg_main"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10),
    )
    style.configure(
        "Panel.TLabel",
        background=COLORS["bg_panel"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10),
    )
    style.configure(
        "Muted.TLabel",
        background=COLORS["bg_main"],
        foreground=COLORS["text_muted"],
        font=(ui_font, 9),
    )

    # Primary Accent Button
    style.configure(
        "Primary.TButton",
        background=COLORS["accent"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10, "bold"),
        padding=(14, 7),
        borderwidth=0,
        focusthickness=1,
        focuscolor=COLORS["accent"],
    )
    style.map(
        "Primary.TButton",
        background=[
            ("disabled", COLORS["bg_elevated"]),
            ("pressed", COLORS["accent_active"]),
            ("active", COLORS["accent_hover"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    # Secondary Button
    style.configure(
        "Secondary.TButton",
        background=COLORS["bg_elevated"],
        foreground=COLORS["text_primary"],
        font=(ui_font, 10),
        padding=(12, 6),
        borderwidth=1,
        bordercolor=COLORS["border"],
        focusthickness=1,
        focuscolor=COLORS["accent"],
    )
    style.map(
        "Secondary.TButton",
        background=[
            ("disabled", COLORS["bg_panel"]),
            ("pressed", COLORS["border"]),
            ("active", "#2E3340"),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    # Danger Button
    style.configure(
        "Danger.TButton",
        background=COLORS["danger_bg"],
        foreground=COLORS["error"],
        font=(ui_font, 10, "bold"),
        padding=(12, 6),
        borderwidth=0,
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", COLORS["bg_panel"]),
            ("pressed", COLORS["danger_hover"]),
            ("active", COLORS["danger_hover"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    # Dark Entry
    style.configure(
        "Dark.TEntry",
        fieldbackground=COLORS["bg_elevated"],
        foreground=COLORS["text_primary"],
        insertcolor=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        padding=(8, 6),
    )
    style.map(
        "Dark.TEntry",
        bordercolor=[("focus", COLORS["accent"])],
        lightcolor=[("focus", COLORS["accent"])],
    )

    # Dark Scrollbar
    style.configure(
        "Dark.Vertical.TScrollbar",
        background=COLORS["bg_elevated"],
        troughcolor=COLORS["bg_panel"],
        bordercolor=COLORS["bg_panel"],
        arrowcolor=COLORS["text_muted"],
        relief="flat",
        borderwidth=0,
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", COLORS["border"])],
    )

    return style
