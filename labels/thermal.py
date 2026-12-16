"""
4×2 in thermal labels for the MUNBYN (203 dpi, monochrome, gap stock).

Each page is exactly 288×144 pt (4 in × 2 in), one label per page.
Black rectangles and text only: no gray, no raster logo, no raster QR.

Cookie labels run top to bottom: logo strip, flavor (12–14 pt), pack
line, Contains (at least 7 pt, never dropped), ingredients when they fit
(6 pt or larger, otherwise omitted), cross-contact, the DSHS id at 7 pt,
and the cottage-food disclosure (at least 7 pt, never dropped). Nothing
on a cookie label is smaller than 6 pt. Packing labels stay at or above
9 pt. A long order continues on another packing label instead of dropping
items or shrinking the type. A label that still cannot fit raises
ValueError instead of shrinking.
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
    LOGO,
    PRODUCER_LINE,
)

# 812×406 px at 203 dpi is 4×2 in. Page size is set to 288×144 pt exactly;
# PX maps that pixel grid onto the page.
W_PX, H_PX = 812, 406
LABEL_W, LABEL_H = 288.0, 144.0
PX = LABEL_W / W_PX

# Packing labels call _thermal_logo() with this width. Do not change it here.
PACK_LOGO_PX = 96
# Cookie mark, about 0.60 in at 203 dpi (122 / 203).
COOKIE_LOGO_PX = 122
LOGO_THRESHOLD = 90
QR_MODULE_PX = 5
COOKIE_SIDE = 16
COOKIE_TOP = 6
COOKIE_GAP = 5
MIN_PT = 6.0
# Single line spacing for the ingredient fallback (glyph box is 0.925 em).
# candy cane limited run (Dec 2026): remove with the candy cane label block.
TIGHT_INGREDIENT_FACTOR = 1.0
TIGHT_GAP_PX = 2
CONTAINS_MIN_PT = 7.0
DISCLOSURE_MIN_PT = 7.0
TITLE_MIN_PT = 12.0
DSHS_PT = 7.0

# Packing label. The design study is guidance: big bold name and order
# number, 9 pt or larger, no outer hairline. Items that do not fit
# continue on another label for the same order ("1 of 2"), still at
# these sizes. Nothing on a packing label is smaller than 9 pt.
PACK_MARGIN = 25
PACK_RULE = 2
PACK_QR_TARGET_PX = 150
PACK_KICKER_PT = 9.0
PACK_ORDER_PT = 13.0
PACK_NAME_PT = 16.0
PACK_META_PT = 12.0
PACK_ITEM_PT = 9.5

FONT_B, FONT_R = "Helvetica-Bold", "Helvetica"
_LOGO_CACHE: dict[int, tuple[list[tuple[int, int, int, int]], int, int]] = {}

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
    c.setFillColorRGB(0, 0, 0)
    c.rect(_x(x), _y(y + h), w * PX, h * PX, stroke=0, fill=1)


def _text(
    c: canvas.Canvas,
    x: float,
    baseline: float,
    text: str,
    font: str,
    size: float,
    align: str = "l",
    color: tuple[float, float, float] = (0, 0, 0),
) -> None:
    c.setFillColorRGB(*color)
    c.setFont(font, size)
    if align == "c":
        c.drawCentredString(_x(x), _y(baseline), text)
    elif align == "r":
        c.drawRightString(_x(x), _y(baseline), text)
    else:
        c.drawString(_x(x), _y(baseline), text)


def _thermal_logo(width_px: int = PACK_LOGO_PX) -> tuple[list[tuple[int, int, int, int]], int, int]:
    """Logo thresholded to 1-bit at width_px wide, as merged pixel rectangles.

    Drawn as vectors so a driver cannot resample or dither the mark.
    The default width is the packing-label mark.
    """
    width_px = int(width_px)
    cached = _LOGO_CACHE.get(width_px)
    if cached is not None:
        return cached
    if not LOGO.is_file():
        raise ValueError(f"Cookie logo is missing ({LOGO}).")
    image = Image.open(LOGO).convert("RGBA")
    bbox = image.split()[3].getbbox() or (0, 0, image.width, image.height)
    alpha = image.split()[3].crop(bbox)
    height = round(width_px * alpha.height / alpha.width)
    alpha = alpha.resize((width_px, height), Image.Resampling.LANCZOS)
    pixels = alpha.load()
    runs_by_row: list[list[tuple[int, int]]] = []
    for y in range(height):
        runs: list[tuple[int, int]] = []
        x = 0
        while x < width_px:
            if pixels[x, y] > LOGO_THRESHOLD:
                x0 = x
                while x < width_px and pixels[x, y] > LOGO_THRESHOLD:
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
    cached = (rects, width_px, height)
    _LOGO_CACHE[width_px] = cached
    return cached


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


ASCENT = 0.718
DESCENT = 0.207


def normalize_size(size) -> str:
    return "mini" if str(size or "").strip().lower() == "mini" else "regular"


def resolve_count(count, size) -> int:
    """Cookies in the pack. Blank uses 1 for regular and 8 for mini."""
    default = 8 if normalize_size(size) == "mini" else 1
    if count is None or (isinstance(count, str) and not str(count).strip()):
        return default
    try:
        value = int(count)
    except (TypeError, ValueError):
        try:
            value = int(float(count))
        except (TypeError, ValueError):
            return default
    if value < 1:
        return default
    return min(value, 99)


def product_name(flavor: dict, size: str | None = None) -> str:
    name = ((flavor or {}).get("name") or "").strip() or "Cookie"
    lower = name.lower()
    for suffix in (" mini cookies", " cookies", " mini cookie", " cookie"):
        if lower.endswith(suffix):
            name = name[: -len(suffix)].rstrip()
            lower = name.lower()
            break
    if normalize_size(size) == "mini":
        return f"{name} Mini Cookies"
    return f"{name} Cookies"


def pack_line(size: str, count: int) -> str:
    label = "Mini" if normalize_size(size) == "mini" else "Regular"
    return f"{label}, {int(count)} ct"


def contains_line(flavor: dict) -> str:
    text = ((flavor or {}).get("contains") or "").strip()
    if text.lower().startswith("contains:"):
        text = text.split(":", 1)[1].strip()
    if not text:
        text = "See ingredients"
    return "Contains: " + text


def ingredients_line(flavor: dict) -> str:
    ingredients = (flavor.get("ingredients") or "").strip()
    if not ingredients:
        return ""
    if ingredients.lower().startswith("ingredients"):
        return ingredients
    return "Ingredients: " + ingredients


def cross_contact_line(flavor: dict) -> str:
    if flavor and "cross_contact" in flavor:
        return (flavor.get("cross_contact") or "").strip()
    return (CROSS_CONTACT or "").strip()


def _cookie_fit_error(flavor: dict, why: str) -> None:
    raise ValueError(
        f"{product_name(flavor)} does not fit on a 4×2 thermal label at the "
        f"minimum type sizes (name {TITLE_MIN_PT:g} pt, allergens "
        f"{CONTAINS_MIN_PT:g} pt, disclosure {DISCLOSURE_MIN_PT:g} pt). {why} "
        "The label was not shrunk."
    )


def _line_run(role, text, font, size, top, x, align="l", color=(0, 0, 0)) -> dict:
    ascent = ASCENT * size / PX
    descent = DESCENT * size / PX
    baseline = top + ascent
    return {
        "role": role,
        "text": text,
        "font": font,
        "size": float(size),
        "x": x,
        "baseline": baseline,
        "align": align,
        "color": color,
        "top": top,
        "bottom": baseline + descent,
    }


def _choose_lines(text: str, font: str, sizes: tuple[float, ...], width: float, max_lines: int):
    """Largest size in `sizes` that wraps to at most max_lines and stays in width."""
    chosen = None
    for size in sizes:
        if size < MIN_PT - 0.01:
            continue
        lines = _wrap(text.split(), font, size, lambda _i, width=width: width) if text else []
        if not lines:
            continue
        if len(lines) <= max_lines and all(_tw(line, font, size) <= width + 0.5 for line in lines):
            chosen = (lines, float(size))
            break
    return chosen


def cookie_label_plan(flavor: dict, *, size=None, count=None) -> dict:
    """Positions for one cookie label. Ingredients are omitted when they do not fit.

    Raises ValueError if the name, Contains line, or disclosure cannot fit
    without going under their floors. Those three are never dropped.
    """
    flavor = flavor or {}
    pack_size = normalize_size(size)
    pack_count = resolve_count(count, pack_size)
    content_w = W_PX - 2 * COOKIE_SIDE
    factor = 1.08

    logo_rects, logo_w, logo_h = _thermal_logo(COOKIE_LOGO_PX)
    brand = BUSINESS_NAME
    brand_avail = content_w - logo_w - 10
    brand_size = 13.0
    while brand_size > MIN_PT and _tw(brand, FONT_B, brand_size) > brand_avail + 0.5:
        brand_size -= 0.5
    if _tw(brand, FONT_B, brand_size) > brand_avail + 0.5:
        _cookie_fit_error(flavor, "the business name is wider than the logo strip")

    title = product_name(flavor, pack_size)
    title_choice = _choose_lines(title, FONT_B, (14, 13.5, 13, 12.5, 12), content_w, 1)
    if title_choice is None:
        title_lines = _wrap(title.split(), FONT_B, TITLE_MIN_PT, lambda _i: content_w)
        title_size = TITLE_MIN_PT
        if any(_tw(line, FONT_B, title_size) > content_w + 0.5 for line in title_lines):
            _cookie_fit_error(flavor, "the product name is wider than the label")
    else:
        title_lines, title_size = title_choice

    count_text = pack_line(pack_size, pack_count)
    count_choice = _choose_lines(count_text, FONT_B, (9, 8.5, 8, 7.5, 7, 6.5, 6), content_w, 1)
    if count_choice is None:
        _cookie_fit_error(flavor, "the pack line is wider than the label")
    count_lines, count_size = count_choice

    contains = contains_line(flavor)
    contains_choice = _choose_lines(contains, FONT_B, (8, 7.5, 7), content_w, 4)
    if contains_choice is None:
        _cookie_fit_error(flavor, "the allergen line is wider than the label")
    contains_lines, contains_size = contains_choice
    if contains_size < CONTAINS_MIN_PT - 0.01:
        _cookie_fit_error(flavor, "the allergen line would have to shrink below 7 pt")

    disc_width = content_w - 8
    disc_choice = _choose_lines(DISCLOSURE, FONT_B, (8, 7.5, 7), disc_width, 2)
    if disc_choice is None:
        disc_lines = _wrap(DISCLOSURE.split(), FONT_B, DISCLOSURE_MIN_PT, lambda _i: disc_width)
        disc_size = DISCLOSURE_MIN_PT
        if any(_tw(line, FONT_B, disc_size) > disc_width + 0.5 for line in disc_lines):
            _cookie_fit_error(flavor, "the disclosure is wider than the label")
    else:
        disc_lines, disc_size = disc_choice
    if disc_size < DISCLOSURE_MIN_PT - 0.01 or not disc_lines:
        _cookie_fit_error(flavor, "the disclosure would have to shrink below 7 pt")

    cross = cross_contact_line(flavor)
    cross_lines: list[str] = []
    cross_size = 6.5
    if cross:
        cross_choice = _choose_lines(cross, FONT_R, (7, 6.5, 6), content_w, 2)
        if cross_choice is None:
            cross_lines = _wrap(cross.split(), FONT_R, MIN_PT, lambda _i: content_w)
            cross_size = MIN_PT
            if any(_tw(line, FONT_R, cross_size) > content_w + 0.5 for line in cross_lines):
                _cookie_fit_error(flavor, "the cross-contact line is wider than the label")
        else:
            cross_lines, cross_size = cross_choice

    dshs = PRODUCER_LINE
    if _tw(dshs, FONT_B, DSHS_PT) > content_w + 0.5:
        _cookie_fit_error(flavor, "the DSHS line is wider than the label")

    pad = 5
    disc_lead = _lead(disc_size, factor)
    band_h = pad + len(disc_lines) * disc_lead + pad
    band_top = H_PX - band_h
    dshs_lead = _lead(DSHS_PT, factor)
    dshs_top = band_top - COOKIE_GAP - dshs_lead
    if cross_lines:
        cross_lead = _lead(cross_size, factor)
        cross_h = len(cross_lines) * cross_lead
        cross_top = dshs_top - COOKIE_GAP - cross_h
        region_bottom = cross_top - COOKIE_GAP
    else:
        cross_top = None
        region_bottom = dshs_top - COOKIE_GAP

    y = float(COOKIE_TOP)
    logo_y = y
    y = logo_y + logo_h + COOKIE_GAP
    lines: list[dict] = []

    brand_mid = logo_y + logo_h / 2
    brand_baseline = brand_mid + 0.35 * brand_size / PX
    brand_top = brand_baseline - ASCENT * brand_size / PX
    brand_bottom = brand_baseline + DESCENT * brand_size / PX
    lines.append({
        "role": "brand",
        "text": brand,
        "font": FONT_B,
        "size": float(brand_size),
        "x": W_PX - COOKIE_SIDE,
        "baseline": brand_baseline,
        "align": "r",
        "color": (0, 0, 0),
        "top": brand_top,
        "bottom": brand_bottom,
    })

    def take(role, text_lines, font, size, y_pos, align="l", x=COOKIE_SIDE, color=(0, 0, 0)):
        lead = _lead(size, factor)
        placed = []
        cursor = y_pos
        for text in text_lines:
            placed.append(_line_run(role, text, font, size, cursor, x, align, color))
            cursor += lead
        return placed, cursor

    title_runs, y = take("title", title_lines, FONT_B, title_size, y)
    y += COOKIE_GAP
    count_runs, y = take("count", count_lines, FONT_B, count_size, y)
    y += COOKIE_GAP
    contains_runs, y = take("contains", contains_lines, FONT_B, contains_size, y)
    lines.extend(title_runs)
    lines.extend(count_runs)
    lines.extend(contains_runs)

    region_top = y + COOKIE_GAP
    available = region_bottom - region_top
    if available < -0.5:
        _cookie_fit_error(
            flavor,
            "the name, allergens, and disclosure do not fit together",
        )

    ingredients = ingredients_line(flavor)
    ingredient_runs: list[dict] = []
    ingredients_included = False
    if ingredients and available >= _lead(MIN_PT, factor) - 0.5:
        ing_choice = _choose_lines(ingredients, FONT_R, (7, 6.5, 6), content_w, 8)
        if ing_choice is not None:
            ing_lines, ing_size = ing_choice
            needed = len(ing_lines) * _lead(ing_size, factor)
            if needed <= available + 0.5:
                ingredient_runs, _end = take("ingredients", ing_lines, FONT_R, ing_size, region_top)
                ingredients_included = True
    # --- candy cane limited run (Dec 2026) fallback: remove with the block ---
    # in labels/generate_labels.py. Only a flavor that opts in with
    # "tight_ingredients_fallback" and whose ingredients the normal layout
    # above dropped reaches this code. Every existing label prints its
    # ingredients normally, so their output is unchanged.
    if (
        ingredients
        and not ingredients_included
        and flavor.get("tight_ingredients_fallback")
        and len(title_lines) == 1
    ):
        # The longer candy cane list needs 3 lines, a few px too tall at the
        # usual 1.08 line spacing. Retry at 6 pt with single spacing (1.0 x
        # 6 pt, still above the 0.925 em glyph box, so lines do not touch).
        ing_choice = _choose_lines(ingredients, FONT_R, (MIN_PT,), content_w, 8)
        if ing_choice is not None:
            ing_lines, ing_size = ing_choice
            tight = _lead(ing_size, TIGHT_INGREDIENT_FACTOR)
            # The block's drawn height is (n-1) line steps plus the last
            # line's glyph box (0.925 em), not n full steps.
            glyph = (ASCENT + DESCENT) * ing_size / PX
            drawn = (len(ing_lines) - 1) * tight + glyph
            if drawn <= available + COOKIE_GAP - TIGHT_GAP_PX + 0.5:
                # Centre the block in the space between Contains and the
                # cross-contact line, keeping at least TIGHT_GAP_PX.
                span_top = region_top - COOKIE_GAP
                span_bottom = region_bottom + COOKIE_GAP
                cursor = max(
                    span_top + TIGHT_GAP_PX,
                    (span_top + span_bottom - drawn) / 2,
                )
                for text in ing_lines:
                    ingredient_runs.append(
                        _line_run("ingredients", text, FONT_R, ing_size, cursor, COOKIE_SIDE)
                    )
                    cursor += tight
                ingredients_included = True
    # --- end candy cane limited run fallback --------------------------------
    lines.extend(ingredient_runs)

    if cross_lines and cross_top is not None:
        cross_runs, _end = take("cross", cross_lines, FONT_R, cross_size, cross_top)
        lines.extend(cross_runs)
    dshs_runs, _end = take("dshs", [dshs], FONT_B, DSHS_PT, dshs_top)
    lines.extend(dshs_runs)

    disc_y = band_top + pad
    disc_runs, _end = take(
        "disclosure",
        disc_lines,
        FONT_B,
        disc_size,
        disc_y,
        align="c",
        x=W_PX / 2,
        color=(1, 1, 1),
    )
    lines.extend(disc_runs)

    ordered = [
        ("logo", logo_y, logo_y + logo_h),
        ("title", title_runs[0]["top"], title_runs[-1]["bottom"]),
        ("count", count_runs[0]["top"], count_runs[-1]["bottom"]),
        ("contains", contains_runs[0]["top"], contains_runs[-1]["bottom"]),
    ]
    if ingredient_runs:
        ordered.append(("ingredients", ingredient_runs[0]["top"], ingredient_runs[-1]["bottom"]))
    if cross_lines and cross_top is not None:
        ordered.append(("cross", cross_top, cross_top + len(cross_lines) * _lead(cross_size, factor)))
    ordered.append(("dshs", dshs_runs[0]["top"], dshs_runs[-1]["bottom"]))
    ordered.append(("disclosure", disc_runs[0]["top"], disc_runs[-1]["bottom"]))
    for (left_name, _lt, left_bottom), (right_name, right_top, _rb) in zip(ordered, ordered[1:]):
        if left_bottom > right_top + 0.6:
            _cookie_fit_error(flavor, f"{left_name} overlaps {right_name}")

    if brand_bottom > logo_y + logo_h + 0.6 or brand_top < logo_y - 0.6:
        _cookie_fit_error(flavor, "the business name does not sit in the logo strip")
    if disc_runs[-1]["bottom"] > H_PX + 0.6 or disc_runs[0]["top"] < band_top - 0.6:
        _cookie_fit_error(flavor, "the disclosure does not sit in the bottom band")

    return {
        "lines": lines,
        "logo_rects": logo_rects,
        "logo_x": COOKIE_SIDE,
        "logo_y": logo_y,
        "logo_w": logo_w,
        "logo_h": logo_h,
        "band": {"x": 0, "y": band_top, "w": W_PX, "h": band_h},
        "ingredients_included": ingredients_included,
        "size": pack_size,
        "count": pack_count,
        "title": title,
        "count_line": count_text,
        "contains": contains,
    }


def draw_cookie_label(c: canvas.Canvas, flavor: dict, *, size=None, count=None) -> dict:
    """Draw one cookie label at the canvas origin. The page is 288×144 pt."""
    plan = cookie_label_plan(flavor, size=size, count=count)
    band = plan["band"]
    _rect(c, band["x"], band["y"], band["w"], band["h"])
    for rx, ry, rw, rh in plan["logo_rects"]:
        _rect(c, plan["logo_x"] + rx, plan["logo_y"] + ry, rw, rh)
    for line in plan["lines"]:
        _text(
            c,
            line["x"],
            line["baseline"],
            line["text"],
            line["font"],
            line["size"],
            line["align"],
            line["color"],
        )
    return plan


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


def _packing_meta(slip: dict) -> str:
    """Fulfillment, market name, and date, in that order.

    Fulfillment is printed as stored on the slip (Pickup, Delivery, or
    Market). The market name is added when the slip has one.
    """
    fulfillment = (slip.get("fulfillment") or "").strip()
    market = (slip.get("market") or "").strip()
    when = abbrev_when(slip.get("when") or "")
    parts: list[str] = []
    if fulfillment:
        parts.append(fulfillment.upper())
    if market and market.casefold() not in fulfillment.casefold():
        parts.append(market)
    if when:
        parts.append(when)
    return "  ·  ".join(parts)


def _packing_context(slip: dict) -> dict:
    slip = slip or {}
    name = (slip.get("name") or "Customer").strip() or "Customer"
    display_name = name.upper()
    order_number = (slip.get("order_number") or "").strip()
    source_lines = [
        str(line).strip() for line in (slip.get("lines") or []) if str(line).strip()
    ]
    inner_l = PACK_MARGIN
    inner_r = W_PX - PACK_MARGIN
    logo_rects, logo_w, logo_h = _thermal_logo()
    matrix: list[list[bool]] | None = None
    qr_px = 0
    module = QR_MODULE_PX
    if order_number:
        matrix = _qr_matrix(order_number, None)
        module = max(4, PACK_QR_TARGET_PX // len(matrix))
        qr_px = len(matrix) * module
    qr_x = inner_r - qr_px if matrix else inner_r
    inner_w = inner_r - inner_l

    def wrap_full(text: str) -> list[str]:
        lines = _wrap(text.split(), FONT_B, PACK_ITEM_PT, lambda _i: inner_w)
        for line in lines:
            if _tw(line, FONT_B, PACK_ITEM_PT) > inner_w + 0.5:
                _pack_fit_error(display_name, f"item {text!r} is wider than the label")
        return lines or [""]

    return {
        "display_name": display_name,
        "order_number": order_number,
        "meta": _packing_meta(slip),
        "groups": [wrap_full(line) for line in source_lines],
        "inner_l": inner_l,
        "inner_r": inner_r,
        "inner_w": inner_w,
        "logo_rects": logo_rects,
        "logo_w": logo_w,
        "logo_h": logo_h,
        "matrix": matrix,
        "module": module,
        "qr_px": qr_px,
        "qr_x": qr_x,
        "item_lead": _lead(PACK_ITEM_PT, 1.2),
        "item_limit": H_PX - PACK_MARGIN,
    }


def _header_blocks(ctx: dict, marker: str | None) -> list[tuple[str, float, float]]:
    blocks: list[tuple[str, float, float]] = []
    if BUSINESS_NAME:
        blocks.append((BUSINESS_NAME.upper(), PACK_KICKER_PT, 1.12))
    if ctx["order_number"]:
        blocks.append((ctx["order_number"], PACK_ORDER_PT, 1.08))
    if marker:
        blocks.append((marker, PACK_META_PT, 1.1))
    blocks.append((ctx["display_name"], PACK_NAME_PT, 1.06))
    if ctx["meta"]:
        blocks.append((ctx["meta"], PACK_META_PT, 1.1))
    return blocks


def _layout_packing_header(ctx: dict, marker: str | None) -> dict:
    """Header ops plus the item band. marker is '1 of 2', or None."""
    display_name = ctx["display_name"]
    inner_l = ctx["inner_l"]
    inner_r = ctx["inner_r"]
    logo_h = ctx["logo_h"]
    logo_w = ctx["logo_w"]
    matrix = ctx["matrix"]
    qr_px = ctx["qr_px"]
    qr_x = ctx["qr_x"]
    gap = 12
    item_lead = ctx["item_lead"]
    item_limit = ctx["item_limit"]

    def avail_at(y_top: float) -> tuple[float, float]:
        x0 = float(inner_l)
        right = float(inner_r)
        if y_top < PACK_MARGIN + logo_h + 2:
            x0 = inner_l + logo_w + gap
        if matrix and y_top < PACK_MARGIN + qr_px + 2:
            right = qr_x - gap
        return x0, max(0.0, right - x0)

    ops: list[tuple] = []
    cur = float(PACK_MARGIN)
    for text, size, lead_factor in _header_blocks(ctx, marker):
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
    if item_top + item_lead > item_limit:
        _pack_fit_error(display_name, "the name and order number use the whole label")
    return {
        "ops": ops,
        "rule_y": rule_y,
        "item_top": item_top,
        "room": item_limit - item_top,
    }


def _groups_height(groups: list[list[str]], item_lead: float) -> float:
    return sum(len(group) for group in groups) * item_lead


def _chunk_groups(
    groups: list[list[str]], room: float, item_lead: float, name: str
) -> list[list[list[str]]]:
    """Split whole line items across pages. One item that cannot fit is an error."""
    if not groups:
        return [[]]
    pages: list[list[list[str]]] = []
    start = 0
    total = len(groups)
    while start < total:
        visual = 0
        end = start
        while end < total:
            nxt = visual + len(groups[end])
            if nxt * item_lead <= room + 0.01:
                visual = nxt
                end += 1
            else:
                break
        if end == start:
            _pack_fit_error(
                name,
                "an item does not fit on one packing label at the minimum type size",
            )
        pages.append(groups[start:end])
        start = end
    return pages


def _paint_packing_page(c: canvas.Canvas, ctx: dict, laid: dict, groups: list) -> None:
    inner_l = ctx["inner_l"]
    c.setFillColorRGB(0, 0, 0)
    for rx, ry, rw, rh in ctx["logo_rects"]:
        _rect(c, inner_l + rx, PACK_MARGIN + ry, rw, rh)
    if ctx["matrix"] is not None:
        _draw_qr(c, ctx["matrix"], ctx["qr_x"], PACK_MARGIN, ctx["module"])
    for op in laid["ops"]:
        _, x, baseline, text, font, size = op
        _text(c, x, baseline, text, font, size)
    _rect(c, inner_l, laid["rule_y"], ctx["inner_w"], PACK_RULE)
    y = laid["item_top"]
    for group in groups:
        for line in group:
            _text(c, inner_l, y + PACK_ITEM_PT / PX * 0.86, line, FONT_B, PACK_ITEM_PT)
            y += ctx["item_lead"]


def draw_packing_label(c: canvas.Canvas, slip: dict) -> int:
    """Draw packing labels for one order. Returns how many pages were drawn.

    The caller has already opened the first page. Further pages call showPage.
    An order that fits is one label with no page marker. A longer order
    continues on the next label, each marked "1 of 2", and each repeats the
    customer name and order number. Type stays at the packing sizes (9 pt
    and up). Fulfillment is printed as stored on the slip: Pickup, Delivery,
    or Market, plus the market name when the slip has one.
    """
    ctx = _packing_context(slip)
    groups = ctx["groups"]
    lead = ctx["item_lead"]
    plain = _layout_packing_header(ctx, None)
    if _groups_height(groups, lead) <= plain["room"] + 0.01:
        _paint_packing_page(c, ctx, plain, groups)
        return 1

    probe = _layout_packing_header(ctx, "1 of 2")
    chunks = _chunk_groups(groups, probe["room"], lead, ctx["display_name"])
    total = len(chunks)
    if total < 2:
        _pack_fit_error(ctx["display_name"], "the items do not fit on a packing label")
    widest = _layout_packing_header(ctx, f"{total} of {total}")
    if widest["room"] + 0.01 < probe["room"]:
        chunks = _chunk_groups(groups, widest["room"], lead, ctx["display_name"])
        total = len(chunks)
        if total < 2:
            _pack_fit_error(
                ctx["display_name"], "the items do not fit on a packing label"
            )
    for index, chunk in enumerate(chunks, start=1):
        if index > 1:
            c.showPage()
        laid = _layout_packing_header(ctx, f"{index} of {total}")
        if _groups_height(chunk, lead) > laid["room"] + 0.01:
            _pack_fit_error(
                ctx["display_name"],
                "a continuation label cannot hold its items",
            )
        _paint_packing_page(c, ctx, laid, chunk)
    return total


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


def build_labels_pdf(
    qty_by_cookie_id,
    title=None,
    extra_flavors=None,
    order_slips=None,
    size=None,
    count=None,
) -> bytes:
    """Packing labels first, then cookie labels (one page each).

    Paid-order slips come first, then the cookie labels. An order that does
    not fit continues on the next packing label ("1 of 2") before the next
    order. Labels are not interleaved per order. size and count apply to
    cookie labels only. With no size or count, cookie labels read Regular, 1 ct.
    """
    extra_flavors = extra_flavors or {}
    order_slips = order_slips or []
    pack_size = normalize_size(size)
    pack_count = resolve_count(count, pack_size)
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
            draw_cookie_label(
                pdf,
                payload,
                size=pack_size,
                count=pack_count,
            )
    pdf.save()
    return buf.getvalue()
