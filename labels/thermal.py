"""
4×2 in thermal labels for the MUNBYN (203 dpi, monochrome, gap stock).

Each page is exactly 288×144 pt (4 in × 2 in), one label per page.
Black rectangles and text only: no gray, no raster logo, no raster QR.

Cookie labels use the approved type floors (name 12 pt, allergens 8 pt,
ingredients 7 pt, disclosure 8 pt). Packing labels stay at or above 9 pt.
If a label cannot fit at those sizes, this raises ValueError instead of
shrinking the type.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

from PIL import Image
from reportlab.graphics.barcode import qrencoder
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .generate_labels import (
    BUSINESS_NAME,
    COOKIE_ID_TO_FLAVOR_ID,
    CROSS_CONTACT,
    DISCLOSURE,
    FLAVOR_BY_ID,
    FLAVORS,
    LOGO,
    NET_WT,
    PRODUCER_LINE,
)

# 812×406 px at 203 dpi is 4×2 in. Page size is set to 288×144 pt exactly;
# PX maps that pixel grid onto the page.
W_PX, H_PX = 812, 406
LABEL_W, LABEL_H = 288.0, 144.0
PX = LABEL_W / W_PX

# Cookie label. Sizes are the approved floors, not a starting point.
COOKIE_MARGIN = 16
COOKIE_RULE = 3
LOGO_PX = 96
LOGO_THRESHOLD = 90
QR_URL = "https://www.scratchcookiecottage.com/order"
QR_MODULE_PX = 5
QR_CAPTION = "SCAN TO ORDER"
COOKIE_NAME_PT = 12.0
COOKIE_BIZ_PT = 7.5
COOKIE_ID_PT = 7.5
COOKIE_ALLERGEN_PT = 8.0
COOKIE_BODY_PT = 7.0
COOKIE_DISCLOSURE_PT = 8.0
COOKIE_QR_CAPTION_PT = 6.5
PRODUCT_SUFFIX = " Cookie"

# Packing label. The design study is guidance: big bold name and order
# number, 9 pt or larger, no outer hairline. Items that do not fit are
# marked "+N more" rather than set in smaller type.
PACK_MARGIN = 25
PACK_RULE = 2
PACK_QR_TARGET_PX = 150
PACK_KICKER_PT = 9.0
PACK_ORDER_PT = 13.0
PACK_NAME_PT = 16.0
PACK_META_PT = 12.0
PACK_ITEM_PT = 9.5

FONT_B, FONT_R = "Helvetica-Bold", "Helvetica"
_LOGO_CACHE: tuple[list[tuple[int, int, int, int]], int, int] | None = None

_WEEKDAYS = {
    "monday": "MON",
    "tuesday": "TUE",
    "wednesday": "WED",
    "thursday": "THU",
    "friday": "FRI",
    "saturday": "SAT",
    "sunday": "SUN",
}
_MONTHS = {
    "january": "JAN",
    "february": "FEB",
    "march": "MAR",
    "april": "APR",
    "may": "MAY",
    "june": "JUN",
    "july": "JUL",
    "august": "AUG",
    "september": "SEP",
    "october": "OCT",
    "november": "NOV",
    "december": "DEC",
}
_DATE_RE = re.compile(
    r"^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+"
    r"(January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\s+"
    r"0?(\d{1,2}),\s+(\d{4})$",
    re.IGNORECASE,
)


def _register_embedded_fonts() -> None:
    """Embed Liberation Sans when the TTFs are shipped in labels/fonts/.

    They are metric-compatible with Helvetica, so wrapping does not change,
    and a phone print service cannot swap in a wider font.
    """
    global FONT_B, FONT_R
    if "SCC-Sans" in pdfmetrics.getRegisteredFontNames():
        FONT_B, FONT_R = "SCC-Sans-Bold", "SCC-Sans"
        return
    here = Path(__file__).resolve().parent
    for folder in (here / "fonts", Path("/usr/share/fonts/truetype/liberation")):
        regular = folder / "LiberationSans-Regular.ttf"
        bold = folder / "LiberationSans-Bold.ttf"
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont("SCC-Sans", str(regular)))
            pdfmetrics.registerFont(TTFont("SCC-Sans-Bold", str(bold)))
            FONT_B, FONT_R = "SCC-Sans-Bold", "SCC-Sans"
            return


_register_embedded_fonts()


def _y(px_from_top: float) -> float:
    return (H_PX - px_from_top) * PX


def _x(px: float) -> float:
    return px * PX


def _tw(text: str, font: str, size: float) -> float:
    return stringWidth(text, font, size) / PX


def _lead(size_pt: float, factor: float = 1.18) -> float:
    return size_pt * factor / PX


def _rect(c: canvas.Canvas, x: float, y: float, w: float, h: float) -> None:
    """Filled black rect. (x, y) is the top-left corner, in px."""
    c.rect(_x(x), _y(y + h), w * PX, h * PX, stroke=0, fill=1)


def _text(c: canvas.Canvas, x: float, baseline: float, text: str, font: str, size: float, align: str = "l") -> None:
    c.setFillColorRGB(0, 0, 0)
    c.setFont(font, size)
    if align == "c":
        c.drawCentredString(_x(x), _y(baseline), text)
    elif align == "r":
        c.drawRightString(_x(x), _y(baseline), text)
    else:
        c.drawString(_x(x), _y(baseline), text)


def _thermal_logo() -> tuple[list[tuple[int, int, int, int]], int, int]:
    """Logo thresholded to 1-bit at LOGO_PX wide, as merged pixel rectangles.

    Drawn as vectors so a driver cannot resample or dither the mark.
    """
    global _LOGO_CACHE
    if _LOGO_CACHE is not None:
        return _LOGO_CACHE
    if not LOGO.is_file():
        raise ValueError(f"Cookie logo is missing ({LOGO}).")
    image = Image.open(LOGO).convert("RGBA")
    bbox = image.split()[3].getbbox() or (0, 0, image.width, image.height)
    alpha = image.split()[3].crop(bbox)
    height = round(LOGO_PX * alpha.height / alpha.width)
    alpha = alpha.resize((LOGO_PX, height), Image.Resampling.LANCZOS)
    pixels = alpha.load()
    runs_by_row: list[list[tuple[int, int]]] = []
    for y in range(height):
        runs: list[tuple[int, int]] = []
        x = 0
        while x < LOGO_PX:
            if pixels[x, y] > LOGO_THRESHOLD:
                x0 = x
                while x < LOGO_PX and pixels[x, y] > LOGO_THRESHOLD:
                    x += 1
                runs.append((x0, x - x0))
            else:
                x += 1
        runs_by_row.append(runs)
    rects: list[tuple[int, int, int, int]] = []
    open_runs: dict[tuple[int, int], int] = {}
    for y, runs in enumerate(runs_by_row + [[]]):
        current = set(runs)
        for run in list(open_runs):
            if run not in current:
                y0 = open_runs.pop(run)
                rects.append((run[0], y0, run[1], y - y0))
        for run in runs:
            open_runs.setdefault(run, y)
    if not rects:
        raise ValueError("Cookie logo did not produce a 1-bit mark.")
    _LOGO_CACHE = (rects, LOGO_PX, height)
    return _LOGO_CACHE


def _qr_matrix(data: str, version: int | None) -> list[list[bool]]:
    code = qrencoder.QRCode(version, qrencoder.QRErrorCorrectLevel.M)
    code.addData(data)
    code.make()
    count = code.getModuleCount()
    if version is not None and count != version * 4 + 17:
        raise ValueError(f"QR for {data!r} did not stay at version {version}.")
    return [[bool(code.isDark(row, col)) for col in range(count)] for row in range(count)]


def _draw_qr(c: canvas.Canvas, matrix: list[list[bool]], x: float, y: float, module: int) -> None:
    for row_i, row in enumerate(matrix):
        col = 0
        width = len(row)
        while col < width:
            if not row[col]:
                col += 1
                continue
            start = col
            while col < width and row[col]:
                col += 1
            _rect(c, x + start * module, y + row_i * module, (col - start) * module, module)


def _wrap(words: list[str], font: str, size: float, avail) -> list[str]:
    """Greedy wrap. avail(line_index) is the width in px for that line."""
    lines: list[str] = []
    current = ""
    index = 0
    for word in words:
        trial = word if not current else current + " " + word
        if _tw(trial, font, size) <= avail(index) or not current:
            current = trial
        else:
            lines.append(current)
            index += 1
            current = word
    if current:
        lines.append(current)
    return lines


def product_name(flavor: dict) -> str:
    name = (flavor.get("name") or "").strip()
    if name.lower().endswith("cookie"):
        return name
    return name + PRODUCT_SUFFIX


def contains_line(flavor: dict) -> str:
    text = (flavor.get("contains") or "").strip()
    if text.lower().startswith("contains:"):
        text = text[len("contains:"):].strip()
    return "CONTAINS: " + text


def ingredients_line(flavor: dict) -> str:
    ingredients = (flavor.get("ingredients") or "").strip()
    if not ingredients:
        return ""
    if ingredients.lower().startswith("ingredients"):
        return ingredients
    return "Ingredients: " + ingredients


def _cookie_fit_error(flavor: dict, why: str) -> None:
    raise ValueError(
        f"{product_name(flavor)} does not fit on a 4×2 thermal label at the "
        f"minimum type sizes (name {COOKIE_NAME_PT:g} pt, allergens "
        f"{COOKIE_ALLERGEN_PT:g} pt, ingredients {COOKIE_BODY_PT:g} pt, "
        f"disclosure {COOKIE_DISCLOSURE_PT:g} pt). {why} The label was not shrunk."
    )


def _layout_cookie(c: canvas.Canvas, flavor: dict, *, draw: bool) -> tuple[bool, str, dict]:
    """Lay out one cookie label. Returns (fits, reason, info)."""
    inner_l = COOKIE_MARGIN
    inner_r = W_PX - COOKIE_MARGIN
    inner_w = inner_r - inner_l
    logo_rects, logo_w, logo_h = _thermal_logo()
    matrix = _qr_matrix(QR_URL, 3)
    qr_px = len(matrix) * QR_MODULE_PX
    qr_x = inner_r - qr_px
    gap = 12
    head_x = inner_l + logo_w + gap
    head_r = qr_x - gap
    head_w = head_r - head_x
    caption_px = COOKIE_QR_CAPTION_PT / PX
    qr_cap_bottom = COOKIE_MARGIN + qr_px + 4 + caption_px + 4

    pad = 7
    disc_lead = _lead(COOKIE_DISCLOSURE_PT, 1.2)
    disc_width = inner_w - 2 * pad - 2 * COOKIE_RULE
    disc_lines = _wrap(DISCLOSURE.split(), FONT_B, COOKIE_DISCLOSURE_PT, lambda _i: disc_width)
    for line in disc_lines:
        if _tw(line, FONT_B, COOKIE_DISCLOSURE_PT) > disc_width + 0.5:
            return False, "the disclosure is wider than the label", {}
    disc_h = COOKIE_RULE * 2 + pad * 2 + len(disc_lines) * disc_lead
    box_bottom = H_PX - COOKIE_MARGIN
    box_top = box_bottom - disc_h

    name = product_name(flavor)
    name_lines = _wrap(name.split(), FONT_B, COOKIE_NAME_PT, lambda _i: head_w)
    if len(name_lines) > 2:
        return False, "the product name needs more than 2 lines", {}
    for line in name_lines:
        if _tw(line, FONT_B, COOKIE_NAME_PT) > head_w + 0.5:
            return False, "the product name is wider than the header column", {}
    if _tw(BUSINESS_NAME.upper(), FONT_B, COOKIE_BIZ_PT) > head_w + 0.5:
        return False, "the business name is wider than the header column", {}
    if _tw(PRODUCER_LINE, FONT_B, COOKIE_ID_PT) + 14 + _tw(NET_WT, FONT_B, COOKIE_ID_PT) > head_w + 0.5:
        return False, "the DSHS line is wider than the header column", {}

    cur = float(COOKIE_MARGIN)
    ops: list[tuple] = []
    name_lead = _lead(COOKIE_NAME_PT, 1.12)
    for line in name_lines:
        ops.append(("t", head_x, cur + COOKIE_NAME_PT / PX * 0.86, line, FONT_B, COOKIE_NAME_PT))
        cur += name_lead
    cur += 3
    ops.append(("t", head_x, cur + COOKIE_BIZ_PT / PX * 0.86, BUSINESS_NAME.upper(), FONT_B, COOKIE_BIZ_PT))
    cur += _lead(COOKIE_BIZ_PT, 1.2)
    ops.append(("t", head_x, cur + COOKIE_ID_PT / PX * 0.86, PRODUCER_LINE, FONT_B, COOKIE_ID_PT))
    ops.append((
        "t",
        head_x + _tw(PRODUCER_LINE, FONT_B, COOKIE_ID_PT) + 14,
        cur + COOKIE_ID_PT / PX * 0.86,
        NET_WT,
        FONT_B,
        COOKIE_ID_PT,
    ))
    cur += _lead(COOKIE_ID_PT, 1.2)
    cur += 3
    ops.append(("rule", head_x, cur, head_w))
    cur += COOKIE_RULE + 5

    def avail_at(y_top: float) -> tuple[float, float]:
        x0 = float(inner_l)
        right = float(inner_r)
        if y_top < COOKIE_MARGIN + logo_h + 4:
            x0 = head_x
        if y_top < qr_cap_bottom:
            right = qr_x - gap
        return x0, right - x0

    too_wide = False

    def flow(text: str, font: str, size: float, lead_factor: float = 1.2) -> None:
        nonlocal cur, too_wide
        if not text:
            return
        words = text.split()
        lead = _lead(size, lead_factor)
        line = ""
        pending: list[tuple[float, float, str]] = []
        for word in words:
            x0, width = avail_at(cur)
            trial = word if not line else line + " " + word
            if _tw(trial, font, size) <= width or not line:
                line = trial
            else:
                if _tw(line, font, size) > width + 0.5:
                    too_wide = True
                pending.append((x0, cur + size / PX * 0.86, line))
                cur += lead
                line = word
        if line:
            x0, width = avail_at(cur)
            if _tw(line, font, size) > width + 0.5:
                too_wide = True
            pending.append((x0, cur + size / PX * 0.86, line))
            cur += lead
        for x0, baseline, line_text in pending:
            ops.append(("t", x0, baseline, line_text, font, size))

    flow(contains_line(flavor), FONT_B, COOKIE_ALLERGEN_PT, 1.18)
    cur += 2
    flow(ingredients_line(flavor), FONT_R, COOKIE_BODY_PT, 1.2)
    cur += 3
    flow(CROSS_CONTACT, FONT_R, COOKIE_BODY_PT, 1.2)
    body_bottom = cur
    slack = (box_top - 6) - body_bottom
    fits = slack >= 0 and not too_wide
    why = ""
    if too_wide:
        why = "a line is wider than the column"
    elif slack < 0:
        why = f"the body runs {-slack:.0f} px into the disclosure"
    info = {"slack_px": slack, "fits": fits}
    if not draw or not fits:
        return fits, why, info

    c.setFillColorRGB(0, 0, 0)
    for rx, ry, rw, rh in logo_rects:
        _rect(c, inner_l + rx, COOKIE_MARGIN + ry, rw, rh)
    _draw_qr(c, matrix, qr_x, COOKIE_MARGIN, QR_MODULE_PX)
    _text(
        c,
        qr_x + qr_px / 2,
        COOKIE_MARGIN + qr_px + 4 + COOKIE_QR_CAPTION_PT / PX * 0.86,
        QR_CAPTION,
        FONT_B,
        COOKIE_QR_CAPTION_PT,
        "c",
    )
    for op in ops:
        if op[0] == "t":
            _, x, baseline, text, font, size = op
            _text(c, x, baseline, text, font, size)
        else:
            _, x, y, width = op
            _rect(c, x, y, width, COOKIE_RULE)
    _rect(c, inner_l, box_top, inner_w, COOKIE_RULE)
    _rect(c, inner_l, box_bottom - COOKIE_RULE, inner_w, COOKIE_RULE)
    _rect(c, inner_l, box_top, COOKIE_RULE, disc_h)
    _rect(c, inner_l + inner_w - COOKIE_RULE, box_top, COOKIE_RULE, disc_h)
    baseline = box_top + COOKIE_RULE + pad + COOKIE_DISCLOSURE_PT / PX * 0.86
    for line in disc_lines:
        _text(c, inner_l + inner_w / 2, baseline, line, FONT_B, COOKIE_DISCLOSURE_PT, "c")
        baseline += disc_lead
    return True, "", info


def draw_cookie_label(c: canvas.Canvas, flavor: dict) -> dict:
    fits, why, info = _layout_cookie(c, flavor, draw=False)
    if not fits:
        _cookie_fit_error(flavor, why or "it overflows the label")
    _layout_cookie(c, flavor, draw=True)
    return info


def abbrev_when(when: str) -> str:
    """Shorten a pickup date so it stays one line at 12 pt.

    "Sunday, December 06, 2026" becomes "SUN, DEC 6, 2026". A bare weekday
    ("Sunday", from a pickup day with no date) becomes "SUN". Anything else
    is returned unchanged.
    """
    text = (when or "").strip()
    if not text:
        return ""
    match = _DATE_RE.match(text)
    if match:
        weekday = _WEEKDAYS[match.group(1).lower()]
        month = _MONTHS[match.group(2).lower()]
        return f"{weekday}, {month} {int(match.group(3))}, {match.group(4)}"
    short = _WEEKDAYS.get(text.lower())
    if short:
        return short
    return text


def _pack_fit_error(name: str, why: str) -> None:
    raise ValueError(
        f"Packing label for {name} does not fit on a 4×2 thermal label at the "
        f"minimum type sizes (name {PACK_NAME_PT:g} pt, order number "
        f"{PACK_ORDER_PT:g} pt, items {PACK_ITEM_PT:g} pt). {why} "
        "The label was not shrunk."
    )


def _more_line(count: int) -> str:
    noun = "line" if count == 1 else "lines"
    return f"+{count} more {noun} — see order list"


def draw_packing_label(c: canvas.Canvas, slip: dict) -> None:
    """One packing label: customer, order number, pickup or delivery, date, and items.

    Fulfillment is printed as stored on the slip. Market orders are saved
    as pickup (the market note is not on this label).
    """
    slip = slip or {}
    name = (slip.get("name") or "Customer").strip() or "Customer"
    display_name = name.upper()
    order_number = (slip.get("order_number") or "").strip()
    fulfillment = (slip.get("fulfillment") or "").strip()
    when = abbrev_when(slip.get("when") or "")
    meta_parts = []
    if fulfillment:
        meta_parts.append(fulfillment.upper())
    if when:
        meta_parts.append(when)
    meta = "  ·  ".join(meta_parts)
    source_lines = [str(line).strip() for line in (slip.get("lines") or []) if str(line).strip()]

    inner_l = PACK_MARGIN
    inner_r = W_PX - PACK_MARGIN
    _logo_rects, logo_w, logo_h = _thermal_logo()
    matrix: list[list[bool]] | None = None
    qr_px = 0
    module = QR_MODULE_PX
    if order_number:
        matrix = _qr_matrix(order_number, None)
        module = max(4, PACK_QR_TARGET_PX // len(matrix))
        qr_px = len(matrix) * module
    qr_x = inner_r - qr_px if matrix else inner_r
    gap = 12

    def avail_at(y_top: float) -> tuple[float, float]:
        x0 = float(inner_l)
        right = float(inner_r)
        if y_top < PACK_MARGIN + logo_h + 2:
            x0 = inner_l + logo_w + gap
        if matrix and y_top < PACK_MARGIN + qr_px + 2:
            right = qr_x - gap
        return x0, max(0.0, right - x0)

    blocks: list[tuple[str, float, float]] = []
    if BUSINESS_NAME:
        blocks.append((BUSINESS_NAME.upper(), PACK_KICKER_PT, 1.12))
    if order_number:
        blocks.append((order_number, PACK_ORDER_PT, 1.08))
    blocks.append((display_name, PACK_NAME_PT, 1.06))
    if meta:
        blocks.append((meta, PACK_META_PT, 1.1))

    ops: list[tuple] = []
    cur = float(PACK_MARGIN)
    for text, size, lead_factor in blocks:
        words = text.split()
        lead = _lead(size, lead_factor)
        line = ""
        while words or line:
            x0, width = avail_at(cur)
            if width < 40:
                _pack_fit_error(display_name, "the header column is too narrow")
            if not words:
                if _tw(line, FONT_B, size) > width + 0.5:
                    _pack_fit_error(display_name, f"{text!r} is wider than the header")
                ops.append(("t", x0, cur + size / PX * 0.86, line, FONT_B, size))
                cur += lead
                break
            word = words[0]
            trial = word if not line else line + " " + word
            if _tw(trial, FONT_B, size) <= width or not line:
                if not line and _tw(word, FONT_B, size) > width + 0.5:
                    _pack_fit_error(display_name, f"{word!r} is wider than the header")
                line = trial
                words.pop(0)
            else:
                ops.append(("t", x0, cur + size / PX * 0.86, line, FONT_B, size))
                cur += lead
                line = ""
        cur += 3

    header_bottom = max(cur, PACK_MARGIN + logo_h, PACK_MARGIN + qr_px)
    rule_y = header_bottom + 6
    item_top = rule_y + PACK_RULE + 8
    item_lead = _lead(PACK_ITEM_PT, 1.2)
    item_limit = H_PX - PACK_MARGIN
    if item_top + item_lead > item_limit:
        _pack_fit_error(display_name, "the name and order number use the whole label")

    inner_w = inner_r - inner_l

    def wrap_full(text: str) -> list[str]:
        lines = _wrap(text.split(), FONT_B, PACK_ITEM_PT, lambda _i: inner_w)
        for line in lines:
            if _tw(line, FONT_B, PACK_ITEM_PT) > inner_w + 0.5:
                _pack_fit_error(display_name, f"item {text!r} is wider than the label")
        return lines or [""]

    groups = [wrap_full(line) for line in source_lines]
    room = item_limit - item_top

    def height(visual_lines: int) -> float:
        return visual_lines * item_lead

    chosen = len(groups)
    if groups and height(sum(len(group) for group in groups)) > room + 0.01:
        chosen = len(groups)
        while chosen >= 0:
            remaining = len(groups) - chosen
            visual = sum(len(group) for group in groups[:chosen])
            if remaining:
                visual += 1
            if height(visual) <= room + 0.01:
                break
            chosen -= 1
        if chosen < 0:
            _pack_fit_error(display_name, "the items do not fit")

    c.setFillColorRGB(0, 0, 0)
    for rx, ry, rw, rh in _thermal_logo()[0]:
        _rect(c, inner_l + rx, PACK_MARGIN + ry, rw, rh)
    if matrix is not None:
        _draw_qr(c, matrix, qr_x, PACK_MARGIN, module)
    for op in ops:
        _, x, baseline, text, font, size = op
        _text(c, x, baseline, text, font, size)
    _rect(c, inner_l, rule_y, inner_w, PACK_RULE)
    y = item_top
    for group in groups[:chosen]:
        for line in group:
            _text(c, inner_l, y + PACK_ITEM_PT / PX * 0.86, line, FONT_B, PACK_ITEM_PT)
            y += item_lead
    remaining = len(groups) - chosen
    if remaining:
        _text(
            c,
            inner_l,
            y + PACK_ITEM_PT / PX * 0.86,
            _more_line(remaining),
            FONT_B,
            PACK_ITEM_PT,
        )


def new_thermal_canvas(dest, title: str) -> canvas.Canvas:
    if isinstance(dest, Path):
        dest = str(dest)
    pdf = canvas.Canvas(dest, pagesize=(LABEL_W, LABEL_H))
    pdf.setTitle(title)
    pdf.setAuthor(BUSINESS_NAME)
    pdf.setViewerPreference("PrintScaling", "None")
    return pdf


def _cookie_queue(qty_by_cookie_id: dict, extra_flavors: dict) -> list[dict]:
    order = list(COOKIE_ID_TO_FLAVOR_ID.keys())
    for cookie_id in extra_flavors:
        if cookie_id not in order:
            order.insert(0, cookie_id)
    queue: list[dict] = []
    for cookie_id in order:
        qty = int(qty_by_cookie_id.get(cookie_id, 0) or 0)
        if qty <= 0:
            continue
        if cookie_id in extra_flavors:
            flavor = extra_flavors[cookie_id]
        else:
            flavor = FLAVOR_BY_ID[COOKIE_ID_TO_FLAVOR_ID[cookie_id]]
        queue.extend([flavor] * qty)
    return queue


def build_labels_pdf(qty_by_cookie_id, title=None, extra_flavors=None, order_slips=None) -> bytes:
    """Packing labels first (one page each), then cookie labels (one page each).

    Paid-order slips come first, then the cookie labels. Labels are not
    interleaved per order.
    """
    extra_flavors = extra_flavors or {}
    order_slips = order_slips or []
    queue = _cookie_queue(qty_by_cookie_id or {}, extra_flavors)
    jobs: list[tuple[str, dict]] = [("order", slip) for slip in order_slips]
    jobs.extend(("cookie", flavor) for flavor in queue)
    if not jobs:
        raise ValueError("No labels to print")
    buf = BytesIO()
    pdf = new_thermal_canvas(buf, title or f"{BUSINESS_NAME} — labels")
    for index, (kind, payload) in enumerate(jobs):
        if index:
            pdf.showPage()
        if kind == "order":
            draw_packing_label(pdf, payload)
        else:
            draw_cookie_label(pdf, payload)
    pdf.save()
    return buf.getvalue()
