"""
2×2 in round logo stickers for the MUNBYN (203 dpi, monochrome, LG001-WHTYPA).

Each page is exactly 144×144 pt (2 in × 2 in), one sticker per page.
The logo is the vector path in static/brand/logo.svg, filled pure black.
No circle outline is drawn: the label stock is already round.

The SVG is one filled path (viewBox 832×792). It is parsed here and drawn
with reportlab, which the label PDFs already depend on. No extra package.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

from reportlab.pdfgen import canvas
from reportlab.pdfgen.canvas import FILL_NON_ZERO

ROOT = Path(__file__).resolve().parents[1]
LOGO_SVG = ROOT / "static" / "brand" / "logo.svg"

# 2 in at 72 pt/in. 406×406 px at 203 dpi is the same physical page.
PAGE = 144.0
# Approved preview: logo width is 86% of the page, centered.
LOGO_WIDTH_FRAC = 0.86
SVG_W = 832.0
SVG_H = 792.0

QTY_MIN = 1
QTY_MAX = 200
QTY_DEFAULT = 10

_TOKEN = re.compile(
    r"[MmLlHhVvCcSsQqTtAaZz]|[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?"
)
_PATH_RE = re.compile(r'\bd="([^"]+)"')
_OPS: list[tuple] | None = None


def clamp_sticker_qty(raw) -> int:
    """Clamp a requested count to 1–200. Missing or junk input becomes 10."""
    if raw is None:
        return QTY_DEFAULT
    if isinstance(raw, str):
        raw = raw.strip()
        if raw == "":
            return QTY_DEFAULT
    try:
        qty = int(raw)
    except (TypeError, ValueError):
        return QTY_DEFAULT
    return max(QTY_MIN, min(QTY_MAX, qty))


def logo_placement() -> tuple[float, float, float]:
    """Return (scale, x, y) placing the viewBox on the page.

    ``scale`` maps SVG user units to points. ``(x, y)`` is the lower-left
    of the scaled viewBox, in PDF points (y up).
    """
    logo_w = PAGE * LOGO_WIDTH_FRAC
    scale = logo_w / SVG_W
    logo_h = SVG_H * scale
    x = (PAGE - logo_w) / 2.0
    y = (PAGE - logo_h) / 2.0
    return scale, x, y


def _logo_path_d() -> str:
    if not LOGO_SVG.is_file():
        raise ValueError(f"Logo SVG is missing ({LOGO_SVG}).")
    text = LOGO_SVG.read_text(encoding="utf-8")
    match = _PATH_RE.search(text)
    if not match:
        raise ValueError(f"Logo SVG has no path ({LOGO_SVG}).")
    return match.group(1)


def _parse_svg_path(d: str) -> list[tuple]:
    """Absolute move/line/curve/close ops. Commands outside the logo raise."""
    tokens = _TOKEN.findall(d)
    ops: list[tuple] = []
    i = 0
    n = len(tokens)
    cx = cy = 0.0
    sx = sy = 0.0

    def number() -> float:
        nonlocal i
        if i >= n or tokens[i].isalpha():
            raise ValueError("Logo SVG path ended early.")
        value = float(tokens[i])
        i += 1
        return value

    while i < n:
        cmd = tokens[i]
        if not cmd.isalpha():
            raise ValueError(f"Logo SVG path has a bad token ({cmd}).")
        i += 1
        if cmd in "Zz":
            ops.append(("Z",))
            cx, cy = sx, sy
            continue
        first = True
        while i < n and not tokens[i].isalpha():
            op = cmd
            if not first and cmd == "m":
                op = "l"
            elif not first and cmd == "M":
                op = "L"
            first = False
            if op == "m":
                cx += number()
                cy += number()
                sx, sy = cx, cy
                ops.append(("M", cx, cy))
            elif op == "M":
                cx, cy = number(), number()
                sx, sy = cx, cy
                ops.append(("M", cx, cy))
            elif op == "l":
                cx += number()
                cy += number()
                ops.append(("L", cx, cy))
            elif op == "L":
                cx, cy = number(), number()
                ops.append(("L", cx, cy))
            elif op == "h":
                cx += number()
                ops.append(("L", cx, cy))
            elif op == "H":
                cx = number()
                ops.append(("L", cx, cy))
            elif op == "v":
                cy += number()
                ops.append(("L", cx, cy))
            elif op == "V":
                cy = number()
                ops.append(("L", cx, cy))
            elif op == "c":
                dx1, dy1 = number(), number()
                dx2, dy2 = number(), number()
                dx, dy = number(), number()
                x1, y1 = cx + dx1, cy + dy1
                x2, y2 = cx + dx2, cy + dy2
                cx, cy = cx + dx, cy + dy
                ops.append(("C", x1, y1, x2, y2, cx, cy))
            elif op == "C":
                x1, y1 = number(), number()
                x2, y2 = number(), number()
                cx, cy = number(), number()
                ops.append(("C", x1, y1, x2, y2, cx, cy))
            else:
                raise ValueError(
                    f"Logo SVG uses an unsupported path command ({op})."
                )
    if not ops:
        raise ValueError("Logo SVG path is empty.")
    return ops


def _logo_ops() -> list[tuple]:
    global _OPS
    if _OPS is None:
        _OPS = _parse_svg_path(_logo_path_d())
    return _OPS


def _svg_to_page(x: float, y: float) -> tuple[float, float]:
    scale, origin_x, origin_y = logo_placement()
    logo_h = SVG_H * scale
    return origin_x + scale * x, origin_y + logo_h - scale * y


def iter_logo_page_points(steps: int = 8):
    """Page-space samples along the logo. Used to check the round safe area."""
    current = (0.0, 0.0)
    for op in _logo_ops():
        kind = op[0]
        if kind == "M":
            current = (op[1], op[2])
            yield _svg_to_page(*current)
        elif kind == "L":
            current = (op[1], op[2])
            yield _svg_to_page(*current)
        elif kind == "C":
            p1 = (op[1], op[2])
            p2 = (op[3], op[4])
            end = (op[5], op[6])
            for i in range(1, steps + 1):
                t = i / steps
                u = 1.0 - t
                x = (
                    u * u * u * current[0]
                    + 3 * u * u * t * p1[0]
                    + 3 * u * t * t * p2[0]
                    + t * t * t * end[0]
                )
                y = (
                    u * u * u * current[1]
                    + 3 * u * u * t * p1[1]
                    + 3 * u * t * t * p2[1]
                    + t * t * t * end[1]
                )
                yield _svg_to_page(x, y)
            current = end


def _draw_logo(pdf: canvas.Canvas) -> None:
    scale, origin_x, origin_y = logo_placement()
    logo_h = SVG_H * scale
    pdf.saveState()
    pdf.setFillColorRGB(0, 0, 0)
    # SVG y grows down. Flip it, then sit the viewBox on (origin_x, origin_y).
    pdf.transform(scale, 0, 0, -scale, origin_x, origin_y + logo_h)
    path = pdf.beginPath()
    for op in _logo_ops():
        kind = op[0]
        if kind == "M":
            path.moveTo(op[1], op[2])
        elif kind == "L":
            path.lineTo(op[1], op[2])
        elif kind == "C":
            path.curveTo(op[1], op[2], op[3], op[4], op[5], op[6])
        elif kind == "Z":
            path.close()
    pdf.drawPath(path, stroke=0, fill=1, fillMode=FILL_NON_ZERO)
    pdf.restoreState()


def build_stickers_pdf(qty=QTY_DEFAULT) -> bytes:
    """One 2×2 in page per sticker. ``qty`` is clamped to 1–200."""
    count = clamp_sticker_qty(qty)
    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=(PAGE, PAGE))
    pdf.setTitle("Scratch Cookie Cottage logo stickers — 2 in")
    pdf.setAuthor("Scratch Cookie Cottage")
    # Ask the viewer not to shrink the page. The phone print sheet should
    # stay on Actual size; this is the same preference the 4×2 labels use.
    pdf.setViewerPreference("PrintScaling", "None")
    for index in range(count):
        if index:
            pdf.showPage()
        _draw_logo(pdf)
    pdf.save()
    return buf.getvalue()
