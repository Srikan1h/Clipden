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

# Design tokens (Stitch dark theme)
COLORS: Dict[str, str] = {
    "bg_main": "#111319",
    "bg_panel": "#191B22",
    "bg_elevated": "#282A30",
    "bg_highest": "#33343B",
    "border": "#424754",
    "accent": "#ADC6FF",
    "accent_hover": "#9BB8FF",
    "accent_active": "#89AAFF",
    "on_accent": "#002E6A",
    "text_primary": "#E2E2EB",
    "text_secondary": "#C2C6D6",
    "text_muted": "#8C909F",
    "success": "#34D399",
    "error": "#FFB4AB",
    "danger_bg": "#93000A",
    "danger_hover": "#93000A",
    "on_danger": "#FFDAD6",
    "selected_bg": "#282A30",
}

FONTS: Dict[str, str] = {
    "wordmark": "TkFixedFont",
    "ui": "TkDefaultFont",
    "mono": "TkFixedFont",
}


def _register_bundled_fonts() -> None:
    """Register every bundled TTF (Poppins, Bitcount, ...) with fontconfig before Tk resolves families."""
    base_dir = getattr(sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    fonts_dir = os.path.join(base_dir, "assets", "fonts")
    if not os.path.isdir(fonts_dir):
        return
    try:
        fc = ctypes.CDLL("libfontconfig.so.1")
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fc.FcConfigAppFontAddFile.restype = ctypes.c_int
        for name in sorted(os.listdir(fonts_dir)):
            if name.lower().endswith((".ttf", ".otf")):
                fc.FcConfigAppFontAddFile(None, os.path.join(fonts_dir, name).encode("utf-8"))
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
        ("Poppins", "Bitcount Grid Double", "JetBrains Mono", "DejaVu Sans Mono", "Monospace"),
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
