"""
Google Material Symbols (SVG) icon rendering for ClipDen.

Icons live as the original SVG files downloaded from https://fonts.google.com/icons
in ``assets/icons/<name>.svg``. Tk 8.6 cannot load SVG natively and the app has no
image dependencies, so this module contains a small dependency-free SVG path
rasteriser (nonzero fill rule, 4x4 supersampled anti-aliasing) that turns each SVG
into a ``tk.PhotoImage`` tinted with the requested colour.
"""

import math
import os
import re
import sys
import tkinter as tk
import xml.etree.ElementTree as ET
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

_BASE_DIR = getattr(
    sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
)
ICON_DIR = os.path.join(_BASE_DIR, "assets", "icons")

_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SUPERSAMPLE = 4

Point = Tuple[float, float]


class _PathScanner:
    def __init__(self, d: str):
        self.d = d
        self.i = 0

    def _skip(self) -> None:
        while self.i < len(self.d) and self.d[self.i] in " ,\t\r\n":
            self.i += 1

    def done(self) -> bool:
        self._skip()
        return self.i >= len(self.d)

    def at_command(self) -> bool:
        self._skip()
        return self.i < len(self.d) and self.d[self.i] in "MmLlHhVvCcSsQqTtAaZz"

    def command(self) -> str:
        self._skip()
        c = self.d[self.i]
        self.i += 1
        return c

    def number(self) -> float:
        self._skip()
        m = _NUM.match(self.d, self.i)
        if not m:
            raise ValueError(f"Bad SVG path number at {self.i}: {self.d[self.i:self.i + 10]!r}")
        self.i = m.end()
        return float(m.group())

    def flag(self) -> bool:
        self._skip()
        c = self.d[self.i]
        if c not in "01":
            raise ValueError(f"Bad SVG arc flag at {self.i}")
        self.i += 1
        return c == "1"


def _cubic(p0: Point, p1: Point, p2: Point, p3: Point, steps: int = 12) -> List[Point]:
    out = []
    for k in range(1, steps + 1):
        t = k / steps
        mt = 1 - t
        out.append((
            mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
            mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1],
        ))
    return out


def _quad(p0: Point, p1: Point, p2: Point, steps: int = 10) -> List[Point]:
    out = []
    for k in range(1, steps + 1):
        t = k / steps
        mt = 1 - t
        out.append((
            mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1],
        ))
    return out


def _arc(x1, y1, rx, ry, phi_deg, large, sweep, x2, y2) -> List[Point]:
    """Endpoint-parameterised elliptical arc -> polyline (SVG spec F.6.5)."""
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2):
        return [(x2, y2)]
    phi = math.radians(phi_deg)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    rx, ry = abs(rx), abs(ry)
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        r = math.sqrt(lam)
        rx *= r
        ry *= r
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = angle(1, 0, ux, uy)
    dtheta = angle(ux, uy, vx, vy)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi
    steps = max(4, int(abs(dtheta) / (math.pi / 18)) + 1)
    out = []
    for k in range(1, steps + 1):
        t = theta1 + dtheta * k / steps
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        out.append((cos_p * ex - sin_p * ey + cx, sin_p * ex + cos_p * ey + cy))
    return out


def parse_path(d: str) -> List[List[Point]]:
    """Flatten an SVG path ``d`` string into closed polylines (one per subpath)."""
    s = _PathScanner(d)
    subpaths: List[List[Point]] = []
    cur: List[Point] = []
    x = y = sx = sy = 0.0
    cmd: Optional[str] = None
    last_c: Optional[Point] = None  # last cubic control point (for S)
    last_q: Optional[Point] = None  # last quadratic control point (for T)

    def flush():
        nonlocal cur
        if len(cur) > 2:
            subpaths.append(cur)
        cur = []

    while not s.done():
        if s.at_command():
            cmd = s.command()
        elif cmd is None:
            raise ValueError("SVG path must start with a command")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)

        if c == "Z":
            flush()
            x, y = sx, sy
            last_c = last_q = None
            cmd = None
            continue

        if c == "M":
            flush()
            x, y = s.number() + ox, s.number() + oy
            sx, sy = x, y
            cur = [(x, y)]
            cmd = "l" if rel else "L"
            last_c = last_q = None
            continue

        if not cur:
            cur = [(x, y)]

        if c == "L":
            x, y = s.number() + ox, s.number() + oy
            cur.append((x, y))
            last_c = last_q = None
        elif c == "H":
            x = s.number() + ox
            cur.append((x, y))
            last_c = last_q = None
        elif c == "V":
            y = s.number() + oy
            cur.append((x, y))
            last_c = last_q = None
        elif c == "C":
            p1 = (s.number() + ox, s.number() + oy)
            p2 = (s.number() + ox, s.number() + oy)
            p3 = (s.number() + ox, s.number() + oy)
            cur.extend(_cubic((x, y), p1, p2, p3))
            last_c, last_q = p2, None
            x, y = p3
        elif c == "S":
            p1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
            p2 = (s.number() + ox, s.number() + oy)
            p3 = (s.number() + ox, s.number() + oy)
            cur.extend(_cubic((x, y), p1, p2, p3))
            last_c, last_q = p2, None
            x, y = p3
        elif c == "Q":
            p1 = (s.number() + ox, s.number() + oy)
            p2 = (s.number() + ox, s.number() + oy)
            cur.extend(_quad((x, y), p1, p2))
            last_q, last_c = p1, None
            x, y = p2
        elif c == "T":
            p1 = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
            p2 = (s.number() + ox, s.number() + oy)
            cur.extend(_quad((x, y), p1, p2))
            last_q, last_c = p1, None
            x, y = p2
        elif c == "A":
            rx, ry, rot = s.number(), s.number(), s.number()
            large, sweep = s.flag(), s.flag()
            ex, ey = s.number() + ox, s.number() + oy
            cur.extend(_arc(x, y, rx, ry, rot, large, sweep, ex, ey))
            x, y = ex, ey
            last_c = last_q = None
    flush()
    return subpaths


@lru_cache(maxsize=None)
def _load_svg(name: str) -> Tuple[Tuple[float, float, float, float], Tuple[Tuple[Point, ...], ...]]:
    path = os.path.join(ICON_DIR, f"{name}.svg")
    root = ET.parse(path).getroot()
    vb = root.get("viewBox") or f"0 0 {root.get('width', 24)} {root.get('height', 24)}"
    viewbox = tuple(float(v) for v in vb.replace(",", " ").split())
    polys: List[Tuple[Point, ...]] = []
    for el in root.iter():
        if el.tag.split("}")[-1] == "path" and el.get("d"):
            polys.extend(tuple(p) for p in parse_path(el.get("d")))
    return viewbox, tuple(polys)  # type: ignore[return-value]


@lru_cache(maxsize=None)
def _coverage(name: str, size: int) -> Tuple[Tuple[int, ...], ...]:
    """Per-pixel coverage (0..SS*SS) for icon ``name`` rendered at ``size`` px."""
    (vx, vy, vw, vh), polys = _load_svg(name)
    ss = _SUPERSAMPLE
    big = size * ss
    scale = big / max(vw, vh)
    edges = []
    for poly in polys:
        pts = [((px - vx) * scale, (py - vy) * scale) for px, py in poly]
        if pts[0] != pts[-1]:
            pts.append(pts[0])
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:
                continue
            if ay < by:
                edges.append((ay, by, ax, (bx - ax) / (by - ay), 1))
            else:
                edges.append((by, ay, bx, (ax - bx) / (ay - by), -1))

    cov = [[0] * size for _ in range(size)]
    for row in range(big):
        yc = row + 0.5
        xs = [(x0 + (yc - y0) * slope, w) for y0, y1, x0, slope, w in edges if y0 <= yc < y1]
        if not xs:
            continue
        xs.sort()
        prow = cov[row // ss]
        wind = 0
        start = 0.0
        for xi, w in xs:
            prev = wind
            wind += w
            if prev == 0 and wind != 0:
                start = xi
            elif prev != 0 and wind == 0:
                c0 = max(0, math.ceil(start - 0.5))
                c1 = min(big, math.ceil(xi - 0.5))
                for col in range(c0, c1):
                    prow[col // ss] += 1
    return tuple(tuple(r) for r in cov)


def _hex_to_rgb(color: str) -> Tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def get_icon(
    widget: tk.Misc,
    name: str,
    size: int = 18,
    color: str = "#E2E2EB",
    bg: Optional[str] = None,
) -> tk.PhotoImage:
    """Return a cached PhotoImage of Material Symbol ``name`` tinted ``color``.

    Anti-aliased edge pixels are blended against ``bg`` (pass the surface colour the
    icon sits on); fully uncovered pixels are transparent.
    """
    root = widget._root()
    cache: Dict[tuple, tk.PhotoImage] = getattr(root, "_clipden_icon_cache", None)
    if cache is None:
        cache = {}
        root._clipden_icon_cache = cache  # type: ignore[attr-defined]
    key = (name, size, color.upper(), (bg or "").upper())
    img = cache.get(key)
    if img is not None:
        return img

    cov = _coverage(name, size)
    full = _SUPERSAMPLE * _SUPERSAMPLE
    fr, fg, fb = _hex_to_rgb(color)
    br, bgg, bb = _hex_to_rgb(bg) if bg else (fr, fg, fb)
    img = tk.PhotoImage(master=root, width=size, height=size)
    rows = []
    for r in cov:
        cells = []
        for c in r:
            a = c / full
            cells.append("#%02x%02x%02x" % (
                round(br + (fr - br) * a),
                round(bgg + (fg - bgg) * a),
                round(bb + (fb - bb) * a),
            ))
        rows.append("{" + " ".join(cells) + "}")
    img.put(" ".join(rows))
    for yy, r in enumerate(cov):
        for xx, c in enumerate(r):
            if c == 0 or (bg is None and c < full // 2):
                img.transparency_set(xx, yy, True)
    cache[key] = img
    return img

