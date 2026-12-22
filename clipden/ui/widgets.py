"""
Lightweight Canvas-based rounded-corner widgets for ClipDen's dark-first Tkinter UI.
"""

import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, List, Optional

from clipden.ui.icons import get_icon
from clipden.ui.styles import COLORS, FONTS


def _rounded_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> List[float]:
    """Return polygon points for a smooth rounded rectangle."""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


class _Tooltip:
    """Minimal dark tooltip for icon-only controls."""

    def __init__(self, widget: tk.Widget, text_fn: Callable[[], str], position: str = "below"):
        self._widget = widget
        self._text_fn = text_fn
        self._position = position
        self._tip: Optional[tk.Toplevel] = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress-1>", self._hide, add="+")

    def _show(self, _=None) -> None:
        text = self._text_fn()
        if not text or self._tip is not None:
            return
        x = self._widget.winfo_rootx() + self._widget.winfo_width() // 2
        y = self._widget.winfo_rooty() + self._widget.winfo_height() + 6
        tip = tk.Toplevel(self._widget)
        tip.wm_overrideredirect(True)
        tip.configure(bg=COLORS["border"])
        lbl = tk.Label(
            tip,
            text=text,
            font=(FONTS["ui"], 8),
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            padx=8,
            pady=4,
        )
        lbl.pack(padx=1, pady=1)
        if self._position == "above":
            tip.update_idletasks()
            y = self._widget.winfo_rooty() - tip.winfo_reqheight() - 6
        tip.wm_geometry(f"+{x}+{y}")
        self._tip = tip

    def _hide(self, _=None) -> None:
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class RoundedFrame(tk.Canvas):
    """Container with a genuinely rounded Canvas background and an inner tk.Frame."""

    def __init__(
        self,
        parent: tk.Misc,
        radius: int = 12,
        bg_color: str = COLORS["bg_panel"],
        border_color: Optional[str] = COLORS["border"],
        parent_bg: str = COLORS["bg_main"],
        padding: int = 0,
        **kwargs,
    ):
        super().__init__(
            parent,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._radius = radius
        self._bg_color = bg_color
        self._border_color = border_color
        self._padding = padding
        self._rect_id: Optional[int] = None

        self.inner = tk.Frame(self, bg=bg_color, bd=0, highlightthickness=0)
        self._win_id = self.create_window(
            (padding, padding), window=self.inner, anchor=tk.NW
        )
        self.bind("<Configure>", self._on_configure)

    def set_colors(self, bg_color: Optional[str] = None, border_color: Optional[str] = None) -> None:
        if bg_color is not None:
            self._bg_color = bg_color
            self.inner.config(bg=bg_color)
        if border_color is not None:
            self._border_color = border_color
        self._redraw()

    def _on_configure(self, event) -> None:
        w = max(1, event.width - 2 * self._padding)
        h = max(1, event.height - 2 * self._padding)
        self.itemconfigure(self._win_id, width=w, height=h)
        self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 4 or h < 4:
            return
        pts = _rounded_rect_points(1, 1, w - 1, h - 1, self._radius)
        if self._rect_id is None:
            self._rect_id = self.create_polygon(
                pts,
                smooth=True,
                fill=self._bg_color,
                outline=self._border_color,
                width=1,
            )
            self.tag_lower(self._rect_id)
        else:
            self.coords(self._rect_id, *pts)
            self.itemconfigure(
                self._rect_id,
                fill=self._bg_color,
                outline=self._border_color,
            )


class RoundedButton(tk.Canvas):
    """Canvas-rendered button with rounded corners, hover/pressed/disabled/focus states."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str = "",
        display_text: Optional[str] = None,
        command: Optional[Callable[[], None]] = None,
        radius: int = 9,
        bg_color: str = COLORS["bg_elevated"],
        hover_color: str = COLORS["bg_highest"],
        active_color: str = COLORS["border"],
        disabled_bg: str = COLORS["bg_panel"],
        border_color: Optional[str] = COLORS["border"],
        fg_color: str = COLORS["text_primary"],
        disabled_fg: str = COLORS["text_muted"],
        font: Optional[tuple] = None,
        width: int = 100,
        height: int = 36,
        parent_bg: str = COLORS["bg_main"],
        state: str = tk.NORMAL,
        tooltip: Optional[str] = None,
        tooltip_position: str = "below",
        icon: Optional[str] = None,
        icon_size: int = 18,
        hover_fg: Optional[str] = None,
        padx: Optional[int] = None,
        gap: int = 6,
    ):
        self._icon = icon
        self._icon_size = icon_size
        self._gap = gap
        self._measure_root = parent
        self._font = font or (FONTS["ui"], 10)
        self._display_text = display_text if display_text is not None else text
        if padx is not None:
            # Size the button from its content so horizontal padding is exact.
            width = 2 * padx + self._content_width()
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2" if state == tk.NORMAL else "arrow",
        )
        self._text = text
        self._command = command
        self._radius = radius
        self._bg_color = bg_color
        self._hover_color = hover_color
        self._active_color = active_color
        self._disabled_bg = disabled_bg
        self._border_color = border_color
        self._fg_color = fg_color
        self._hover_fg = hover_fg or fg_color
        self._disabled_fg = disabled_fg
        self._state = state
        self._hovered = False
        self._pressed = False
        self._focused = False
        self._tooltip_text = tooltip

        self._rect_id: Optional[int] = None
        self._text_id: Optional[int] = None
        self._icon_id: Optional[int] = None

        self.bind("<Configure>", lambda _: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._on_key_activate)
        self.bind("<space>", self._on_key_activate)

        if tooltip is not None:
            _Tooltip(self, lambda: self._tooltip_text or "", position=tooltip_position)

    def cget(self, key: str):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def config(self, **kwargs):
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        if "display_text" in kwargs:
            self._display_text = kwargs.pop("display_text")
        if "icon" in kwargs:
            self._icon = kwargs.pop("icon")
        if "tooltip" in kwargs:
            self._tooltip_text = kwargs.pop("tooltip")
        if "state" in kwargs:
            self._state = kwargs.pop("state")
            if self._state == tk.DISABLED:
                self._hovered = False
                self._pressed = False
                self._focused = False
            super().config(cursor="hand2" if self._state == tk.NORMAL else "arrow")
        if kwargs:
            super().config(**kwargs)
        self._redraw()

    configure = config

    def _current_colors(self):
        if self._state == tk.DISABLED:
            return self._disabled_bg, self._disabled_fg, COLORS["border"]
        outline_for = lambda fill: (  # noqa: E731
            COLORS["accent"] if self._focused
            else (self._border_color if self._border_color is not None else fill)
        )
        if self._pressed:
            return self._active_color, self._hover_fg, outline_for(self._active_color)
        if self._hovered:
            return self._hover_color, self._hover_fg, outline_for(self._hover_color)
        return self._bg_color, self._fg_color, outline_for(self._bg_color)

    def _text_width(self) -> int:
        if not self._display_text:
            return 0
        return tkfont.Font(root=self._measure_root, font=self._font).measure(self._display_text)

    def _content_width(self) -> int:
        text_w = self._text_width()
        icon_w = self._icon_size if self._icon else 0
        gap = self._gap if (icon_w and text_w) else 0
        return icon_w + gap + text_w

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 4 or h < 4:
            return
        fill, fg, outline = self._current_colors()
        pts = _rounded_rect_points(1, 1, w - 1, h - 1, self._radius)

        # Content (icon + label) is centred as one group; geometry never depends on state.
        text_w = self._text_width()
        icon_w = self._icon_size if self._icon else 0
        gap = self._gap if (icon_w and text_w) else 0
        left = round((w - (icon_w + gap + text_w)) / 2)
        image = get_icon(self, self._icon, self._icon_size, fg, fill) if self._icon else ""

        if self._rect_id is None:
            self._rect_id = self.create_polygon(
                pts, smooth=True, fill=fill, outline=outline, width=1
            )
            self._icon_id = self.create_image(left, h / 2, image=image, anchor=tk.W)
            self._text_id = self.create_text(
                left + icon_w + gap, h / 2, text=self._display_text, fill=fg,
                font=self._font, anchor=tk.W,
            )
        else:
            self.coords(self._rect_id, *pts)
            self.itemconfigure(self._rect_id, fill=fill, outline=outline)
            self.coords(self._icon_id, left, h / 2)
            self.itemconfigure(self._icon_id, image=image)
            self.coords(self._text_id, left + icon_w + gap, h / 2)
            self.itemconfigure(self._text_id, text=self._display_text, fill=fg, font=self._font)

    def _on_enter(self, _=None) -> None:
        if self._state == tk.DISABLED:
            return
        self._hovered = True
        self._redraw()

    def _on_leave(self, _=None) -> None:
        self._hovered = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _=None) -> None:
        if self._state == tk.DISABLED:
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, _=None) -> None:
        if self._state == tk.DISABLED:
            return
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed and self._command:
            self._command()

    def _on_focus_in(self, _=None) -> None:
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _=None) -> None:
        self._focused = False
        self._redraw()

    def _on_key_activate(self, _=None) -> None:
        if self._state != tk.DISABLED and self._command:
            self._command()


class RoundedDropdown(tk.Canvas):
    """Compact rounded dropdown selector with dark menu popup."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.StringVar,
        options: List[str],
        on_select: Optional[Callable[[str], None]] = None,
        radius: int = 9,
        width: int = 110,
        height: int = 36,
        parent_bg: str = COLORS["bg_panel"],
    ):
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )
        self._var = variable
        self._items = options
        self._on_select = on_select
        self._radius = radius
        self._hovered = False
        self._focused = False
        self._rect_id: Optional[int] = None
        self._label_id: Optional[int] = None
        self._chevron_id: Optional[int] = None
        self._popup: Optional[tk.Toplevel] = None

        self._var.trace_add("write", lambda *_: self._redraw())
        self.bind("<Configure>", lambda _: self._redraw())
        self.bind("<Enter>", lambda _: self._set_hover(True))
        self.bind("<Leave>", lambda _: self._set_hover(False))
        self.bind("<Button-1>", self._open_menu)
        self.bind("<FocusIn>", lambda _: self._set_focus(True))
        self.bind("<FocusOut>", lambda _: self._set_focus(False))
        self.bind("<Return>", self._open_menu)
        self.bind("<space>", self._open_menu)
        self.bind("<Down>", self._open_menu)
        self.bind("<Alt-Down>", self._open_menu)

    def _set_hover(self, val: bool) -> None:
        self._hovered = val
        self._redraw()

    def _set_focus(self, val: bool) -> None:
        self._focused = val
        self._redraw()

    def _open_menu(self, _=None) -> None:
        if self._popup is not None:
            self._close_popup()
            return
        self.focus_set()
        self._show_popup()

    def _show_popup(self) -> None:
        popup = tk.Toplevel(self)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg=COLORS["border"])
        popup.transient(self.winfo_toplevel())
        self._popup = popup

        surface = RoundedFrame(
            popup,
            radius=9,
            bg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            parent_bg=COLORS["bg_main"],
            padding=3,
        )
        surface.pack(fill=tk.BOTH, expand=True)

        row_height = 30
        for option in self._items:
            selected = option == self._var.get()
            row = tk.Frame(surface.inner, bg=COLORS["bg_elevated"], height=row_height)
            row.pack(fill=tk.X)
            row.pack_propagate(False)
            indicator = tk.Label(
                row,
                image=get_icon(self, "check", 16, COLORS["accent"], COLORS["bg_elevated"])
                if selected else "",
                width=24,
                bg=COLORS["bg_elevated"],
            )
            indicator.pack(side=tk.LEFT, fill=tk.Y)
            label = tk.Label(
                row,
                text=option,
                anchor=tk.W,
                bg=COLORS["bg_elevated"],
                fg=COLORS["text_primary"],
                font=(FONTS["ui"], 9),
                padx=8,
            )
            label.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            def set_row_color(color: str, row=row, indicator=indicator, label=label) -> None:
                for widget in (row, indicator, label):
                    widget.configure(bg=color)

            for widget in (row, indicator, label):
                widget.bind("<Enter>", lambda _event: set_row_color(COLORS["bg_highest"]))
                widget.bind("<Leave>", lambda _event: set_row_color(COLORS["bg_elevated"]))
                widget.bind("<Button-1>", lambda _event, value=option: self._choose(value))

        popup.bind("<Escape>", lambda _event: self._close_popup())
        popup.bind("<FocusOut>", self._on_popup_focus_out, add="+")
        popup.bind("<Button-1>", self._on_popup_click, add="+")
        popup.update_idletasks()

        width = max(132, self.winfo_width())
        height = len(self._items) * row_height + 6
        popup.geometry(f"{width}x{height}")
        popup.update_idletasks()

        # Keep the menu within both its sidebar and the application window.
        sidebar = self.master.master
        sidebar_left = sidebar.winfo_rootx()
        sidebar_right = sidebar_left + sidebar.winfo_width()
        window = self.winfo_toplevel()
        window_left = window.winfo_rootx()
        window_right = window_left + window.winfo_width()
        left_bound = max(sidebar_left, window_left)
        right_bound = min(sidebar_right, window_right)
        x = self.winfo_rootx()
        x = min(max(x, left_bound), max(left_bound, right_bound - width))

        y = self.winfo_rooty() + self.winfo_height() + 3
        window_bottom = window.winfo_rooty() + window.winfo_height()
        if y + height > window_bottom:
            y = max(window.winfo_rooty(), self.winfo_rooty() - height - 3)
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.deiconify()
        popup.lift()
        popup.focus_force()
        popup.grab_set()

    def _on_popup_click(self, event) -> None:
        popup = self._popup
        if popup is None:
            return
        left, top = popup.winfo_rootx(), popup.winfo_rooty()
        if not (left <= event.x_root < left + popup.winfo_width()
                and top <= event.y_root < top + popup.winfo_height()):
            self._close_popup()

    def _on_popup_focus_out(self, _event=None) -> None:
        if self._popup is not None:
            self.after_idle(self._close_if_focus_left_popup)

    def _close_if_focus_left_popup(self) -> None:
        popup = self._popup
        if popup is None:
            return
        try:
            focus = popup.focus_get()
            if focus is not None and focus.winfo_toplevel() == popup:
                return
        except tk.TclError:
            pass
        self._close_popup()

    def _close_popup(self) -> None:
        popup, self._popup = self._popup, None
        if popup is not None:
            try:
                popup.grab_release()
                popup.destroy()
            except tk.TclError:
                pass

    def _choose(self, value: str) -> None:
        self._var.set(value)
        self._redraw()
        self._close_popup()
        if self._on_select:
            self._on_select(value)

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 4 or h < 4:
            return
        fill = COLORS["bg_highest"] if self._hovered else COLORS["bg_elevated"]
        outline = COLORS["accent"] if self._focused else COLORS["border"]
        chevron = get_icon(self, "expand_more", 18, COLORS["text_secondary"], fill)
        pts = _rounded_rect_points(1, 1, w - 1, h - 1, self._radius)
        text = self._var.get() or self._items[0]

        if self._rect_id is None:
            self._rect_id = self.create_polygon(
                pts, smooth=True, fill=fill, outline=outline, width=1
            )
            self._label_id = self.create_text(
                12, h / 2, text=text, fill=COLORS["text_primary"],
                font=(FONTS["ui"], 9, "bold"), anchor=tk.W,
            )
            self._chevron_id = self.create_image(
                w - 8, h / 2, image=chevron, anchor=tk.E,
            )
        else:
            self.coords(self._rect_id, *pts)
            self.itemconfigure(self._rect_id, fill=fill, outline=outline)
            self.coords(self._label_id, 12, h / 2)
            self.itemconfigure(self._label_id, text=text)
            self.coords(self._chevron_id, w - 8, h / 2)
            self.itemconfigure(self._chevron_id, image=chevron)


class MinimalScrollbar(tk.Canvas):
    """Narrow, arrowless vertical scrollbar with a rounded draggable thumb."""

    def __init__(
        self,
        parent: tk.Misc,
        command: Callable[..., None],
        parent_bg: str = COLORS["bg_panel"],
        width: int = 5,
    ):
        super().__init__(
            parent,
            width=width,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="arrow",
            takefocus=0,
        )
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._thumb_id: Optional[int] = None
        self._thumb_top = 0
        self._thumb_bottom = 0
        self._hovered = False
        self._drag_offset: Optional[int] = None
        self.bind("<Configure>", lambda _event: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", lambda _event: setattr(self, "_drag_offset", None))

    def set(self, first: str, last: str) -> None:
        self._first = max(0.0, min(1.0, float(first)))
        self._last = max(self._first, min(1.0, float(last)))
        self._redraw()

    def _redraw(self) -> None:
        height = self.winfo_height()
        width = self.winfo_width()
        if height < 4 or width < 4:
            return
        if self._last - self._first >= 0.999:
            if self._thumb_id is not None:
                self.delete(self._thumb_id)
                self._thumb_id = None
            return

        thumb_height = max(22, int(height * (self._last - self._first)))
        thumb_height = min(height, thumb_height)
        self._thumb_top = int((height - thumb_height) * self._first / max(0.001, 1 - (self._last - self._first)))
        self._thumb_bottom = self._thumb_top + thumb_height
        color = "#929BAA" if self._hovered else "#717987"
        points = _rounded_rect_points(0, self._thumb_top, width, self._thumb_bottom, width / 2)
        if self._thumb_id is None:
            self._thumb_id = self.create_polygon(points, smooth=True, fill=color, outline=color)
        else:
            self.coords(self._thumb_id, *points)
            self.itemconfigure(self._thumb_id, fill=color, outline=color)

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        self.configure(cursor="hand2")
        self._redraw()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self.configure(cursor="arrow")
        self._redraw()

    def _on_press(self, event) -> None:
        if self._thumb_id is None:
            return
        if self._thumb_top <= event.y <= self._thumb_bottom:
            self._drag_offset = event.y - self._thumb_top
        else:
            direction = -1 if event.y < self._thumb_top else 1
            self._command("scroll", direction, "pages")

    def _on_drag(self, event) -> None:
        if self._drag_offset is None:
            return
        height = max(1, self.winfo_height())
        thumb_height = self._thumb_bottom - self._thumb_top
        travel = max(1, height - thumb_height)
        top = max(0, min(travel, event.y - self._drag_offset))
        self._command("moveto", top / travel)
