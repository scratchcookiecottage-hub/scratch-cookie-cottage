import json
import os
from datetime import date
from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _iso_date_list(name: str, default: list) -> list:
    """Comma-separated ISO dates from env var `name`.

    Unset -> `default`. Set but empty -> []. Entries that are not valid ISO
    dates (YYYY-MM-DD) are ignored. Result is de-duplicated and sorted.
    """
    raw = os.environ.get(name)
    items = list(default) if raw is None else raw.split(",")
    out = set()
    for item in items:
        item = str(item).strip()
        if not item:
            continue
        try:
            out.add(date.fromisoformat(item).isoformat())
        except ValueError:
            continue
    return sorted(out)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")

    TIMEZONE = os.getenv("TIMEZONE", "America/Chicago")
    # Weekly order cutoff: after this instant, that week's market Sunday cannot be ordered.
    # Wednesday=2, hour/minute local to TIMEZONE (CST/CDT for America/Chicago).
    CUTOFF_WEEKDAY = _int("CUTOFF_WEEKDAY", 2)  # Wednesday
    CUTOFF_HOUR = _int("CUTOFF_HOUR", 23)
    CUTOFF_MINUTE = _int("CUTOFF_MINUTE", 59)
    # How many weeks ahead market dates are offered on the order page
    PICKUP_WEEKS_AHEAD = _int("PICKUP_WEEKS_AHEAD", 8)

    # Market pickup is the ONLY way to order. These are the Sundays the bakery is
    # at the Triangle Farmers Market (ISO dates, Sundays only; anything else is
    # ignored). Customers can only order for a date listed here that is still open
    # under the Wednesday cutoff below. EXTEND THIS LIST to open more dates: after
    # the last date the order page shows "next market dates coming soon" and takes
    # no orders. Past dates drop off automatically. Override with
    # MARKET_SUNDAY_DATES in .env (comma-separated, e.g. 2026-12-13,2026-12-20,
    # 2027-01-10); set it to an empty value for no dates (ordering closed).
    MARKET_SUNDAY_DATES = _iso_date_list(
        "MARKET_SUNDAY_DATES", ["2026-12-06", "2026-12-13", "2026-12-20"]
    )

    # Market details. Pickup only, card only, no sampling.
    SUNDAY_MARKET = {
        "name": "Triangle Farmers Market",
        "place": "Triangle Commons Pocket Park",
        "address": "722 W. 46th St., Austin, TX 78751",
        "near": "near 45th and Guadalupe",
        "hours": "10am–2pm",
        "rules": ["Pickup only", "Card only", "No sampling"],
        "starts": "November 15, 2026",
        "starts_iso": "2026-11-15",
        "maps_url": "https://www.google.com/maps/search/?api=1&query=722+W+46th+St,+Austin,+TX+78751",
    }

    # Individual cookie, half-dozen (6-pack), and single-flavor minis pack prices in cents
    PRICE_INDIVIDUAL_CENTS = _int("PRICE_INDIVIDUAL_CENTS", 400)  # $4.00
    PRICE_SIX_PACK_CENTS = _int("PRICE_SIX_PACK_CENTS", 2200)  # $22.00
    PRICE_MINIS_PACK_CENTS = _int("PRICE_MINIS_PACK_CENTS", 1000)  # $10.00
    # Mini cookies in one pack. One flavor per pack — customers do not mix flavors.
    MINIS_PER_PACK = 8
    # Flavor photos on the Minis Packs order-form rows. Each flavor shows its
    # dedicated minis photo (img_minis in cookie_catalog), or its catalog
    # image when it has none. Hard-coded here: no environment variable
    # overrides it.
    SHOW_MINIS_PHOTOS = True

    STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
    STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY", "").strip()
    STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")

    ADMIN_NOTIFY_EMAIL = os.getenv("ADMIN_NOTIFY_EMAIL", "").strip()
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
    SMTP_PORT = _int("SMTP_PORT", 587)
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
    SMTP_FROM = os.getenv("SMTP_FROM", "").strip()

    PUSH_REGISTER_SECRET = os.getenv("PUSH_REGISTER_SECRET", "").strip()
    FIREBASE_CREDENTIALS = os.getenv("FIREBASE_CREDENTIALS", "").strip()

    # Merch (Printify Pop-Up Store) — available 24/7 via third party
    PRINTIFY_SHOP_URL = os.getenv(
        "PRINTIFY_SHOP_URL",
        "https://scratchcookiecottage.printify.me/",
    ).rstrip("/") + "/"
    # Optional: deep Printify API (product catalog / order submit). Leave blank to link out only.
    PRINTIFY_API_TOKEN = os.getenv("PRINTIFY_API_TOKEN", "").strip()
    PRINTIFY_SHOP_ID = os.getenv("PRINTIFY_SHOP_ID", "").strip()

    # Public brand / contact (no street address — Texas cottage food uses DSHS ID)
    CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "scratchcookiecottage@gmail.com").strip()
    INSTAGRAM_HANDLE = os.getenv("INSTAGRAM_HANDLE", "").strip().lstrip("@")
    # Facebook defaults without .env
    FACEBOOK_URL = os.getenv("FACEBOOK_URL", "").strip()
    FACEBOOK_PAGE = os.getenv("FACEBOOK_PAGE", "").strip().lstrip("@").lstrip("/")
    FACEBOOK_DEFAULT_URL = "https://www.facebook.com/ScratchCookieCottage"
    DSHS_ID = os.getenv("DSHS_ID", "17384").strip()
    BUSINESS_LOCALITY = os.getenv("BUSINESS_LOCALITY", "West Lake Hills").strip()
    BUSINESS_REGION = os.getenv("BUSINESS_REGION", "TX").strip()
    TAGLINE = ""
    # Public pickup note (footer etc.). {dates} is e.g. "Sundays Dec 13 and 20".
    PICKUP_NOTE_MARKET_DATES = (
        "Pickup only at the Triangle Farmers Market on {dates}, 10am-2pm, "
        "Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751. "
        "Card only, no sampling."
    )
    # Used while no market Sundays are listed ahead.
    PICKUP_NOTE = (
        "Pickup only at the Triangle Farmers Market, Sundays 10am-2pm, "
        "Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751. "
        "Card only, no sampling. Next market dates are coming soon."
    )
    COTTAGE_FOOD_DISCLOSURE = (
        "THIS PRODUCT WAS PRODUCED IN A PRIVATE RESIDENCE THAT IS NOT "
        "SUBJECT TO GOVERNMENTAL LICENSING OR INSPECTION."
    )

    # Story page — replace paragraphs when the owner supplies the origin story.
    STORY_HEADLINE = os.getenv(
        "STORY_HEADLINE",
        "Baked in a cottage kitchen, from scratch.",
    ).strip()
    STORY_PARAGRAPHS = [
        "Scratch Cookie Cottage is a small-batch bakery in the Austin / West Lake Hills area. Every cookie is mixed, scooped, and baked from scratch — no mixes, no shortcuts.",
        "We keep the menu focused: brown-butter chocolate chip, macadamia white chocolate, salted caramel chocolate pecan, and our savory-sweet White Miso Peanut Butter. When the season calls for it, a fifth cookie rotates through.",
        "Order online anytime for pickup at the Triangle Farmers Market (Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751, near 45th and Guadalupe, Sundays 10am–2pm). Pickup only, card only, no sampling. Orders for each Sunday close Wednesday 11:59 PM Central — after that, pick the next market date and we’ll bake for you.",
    ]
    # /story pickup paragraph (replaces the default paragraph above), chosen by
    # story_paragraphs(). {dates} is e.g. "Sundays Dec 13 and 20".
    STORY_PICKUP_PARAGRAPH_MARKET_DATES = (
        "Order online anytime for pickup at the Triangle Farmers Market on {dates} (10am-2pm, Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751). Pickup only, card only, no sampling. Orders for each Sunday close Wednesday 11:59 PM Central — after that, pick the next market date and we’ll bake for you."
    )
    # No market Sundays listed ahead.
    STORY_PICKUP_PARAGRAPH_COMING_SOON = (
        "We sell by pickup at the Triangle Farmers Market, Sundays 10am-2pm (Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751; pickup only, card only, no sampling). The next market dates are coming soon — check back here or follow us on Instagram."
    )
    # Extra photos for /story. Paths relative to static/. Empty = use catalog cookie photos.
    STORY_IMAGES = []

    # /markets is built from MARKET_SUNDAY_DATES by market_cards() below.

    DATABASE_PATH = os.getenv(
        "DATABASE_PATH",
        os.path.join(os.path.dirname(__file__), "data", "orders.db"),
    )

    # Content factory ↔ admin (same secret the factory uses to push shots)
    FACTORY_SECRET = os.getenv("FACTORY_SECRET", "").strip() or os.getenv(
        "PUSH_REGISTER_SECRET", ""
    ).strip()
    FACTORY_DRIVE_DROP_FOLDER_ID = os.getenv(
        "FACTORY_DRIVE_DROP_FOLDER_ID",
        "1U9G8Ajl5yfXHlzpwLd9iKY1M6tMEBRGl",
    ).strip()
    FACTORY_DRIVE_DROP_URL = os.getenv(
        "FACTORY_DRIVE_DROP_URL",
        "https://drive.google.com/drive/folders/1U9G8Ajl5yfXHlzpwLd9iKY1M6tMEBRGl",
    ).strip()
    FACTORY_SHOTS_DOC_ID = os.getenv(
        "FACTORY_SHOTS_DOC_ID",
        "1OrB2p3p2OdTih9LBm80MdNOscDEkgrX-Xry-bP8OCdY",
    ).strip()
    FACTORY_SHOTS_DOC_URL = os.getenv(
        "FACTORY_SHOTS_DOC_URL",
        "https://docs.google.com/document/d/1OrB2p3p2OdTih9LBm80MdNOscDEkgrX-Xry-bP8OCdY/edit",
    ).strip()
    GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()

    @classmethod
    def google_service_account_paths(cls) -> list:
        home = os.path.expanduser("~")
        here = os.path.dirname(os.path.abspath(__file__))
        return [
            cls.GOOGLE_SERVICE_ACCOUNT_FILE,
            os.path.join(here, "secrets", "google-sa.json"),
            os.path.join(home, "google-sa.json"),
            os.path.join(home, "scratch-cookie-cottage", "secrets", "google-sa.json"),
            "/home/scratchcookiecottage/google-sa.json",
            "/home/scratchcookiecottage/scratch-cookie-cottage/secrets/google-sa.json",
        ]

    @classmethod
    def google_service_account_info(cls) -> dict | None:
        raw = cls.GOOGLE_SERVICE_ACCOUNT_JSON
        if raw:
            return json.loads(raw)
        for path in cls.google_service_account_paths():
            if path and os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    return json.load(fh)
        return None

    @classmethod
    def stripe_enabled(cls) -> bool:
        return bool(cls.STRIPE_SECRET_KEY and cls.STRIPE_PUBLISHABLE_KEY)

    @classmethod
    def printify_api_enabled(cls) -> bool:
        return bool(cls.PRINTIFY_API_TOKEN and cls.PRINTIFY_SHOP_ID)

    @classmethod
    def instagram_url(cls) -> str:
        handle = cls.INSTAGRAM_HANDLE
        if not handle:
            return ""
        return f"https://www.instagram.com/{handle}/"

    @classmethod
    def facebook_url(cls) -> str:
        raw = cls.FACEBOOK_URL or cls.FACEBOOK_PAGE or cls.FACEBOOK_DEFAULT_URL
        raw = (raw or "").strip()
        if not raw:
            return ""
        if raw.startswith(("http://", "https://")):
            return raw.rstrip('/')
        return f"https://www.facebook.com/{raw.lstrip('@').lstrip('/')}"


    @classmethod
    def pickup_note(cls, market_dates: str = "") -> str:
        """market_dates: label for the upcoming market Sundays ('' = none)."""
        if market_dates:
            return cls.PICKUP_NOTE_MARKET_DATES.format(dates=market_dates)
        return cls.PICKUP_NOTE

    @classmethod
    def story_paragraphs(cls, market_dates: str = "") -> list:
        paragraphs = list(cls.STORY_PARAGRAPHS or [])
        if market_dates:
            replacement = cls.STORY_PICKUP_PARAGRAPH_MARKET_DATES.format(
                dates=market_dates
            )
        else:
            replacement = cls.STORY_PICKUP_PARAGRAPH_COMING_SOON
        return [
            replacement if ("Sunday" in p or "Triangle" in p) else p
            for p in paragraphs
        ]

    @classmethod
    def market_cards(cls, market_dates: str = "") -> list:
        """Cards for /markets: one card for the upcoming market Sundays
        ([] when none are upcoming)."""
        if not market_dates:
            return []
        market = cls.SUNDAY_MARKET
        return [
            {
                "name": market["name"],
                "area": f"{market['place']}, {market['address']}",
                "when": f"{market_dates}, 10am-2pm",
                "maps_url": market["maps_url"],
                "notes": (
                    "Pickup only, card only, no sampling. Order online and "
                    "pick up your cookies at the market. Orders for each "
                    "Sunday close Wednesday 11:59 PM Central."
                ),
                "active": True,
            }
        ]

    @classmethod
    def cookie_catalog(cls) -> dict:
        """id -> display name, description, image urls"""
        return {
            "chocolate_chip": {
                "name": "Brown Butter Chocolate Chip",
                "description": "Rich, nutty brown butter with classic chocolate chips. Soft centers, golden edges.",
                "img_default": "images/chocolate_chip.jpg",
                "img_hover": "images/chocolate_chip_alt.jpg",
                "img_minis": "images/minis/cc.jpg",
                "img_minis_alt": (
                    "Overhead view of mini brown butter chocolate chip "
                    "cookies with large dark chocolate chunks and flaky sea "
                    "salt piled on a white plate, Scratch Cookie Cottage "
                    "Austin"
                ),
                "img_alt": (
                    "Overhead view of a brown butter chocolate chip cookie "
                    "with dark chocolate pools and flaky sea salt on a white "
                    "plate, Scratch Cookie Cottage Austin"
                ),
                "img_hover_alt": (
                    "Brown butter chocolate chip cookie with dark chocolate "
                    "pools and flaky sea salt on a white plate, Scratch Cookie "
                    "Cottage Austin"
                ),
            },
            "macadamia": {
                "name": "Macadamia White Chocolate",
                "description": "Buttery macadamia nuts and smooth white chocolate in every bite.",
                "img_default": "images/macadamia.jpg",
                "img_hover": "images/macadamia_alt.jpg",
                "img_minis": "images/minis/macadamia.jpg",
                "img_minis_alt": (
                    "Overhead view of mini macadamia white chocolate cookies "
                    "with macadamia nuts, white chocolate chunks, and flaky "
                    "sea salt piled on a white plate, Scratch Cookie Cottage "
                    "Austin"
                ),
            },
            "salted_caramel": {
                "name": "Salted Caramel Chocolate Pecan",
                "description": "Gooey caramel, chocolate, and toasted pecans with a kiss of sea salt.",
                "img_default": "images/salted_caramel.jpg",
                "img_minis": "images/minis/salted_caramel.jpg",
                "img_minis_alt": (
                    "Overhead view of mini salted caramel chocolate pecan "
                    "cookies with dark chocolate chunks, chopped pecans, and "
                    "flaky sea salt piled on a white plate, Scratch Cookie "
                    "Cottage Austin"
                ),
                "img_alt": (
                    "Overhead view of a salted caramel chocolate pecan cookie "
                    "with pecan halves, pools of caramel, dark chocolate "
                    "chunks, and flaky sea salt on a white background, "
                    "Scratch Cookie Cottage Austin"
                ),
            },
            "peanut_butter": {
                "name": "White Miso Peanut Butter",
                "description": "Creamy peanut butter with a gentle savory depth from white miso.",
                "img_default": "images/peanut_butter.jpg",
                "img_minis": "images/minis/peanut_butter.jpg",
                "img_minis_alt": (
                    "Overhead view of mini white miso peanut butter cookies "
                    "with fork-pressed tops and flaky sea salt on a white "
                    "plate, Scratch Cookie Cottage Austin"
                ),
                "img_alt": (
                    "White miso peanut butter cookie with a cracked top and "
                    "flaky sea salt on a white plate, Scratch Cookie Cottage "
                    "Austin"
                ),
            },
        }
