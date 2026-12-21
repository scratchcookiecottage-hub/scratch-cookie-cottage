import os
import secrets
from datetime import date, datetime
from functools import wraps
from io import BytesIO

import stripe
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from blog import (
    append_images_to_body,
    delete_post,
    get_post,
    list_posts,
    save_images,
    save_post,
)
from config import Config
from seo_overrides import (
    HERO_ALT,
    HERO_DIMS,
    HOME_FEATURED,
    POST_ANSWER,
    POST_SEO,
    POST_UPDATED,
    RELATED,
    page_faq,
)
from db import (
    ORDER_STATUSES,
    SEASONAL_ID,
    TERMINAL_STATUSES,
    add_seasonal_image,
    aggregate_cookie_counts,
    aggregate_minis_counts,
    aggregate_product_summary,
    clear_finished_orders,
    create_order,
    delete_seasonal_image,
    get_order_by_id,
    get_order_by_number,
    get_order_by_stripe_session,
    get_factory_shots,
    get_seasonal,
    init_db,
    list_batch_weeks,
    list_orders,
    list_push_tokens,
    restore_cleared_orders,
    save_push_token,
    save_factory_shots,
    save_seasonal,
    seasonal_label_flavor,
    seasonal_upload_dir,
    set_order_status,
    store_catalog,
    update_order_payment,
)
from notify import notify_new_order, send_admin_push, send_inquiry_email
from security import apply_security, safe_equal, too_many
from order_window import (
    batch_pickup_dates,
    batch_week_from_pickup_date,
    batch_week_label,
    cutoff_display,
    format_pickup_date,
    fulfillment_batch_week,
    is_pickup_date_available,
    is_market_sunday,
    list_pickup_slots,
    DELIVERY_FULFILLMENT,
    market_active,
    market_dates_label,
    next_open_delivery_date,
    now_local,
    same_week_status,
    window_status,
)

app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 120 * 1024 * 1024
apply_security(app)


@app.errorhandler(400)
def handle_400(err):
    flash(getattr(err, "description", None) or "That request could not be completed.", "error")
    return redirect(request.referrer or url_for("index"))


@app.before_request
def seo_redirects():
    """Send duplicate URL variants to the one canonical URL (301).

    - /home: Google has crawled this old path from the home page and gets a 404.
    - A trailing slash (/order/, /blog/, /story/) currently 404s; send it to /order etc.
    Only GET/HEAD, and never the admin, API or static paths, so forms and payments
    are untouched.
    """
    if request.method not in ("GET", "HEAD"):
        return None
    path = request.path
    if path == "/home":
        target = "/"
    elif (
        len(path) > 1
        and path.endswith("/")
        and not path.startswith(("/admin", "/api", "/static", "/stripe"))
    ):
        target = path.rstrip("/") or "/"
    else:
        return None
    if request.query_string:
        target += "?" + request.query_string.decode("utf-8", "ignore")
    return redirect(target, code=301)

if Config.stripe_enabled():
    stripe.api_key = Config.STRIPE_SECRET_KEY


def money(cents: int) -> str:
    return f"${cents / 100:.2f}"


app.jinja_env.filters["money"] = money
app.jinja_env.filters["pickup_date_fmt"] = format_pickup_date
app.jinja_env.globals["batch_week_label"] = batch_week_label
app.jinja_env.globals["cutoff_display"] = cutoff_display
app.jinja_env.globals["stripe_enabled"] = Config.stripe_enabled
app.jinja_env.globals["printify_shop_url"] = Config.PRINTIFY_SHOP_URL


# Instagram profile linked from the live /links page; used for schema sameAs when
# INSTAGRAM_HANDLE is not set in the environment.
INSTAGRAM_PROFILE_URL = "https://www.instagram.com/scratchcookiecottage/"


def _is_market_iso(iso) -> bool:
    """Is this ISO date string one of the market Sundays (market pickup only)?"""
    try:
        return is_market_sunday(date.fromisoformat(iso or ""))
    except ValueError:
        return False


@app.context_processor
def inject_globals():
    _, msg = window_status()
    sw = same_week_status()
    # Legacy market dates: always "" for public copy now (Sunday delivery only).
    market_dates = ""
    fulfillment_phrase = "Sunday local delivery in Austin and West Lake Hills"
    og_image = Config.PUBLIC_BASE_URL + "/static/images/chocolate_chip.jpg"
    logo_url = Config.PUBLIC_BASE_URL + "/static/images/logo.png"
    home_url = Config.PUBLIC_BASE_URL + "/"
    # Only facts that are already public on the site: name, URL, e-mail, the
    # Austin / West Lake Hills service area and the social profiles. No street
    # address, phone, hours or ratings (none are published; do not invent them).
    bakery_ld = {
        "@context": "https://schema.org",
        "@type": "Bakery",
        "@id": Config.PUBLIC_BASE_URL + "/#bakery",
        "name": "Scratch Cookie Cottage",
        "description": (
            "Small-batch, from-scratch cookies baked in a cottage kitchen in the "
            "Austin / West Lake Hills area of Texas."
        ),
        "url": home_url,
        "email": Config.CONTACT_EMAIL,
        "image": logo_url,
        "logo": logo_url,
        "priceRange": "$",
        "address": {
            "@type": "PostalAddress",
            "addressLocality": Config.BUSINESS_LOCALITY,
            "addressRegion": Config.BUSINESS_REGION,
            "addressCountry": "US",
        },
        "areaServed": [
            {"@type": "City", "name": "Austin"},
            {"@type": "City", "name": "West Lake Hills"},
        ],
        "sameAs": list(
            dict.fromkeys(
                u
                for u in (
                    Config.instagram_url() or INSTAGRAM_PROFILE_URL,
                    Config.facebook_url(),
                )
                if u
            )
        ),
    }
    website_ld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": Config.PUBLIC_BASE_URL + "/#website",
        "name": "Scratch Cookie Cottage",
        "alternateName": ["scratchcookiecottage.com"],
        "url": home_url,
        "publisher": {"@id": Config.PUBLIC_BASE_URL + "/#bakery"},
    }
    ctx = {
        # order_open: Sunday delivery is offered on rolling Sundays, so always open.
        "order_open": True,
        "window_message": msg,
        "same_week_open": sw["same_week_open"],
        "business_name": "Scratch Cookie Cottage",
        "tagline": Config.TAGLINE,
        "catalog": store_catalog(),
        "price_individual": Config.PRICE_INDIVIDUAL_CENTS,
        "price_six_pack": Config.PRICE_SIX_PACK_CENTS,
        "price_minis_pack": Config.PRICE_MINIS_PACK_CENTS,
        "minis_per_pack": Config.MINIS_PER_PACK,
        "show_minis_photos": Config.SHOW_MINIS_PHOTOS,
        "delivery_min": Config.DELIVERY_MIN_CENTS,
        "delivery_fee": Config.DELIVERY_FEE_CENTS,
        "delivery_zips": Config.DELIVERY_ZIPS,
        "contact_email": Config.CONTACT_EMAIL,
        "instagram_handle": Config.INSTAGRAM_HANDLE,
        "instagram_url": Config.instagram_url(),
        "facebook_url": Config.facebook_url(),
        "pickup_note": Config.pickup_note(market_dates),
        "sunday_market": Config.SUNDAY_MARKET,
        # market_active / market_dates_active: always False (no more farmers
        # markets for the rest of 2026; Sunday local delivery only).
        "market_active": market_active(),
        "market_dates_active": False,
        "market_dates": market_dates,
        "market_dates_amp": market_dates_label(joiner="&"),
        "market_hours": "10am-2pm",
        "fulfillment_phrase": fulfillment_phrase,
        "is_market_date": lambda iso: _is_market_iso(iso),
        "dshs_id": Config.DSHS_ID,
        "cottage_food_disclosure": Config.COTTAGE_FOOD_DISCLOSURE,
        "public_base_url": Config.PUBLIC_BASE_URL,
        "og_image": og_image,
        "ld_json": bakery_ld,
        "website_ld": website_ld,
    }
    faq = page_faq(request.path, {**ctx, "money": money})
    ctx["page_faq"] = faq
    ctx["faq_ld"] = (
        {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": ans},
                }
                for q, ans in faq
            ],
        }
        if faq
        else None
    )
    return ctx


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)

    return wrapper


def parse_qty_form(prefix: str) -> dict[str, int]:
    """Read qty fields named {prefix}_{cookie_id}."""
    catalog = store_catalog()
    items = {}
    for cookie_id in catalog:
        raw = request.form.get(f"{prefix}_{cookie_id}", "0") or "0"
        try:
            qty = int(raw)
        except ValueError:
            qty = 0
        if qty < 0:
            qty = 0
        if qty > 100:
            qty = 100
        if qty > 0:
            items[cookie_id] = qty
    return items


def build_line_items(
    singles: dict[str, int],
    pack: dict[str, int],
    minis: dict[str, int] | None = None,
) -> tuple[list[dict], int, list[str]]:
    """
    Build order line items from individual cookies, a build-your-own 6-pack mix,
    and single-flavor minis packs.

    Pack rules: total cookies across flavors must be 0 or a multiple of 6.
    Each complete set of 6 cookies = one six-pack at PRICE_SIX_PACK_CENTS.

    Minis: one flavor per pack (no mixing). Each pack is MINIS_PER_PACK mini
    cookies at PRICE_MINIS_PACK_CENTS. Quantity is the number of packs.

    Returns (lines, subtotal_cents, errors).
    """
    catalog = store_catalog()
    errors: list[str] = []
    lines: list[dict] = []
    subtotal = 0
    minis = minis or {}

    pack_total = sum(pack.values())
    if pack_total > 0 and pack_total % 6 != 0:
        errors.append(
            f"Build-your-own 6-pack must total a multiple of 6 cookies "
            f"(you selected {pack_total})."
        )

    single_total = sum(singles.values())
    minis_total = sum(qty for qty in minis.values() if qty > 0)
    if single_total == 0 and pack_total == 0 and minis_total == 0:
        errors.append(
            "Please add individual cookies, a 6-pack, and/or a minis pack."
        )

    if errors:
        return [], 0, errors

    # Individual cookies
    for cookie_id, qty in singles.items():
        info = catalog[cookie_id]
        unit = Config.PRICE_INDIVIDUAL_CENTS
        line_total = unit * qty
        subtotal += line_total
        lines.append(
            {
                "id": f"single_{cookie_id}",
                "cookie_id": cookie_id,
                "kind": "single",
                "name": f"{info['name']} (individual)",
                "qty": qty,
                "cookies_per_unit": 1,
                "unit_price_cents": unit,
                "line_total_cents": line_total,
            }
        )

    # Six-pack: store flavor allocation (qty = cookie count) + one fee line per pack
    if pack_total > 0:
        packs = pack_total // 6
        pack_price = Config.PRICE_SIX_PACK_CENTS
        pack_fee_total = pack_price * packs
        subtotal += pack_fee_total

        for cookie_id, qty in pack.items():
            info = catalog[cookie_id]
            lines.append(
                {
                    "id": f"pack_{cookie_id}",
                    "cookie_id": cookie_id,
                    "kind": "six_pack_cookie",
                    "name": f"{info['name']} (in 6-pack)",
                    "qty": qty,
                    "cookies_per_unit": 1,
                    "unit_price_cents": 0,
                    "line_total_cents": 0,
                }
            )

        lines.append(
            {
                "id": "six_pack",
                "cookie_id": None,
                "kind": "six_pack_fee",
                "name": f"Build-your-own 6-pack × {packs}",
                "qty": packs,
                "cookies_per_unit": 0,
                "unit_price_cents": pack_price,
                "line_total_cents": pack_fee_total,
                "pack_mix": pack,
            }
        )

    # Minis packs: one flavor per pack. cookies_per_unit stays 0 so these
    # are not added to the full-size bake count.
    per_pack = Config.MINIS_PER_PACK
    minis_price = Config.PRICE_MINIS_PACK_CENTS
    for cookie_id, qty in minis.items():
        if qty <= 0:
            continue
        info = catalog[cookie_id]
        line_total = minis_price * qty
        subtotal += line_total
        lines.append(
            {
                "id": f"minis_{cookie_id}",
                "cookie_id": cookie_id,
                "kind": "minis_pack",
                "name": f"{info['name']} minis {per_pack}-pack",
                "qty": qty,
                "cookies_per_unit": 0,
                "minis_per_pack": per_pack,
                "unit_price_cents": minis_price,
                "line_total_cents": line_total,
            }
        )

    return lines, subtotal, []


def stripe_line_items_from_order(lines: list[dict], delivery_fee: int = 0) -> list[dict]:
    """Only chargeable lines go to Stripe (skip zero-price pack mix lines)."""
    stripe_items = []
    for line in lines:
        if line["line_total_cents"] <= 0:
            continue
        stripe_items.append(
            {
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": line["name"]},
                    "unit_amount": line["unit_price_cents"],
                },
                "quantity": line["qty"],
            }
        )
    if delivery_fee:
        stripe_items.append(
            {
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": "Local delivery fee"},
                    "unit_amount": delivery_fee,
                },
                "quantity": 1,
            }
        )
    return stripe_items


# ── Public pages ──────────────────────────────────────────────


def _product_ld() -> dict:
    """Product + Offer markup for the four core flavors, the six-pack and the Minis
    Pack. Names, descriptions and photos are the ones already on the home page;
    prices come straight from Config so a price change updates the markup too.
    Availability, shipping and return fields are left out on purpose (not published)."""
    base = Config.PUBLIC_BASE_URL.rstrip("/")
    order_url = base + "/order"
    brand = {"@type": "Brand", "name": "Scratch Cookie Cottage"}

    def offer(cents: int) -> dict:
        return {
            "@type": "Offer",
            "price": f"{cents / 100:.2f}",
            "priceCurrency": "USD",
            "url": order_url,
        }

    items = []
    for cid, cookie in Config.cookie_catalog().items():
        item = {
            "@type": "Product",
            "@id": f"{base}/#product-{cid.replace('_', '-')}",
            "name": cookie["name"],
            "description": cookie["description"],
            "brand": brand,
            "offers": offer(Config.PRICE_INDIVIDUAL_CENTS),
        }
        if cookie.get("img_default"):
            item["image"] = f"{base}/static/{cookie['img_default']}"
        items.append(item)
    items.append(
        {
            "@type": "Product",
            "@id": base + "/#product-six-pack",
            "name": "Build-your-own six-pack of cookies",
            "description": "Mix any of our flavors in a half-dozen box.",
            "brand": brand,
            "offers": offer(Config.PRICE_SIX_PACK_CENTS),
        }
    )
    items.append(
        {
            "@type": "Product",
            "@id": base + "/#product-minis-pack",
            "name": "Minis Pack",
            "description": (
                f"{Config.MINIS_PER_PACK} mini cookies of a single flavor."
            ),
            "brand": brand,
            "offers": offer(Config.PRICE_MINIS_PACK_CENTS),
        }
    )
    return {"@context": "https://schema.org", "@graph": items}


@app.route("/")
def index():
    featured = [get_post(slug) for slug in HOME_FEATURED]
    return render_template(
        "index.html",
        featured_posts=[p for p in featured if p],
        product_ld=_product_ld(),
    )


@app.route("/api/seasonal")
def api_seasonal():
    listing = get_seasonal()
    return jsonify(
        {
            "active": bool(listing.get("active")),
            "name": listing.get("name") or "",
            "description": listing.get("description") or "",
            "ingredients": listing.get("ingredients") or "",
            "allergens": listing.get("allergens") or "",
            "images": [
                url_for("static", filename=img["path"], _external=True)
                for img in listing.get("images") or []
            ],
        }
    )


@app.route("/story")
def story():
    photos = list(Config.STORY_IMAGES or [])
    if not photos:
        for cookie in store_catalog().values():
            src = cookie.get("img_default")
            if src:
                photos.append(
                    {
                        "src": src,
                        "alt": cookie.get("img_alt")
                        or cookie.get("name")
                        or "Scratch Cookie Cottage cookie",
                    }
                )
    else:
        photos = [
            p
            if isinstance(p, dict)
            else {"src": p, "alt": "Baking at Scratch Cookie Cottage"}
            for p in photos
        ]
    return render_template(
        "story.html",
        headline=Config.STORY_HEADLINE,
        paragraphs=Config.story_paragraphs(market_dates_label()),
        photos=photos,
    )


@app.route("/blog")
def blog_index():
    return render_template("blog/index.html", posts=list_posts())


def _post_modified(post: dict):
    """Front matter `updated:` wins, then the recorded live edit date, else None."""
    if post.get("updated"):
        return post["updated"]
    raw = POST_UPDATED.get(post["slug"])
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    return None


@app.route("/blog/<slug>")
def blog_post(slug):
    post = get_post(slug)
    if not post:
        return render_template("blog/missing.html"), 404
    base = Config.PUBLIC_BASE_URL.rstrip("/")
    post_url = f"{base}/blog/{post['slug']}"
    seo = POST_SEO.get(post["slug"], {})
    seo_title = seo.get("title") or post["title"]
    seo_description = seo.get("description") or post["description"] or post["title"]

    # Hero image: social/OG image can be a wider crop (front matter og_image).
    hero_file = (post.get("image_name") or "").rsplit("/", 1)[-1]
    hero_alt = post.get("image_alt") or HERO_ALT.get(hero_file) or post["title"]
    hero_dims = HERO_DIMS.get(hero_file)
    og = post.get("og_image") or post["image"]
    if og and og.startswith("/"):
        og = base + og

    article_ld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "@id": post_url + "#article",
        "headline": post["title"],
        "description": seo_description,
        "datePublished": post["date"].isoformat(),
        "inLanguage": "en-US",
        "author": {"@type": "Organization", "name": "Scratch Cookie Cottage", "url": base + "/"},
        "publisher": {
            "@type": "Organization",
            "name": "Scratch Cookie Cottage",
            "url": base + "/",
            "logo": {"@type": "ImageObject", "url": base + "/static/images/logo.png"},
        },
        "mainEntityOfPage": {"@type": "WebPage", "@id": post_url},
    }
    modified = _post_modified(post)
    if modified:
        article_ld["dateModified"] = modified.isoformat()
    if og:
        article_ld["image"] = [og]
    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": "Blog", "item": base + "/blog"},
            {"@type": "ListItem", "position": 3, "name": post["title"], "item": post_url},
        ],
    }

    related = [get_post(s) for s in RELATED.get(post["slug"], [])]
    related = [p for p in related if p and p["slug"] != post["slug"]]
    if not related:
        related = [p for p in list_posts() if p["slug"] != post["slug"]][:3]

    kwargs = {
        "post": post,
        "article_ld": article_ld,
        "breadcrumb_ld": breadcrumb_ld,
        "seo_title": seo_title,
        "seo_description": seo_description,
        "hero_alt": hero_alt,
        "hero_dims": hero_dims,
        "related_posts": related,
        "short_answer": POST_ANSWER.get(post["slug"], ""),
        "modified": modified,
    }
    if og:
        kwargs["og_image"] = og
    return render_template("blog/post.html", **kwargs)


_SITEMAP_TEMPLATES = {
    "/": "index.html",
    "/order": "order.html",
    "/story": "story.html",
    "/blog": "blog/index.html",
    "/merch": "merch.html",
    "/markets": "markets.html",
    "/wholesale": "wholesale.html",
    "/links": "links.html",
}


def _template_lastmod(path: str) -> str:
    """Date a core page's template file last changed (empty if unknown)."""
    name = _SITEMAP_TEMPLATES.get(path)
    if not name:
        return ""
    try:
        mtime = os.path.getmtime(os.path.join(app.root_path, "templates", name))
    except OSError:
        return ""
    return datetime.fromtimestamp(mtime).date().isoformat()


@app.route("/sitemap.xml")
def sitemap():
    base = Config.PUBLIC_BASE_URL.rstrip("/")
    urls = list(_SITEMAP_TEMPLATES)
    if not market_active():
        # No upcoming market Sundays; keep /markets out of the sitemap.
        urls = [u for u in urls if u != "/markets"]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for path in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{base}{path}</loc>")
        lastmod = _template_lastmod(path)
        if lastmod:
            lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append("  </url>")
    for post in list_posts():
        lines.append("  <url>")
        lines.append(f"    <loc>{base}/blog/{post['slug']}</loc>")
        lines.append(
            f"    <lastmod>{(_post_modified(post) or post['date']).isoformat()}</lastmod>"
        )
        lines.append("  </url>")
    lines.append("</urlset>")
    return Response("\n".join(lines) + "\n", mimetype="application/xml")


@app.route("/robots.txt")
def robots():
    base = Config.PUBLIC_BASE_URL.rstrip("/")
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )
    return Response(body, mimetype="text/plain")


@app.route("/links")
def links():
    return render_template("links.html")


@app.route("/markets")
def markets():
    return render_template(
        "markets.html",
        markets=Config.market_cards(market_dates_label()),
        markets_paused=not market_active(),
    )


@app.route("/merch")
def merch():
    """Merch is fulfilled by Printify 24/7 — we link out (or show API products later)."""
    return render_template(
        "merch.html",
        shop_url=Config.PRINTIFY_SHOP_URL,
        api_enabled=Config.printify_api_enabled(),
    )


@app.route("/wholesale", methods=["GET", "POST"])
def wholesale():
    if request.method == "GET":
        return render_template("wholesale.html")

    if too_many("wholesale", limit=8, window_seconds=3600):
        flash("Too many messages from this network. Please try again later.", "error")
        return render_template("wholesale.html", form=request.form), 429

    if (request.form.get("company_url") or "").strip():
        flash("Thanks — we received your inquiry.", "ok")
        return redirect(url_for("wholesale"))

    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip()
    description = (request.form.get("description") or "").strip()
    errors = []
    if not name:
        errors.append("Name is required.")
    if not email or "@" not in email:
        errors.append("A valid email is required.")
    if not description:
        errors.append("Please tell us about your order.")
    if errors:
        for e in errors:
            flash(e, "error")
        return render_template(
            "wholesale.html",
            form=request.form,
        )
    if send_inquiry_email(name, email, description):
        flash("Thanks — your inquiry was sent. We’ll reply by email.", "ok")
        return redirect(url_for("wholesale"))
    flash(
        "We could not send the message just now. Please email scratchcookiecottage@gmail.com.",
        "error",
    )
    return render_template("wholesale.html", form=request.form)


def _order_page_context(form=None):
    catalog = store_catalog()
    slots = list_pickup_slots()
    sw = same_week_status()
    open_slots = [x for x in slots if x["available"]]
    # Keep the customer's choice if it is still open; otherwise the first open date.
    chosen = (form.get("pickup_date") if form else "") or ""
    open_dates = [x["date"] for x in open_slots]
    selected_pickup = chosen if chosen in open_dates else (open_dates[0] if open_dates else "")
    return {
        "catalog": catalog,
        "delivery_fee": Config.DELIVERY_FEE_CENTS,
        "delivery_min": Config.DELIVERY_MIN_CENTS,
        "publishable_key": Config.STRIPE_PUBLISHABLE_KEY,
        "price_individual": Config.PRICE_INDIVIDUAL_CENTS,
        "price_six_pack": Config.PRICE_SIX_PACK_CENTS,
        "price_minis_pack": Config.PRICE_MINIS_PACK_CENTS,
        "minis_per_pack": Config.MINIS_PER_PACK,
        "pickup_slots": slots,
        "pickup_slots_json": slots,
        "same_week": sw,
        "form": form,
        "delivery_zips": Config.DELIVERY_ZIPS,
        # Sundays a customer can order for right now (rolling, never empty).
        "open_slots": open_slots,
        "selected_pickup": selected_pickup,
        "next_delivery_date": next_open_delivery_date(),
    }


@app.route("/order", methods=["GET", "POST"])
def order():
    if request.method == "GET":
        return render_template("order.html", **_order_page_context())

    # POST — create order. Sunday local delivery only; the date must be a Sunday
    # that is still open under the Wednesday cutoff.
    name = (request.form.get("customer_name") or "").strip()
    email = (request.form.get("customer_email") or "").strip()
    phone = (request.form.get("customer_phone") or "").strip()
    # Delivery is the only fulfillment option. A missing value means delivery;
    # any other value (cottage "pickup", "market", "cottage", ...) is rejected below.
    fulfillment = (request.form.get("fulfillment") or DELIVERY_FULFILLMENT).strip().lower()
    pickup_date_raw = (request.form.get("pickup_date") or "").strip()
    address = (request.form.get("address") or "").strip()
    delivery_zip = Config.normalize_zip(request.form.get("delivery_zip") or "")
    notes = (request.form.get("notes") or "").strip()

    singles = parse_qty_form("single")
    pack = parse_qty_form("pack")
    minis = parse_qty_form("minis")

    errors = []
    if not name:
        errors.append("Name is required.")
    if not email:
        errors.append("Email is required.")
    if not phone:
        errors.append("Phone is required.")
    if fulfillment != DELIVERY_FULFILLMENT:
        errors.append(
            "Market pickup and cottage pickup are not available. "
            "All orders are Sunday local delivery only."
        )
    if not address:
        errors.append("Delivery address is required.")
    if not delivery_zip:
        errors.append("Enter a 5-digit delivery ZIP code.")
    elif not Config.delivery_zip_ok(delivery_zip):
        errors.append(
            "Sorry, we only deliver to ZIP codes in our delivery area. "
            "Please check the delivery area map."
        )
    if delivery_zip and address and Config.delivery_zip_ok(delivery_zip):
        if delivery_zip not in address:
            address = f"{address.rstrip()}\nAustin, TX {delivery_zip}"
    if not Config.stripe_enabled():
        errors.append("Card payment is required. Online checkout is temporarily unavailable.")

    pickup_day = ""
    pickup_date_iso = ""
    batch = ""
    if not pickup_date_raw:
        errors.append("Please select a Sunday delivery date.")
    else:
        try:
            pickup_d = date.fromisoformat(pickup_date_raw)
        except ValueError:
            errors.append("Invalid delivery date.")
            pickup_d = None
        if pickup_d is not None:
            # Only a Sunday that is still before its Wednesday cutoff passes.
            ok, reason = is_pickup_date_available(pickup_d)
            if not ok:
                errors.append(reason or "That delivery date is not available.")
            elif fulfillment == DELIVERY_FULFILLMENT:
                pickup_date_iso = pickup_d.isoformat()
                pickup_day = "sunday"
                batch = batch_week_from_pickup_date(pickup_d)

    lines, subtotal, line_errors = build_line_items(singles, pack, minis)
    errors.extend(line_errors)
    if subtotal < Config.DELIVERY_MIN_CENTS:
        errors.append(
            f"Delivery requires a cookie total of at least "
            f"${Config.DELIVERY_MIN_CENTS / 100:.2f}. Please add more cookies."
        )

    if errors:
        for e in errors:
            flash(e, "error")
        return render_template("order.html", **_order_page_context(form=request.form))

    # Re-check availability right before write (strict cutoff for same week)
    ok, reason = is_pickup_date_available(date.fromisoformat(pickup_date_iso))
    if not ok:
        flash(reason or "That pickup date is no longer available.", "error")
        return redirect(url_for("order"))

    # Stored exactly as delivery orders were before market-pickup-only:
    # fulfillment="delivery", pickup_day="sunday", pickup_date=<Sunday>,
    # address=..., delivery_fee_cents=...
    fulfillment = DELIVERY_FULFILLMENT

    delivery_fee = Config.DELIVERY_FEE_CENTS
    total = subtotal + delivery_fee
    order_number = f"SCC-{now_local().strftime('%y%m%d')}-{secrets.token_hex(3).upper()}"

    order_payload = {
        "order_number": order_number,
        "created_at": now_local().isoformat(),
        "customer_name": name,
        "customer_email": email,
        "customer_phone": phone,
        "fulfillment": fulfillment,
        "pickup_day": pickup_day,
        "pickup_date": pickup_date_iso,
        "address": address,
        "notes": notes,
        "items": lines,
        "subtotal_cents": subtotal,
        "delivery_fee_cents": delivery_fee,
        "total_cents": total,
        "payment_method": "stripe",
        "batch_week": batch,
    }

    # Card payment is required at order time — create a pending order, then Checkout.
    order_payload["payment_status"] = "pending"
    order_payload["status"] = "pending_payment"
    order_id = create_order(order_payload)

    stripe_items = stripe_line_items_from_order(lines, delivery_fee)
    try:
        checkout_session = stripe.checkout.Session.create(
            ui_mode="embedded_page",
            mode="payment",
            customer_email=email,
            line_items=stripe_items,
            payment_intent_data={
                "receipt_email": email,
                "metadata": {
                    "order_number": order_number,
                    "pickup_day": pickup_day,
                    "pickup_date": pickup_date_iso,
                },
            },
            metadata={
                "order_number": order_number,
                "order_id": str(order_id),
                "pickup_day": pickup_day,
                "pickup_date": pickup_date_iso,
                "customer_name": name,
            },
            return_url=(
                Config.PUBLIC_BASE_URL
                + url_for("order_return")
                + "?session_id={CHECKOUT_SESSION_ID}"
            ),
        )
    except stripe.error.StripeError as exc:
        update_order_payment(order_id, payment_status="failed", status="cancelled")
        flash(f"Payment setup failed: {exc.user_message or str(exc)}", "error")
        return redirect(url_for("order"))

    update_order_payment(
        order_id,
        payment_status="pending",
        stripe_session_id=checkout_session.id,
    )

    return render_template(
        "pay.html",
        client_secret=checkout_session.client_secret,
        publishable_key=Config.STRIPE_PUBLISHABLE_KEY,
        order_number=order_number,
        total_cents=total,
    )


@app.route("/order/return")
def order_return():
    session_id = request.args.get("session_id")
    if not session_id or not Config.stripe_enabled():
        flash("Missing payment session.", "error")
        return redirect(url_for("index"))

    try:
        checkout_session = stripe.checkout.Session.retrieve(session_id)
    except stripe.error.StripeError:
        flash("Could not verify payment.", "error")
        return redirect(url_for("index"))

    order = get_order_by_stripe_session(session_id)
    if not order:
        order_number = (checkout_session.metadata or {}).get("order_number")
        order = get_order_by_number(order_number) if order_number else None

    if not order:
        flash("Order not found for this payment.", "error")
        return redirect(url_for("index"))

    if checkout_session.status == "complete" and checkout_session.payment_status == "paid":
        _mark_order_paid(order, session_id)
        return redirect(url_for("order_success", order_number=order["order_number"]))

    flash("Payment was not completed. You can try again anytime.", "error")
    return redirect(url_for("order"))


def _mark_order_paid(order: dict, session_id: str | None = None) -> bool:
    """Mark paid once, then email/push the admin. Returns True if newly paid."""
    if not order or order.get("payment_status") == "paid":
        return False
    update_order_payment(
        order["id"],
        payment_status="paid",
        stripe_session_id=session_id,
        status="confirmed",
    )
    notify_new_order(get_order_by_id(order["id"]) or order)
    return True


@app.route("/stripe/webhook", methods=["POST"])
def stripe_webhook():
    if not Config.STRIPE_WEBHOOK_SECRET:
        return "webhook not configured", 400
    payload = request.get_data()
    sig = request.headers.get("Stripe-Signature", "")
    try:
        event = stripe.Webhook.construct_event(
            payload, sig, Config.STRIPE_WEBHOOK_SECRET
        )
    except Exception:
        return "invalid signature", 400

    if event["type"] == "checkout.session.completed":
        session_obj = event["data"]["object"]
        session_id = session_obj.get("id")
        order = get_order_by_stripe_session(session_id) if session_id else None
        if not order:
            order_number = (session_obj.get("metadata") or {}).get("order_number")
            order = get_order_by_number(order_number) if order_number else None
        if (
            order
            and session_obj.get("payment_status") == "paid"
        ):
            _mark_order_paid(order, session_id)
    return "", 200


@app.route("/api/push-token", methods=["POST"])
def api_push_token():
    data = request.get_json(silent=True) or {}
    secret = (data.get("secret") or request.headers.get("X-Push-Secret") or "").strip()
    token = (data.get("token") or "").strip()
    if not Config.PUSH_REGISTER_SECRET or secret != Config.PUSH_REGISTER_SECRET:
        return jsonify({"ok": False, "error": "unauthorized"}), 401
    if not token:
        return jsonify({"ok": False, "error": "missing token"}), 400
    save_push_token(token)
    return jsonify({"ok": True})


@app.route("/order/success/<order_number>")
def order_success(order_number):
    order = get_order_by_number(order_number)
    if not order:
        flash("Order not found.", "error")
        return redirect(url_for("index"))
    if order["payment_method"] == "stripe" and order["payment_status"] == "pending":
        flash("This order is still awaiting payment.", "error")
        return redirect(url_for("order"))
    return render_template("success.html", order=order)


@app.route("/api/window")
def api_window():
    sw = same_week_status()
    return jsonify(
        {
            # open: Sunday delivery is always orderable (rolling Sundays).
            "open": True,
            "message": sw["message"],
            "same_week_open": sw["same_week_open"],
            "next_open_date": sw["next_open_date"],
            "cutoff": cutoff_display(),
            "timezone": Config.TIMEZONE,
            "now": now_local().isoformat(),
            "slots": list_pickup_slots(),
        }
    )


# ── Admin ─────────────────────────────────────────────────────


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if too_many("admin_login", limit=8, window_seconds=900):
            flash("Too many login attempts. Please wait a few minutes.", "error")
            return render_template("admin/login.html"), 429
        user = request.form.get("username", "")
        password = request.form.get("password", "")
        if safe_equal(user, Config.ADMIN_USERNAME) and safe_equal(password, Config.ADMIN_PASSWORD):
            session["admin"] = True
            nxt = request.args.get("next") or url_for("admin_dashboard")
            return redirect(nxt)
        flash("Invalid username or password.", "error")
    return render_template("admin/login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("index"))


def _selected_batch() -> str:
    """Batch the admin screens are working. Explicit ?batch= wins.

    Otherwise this is the weekend being packed, not the newest week that
    still has a paid order and not the next weekend still open for orders.
    """
    chosen = (request.values.get("batch") or "").strip()
    return chosen or fulfillment_batch_week()


def _show_cleared() -> bool:
    return (request.values.get("show_cleared") or "").strip().lower() in (
        "1",
        "true",
        "on",
        "yes",
    )


def _dashboard_redirect(batch: str):
    kwargs = {"batch": batch}
    if _show_cleared():
        kwargs["show_cleared"] = 1
    return redirect(url_for("admin_dashboard", **kwargs))


@app.route("/admin")
@admin_required
def admin_dashboard():
    selected = _selected_batch()
    weeks = list_batch_weeks()
    if selected and selected not in weeks:
        weeks = sorted(set(weeks) | {selected}, reverse=True)
    # Open orders drive the counts and the default list. Finished and
    # cleared rows are a separate lookup so Show cleared can reveal them
    # without putting them back into the bake numbers.
    active = list_orders(batch_week=selected)
    everyone = list_orders(
        batch_week=selected, include_finished=True, include_cleared=True
    )
    show_cleared = _show_cleared()
    orders = everyone if show_cleared else active
    hidden_count = sum(
        1
        for order in everyone
        if (order.get("status") or "") in TERMINAL_STATUSES
        or (order.get("cleared_at") or "").strip()
    )
    counts = aggregate_cookie_counts(active)
    products = aggregate_product_summary(active)
    catalog = store_catalog(include_inactive=True)
    pickup_dates = batch_pickup_dates(selected)

    count_rows = []
    total_cookies = 0
    for cookie_id, info in catalog.items():
        q = counts.get(cookie_id, 0)
        total_cookies += q
        count_rows.append({"id": cookie_id, "name": info["name"], "qty": q})
    for cookie_id, q in counts.items():
        if cookie_id not in catalog:
            count_rows.append({"id": cookie_id, "name": cookie_id, "qty": q})
            total_cookies += q

    minis_rows, minis_total = _minis_bake_rows(active, catalog)

    # Friday is no longer offered. This is open Friday orders that belong
    # to the selected week, not every order from before the week.
    fri = sum(1 for o in active if (o.get("pickup_day") or "") == "friday")
    sat = sum(1 for o in active if (o.get("pickup_day") or "") == "saturday")
    sun = sum(1 for o in active if (o.get("pickup_day") or "") == "sunday")

    return render_template(
        "admin/dashboard.html",
        orders=orders,
        open_count=len(active),
        hidden_count=hidden_count,
        show_cleared=show_cleared,
        order_statuses=ORDER_STATUSES,
        terminal_statuses=TERMINAL_STATUSES,
        count_rows=count_rows,
        total_cookies=total_cookies,
        minis_rows=minis_rows,
        minis_total=minis_total,
        products=products,
        weeks=weeks,
        selected_batch=selected,
        batch_label=batch_week_label(selected),
        pickup_dates=pickup_dates,
        pickup_friday_orders=fri,
        pickup_saturday_orders=sat,
        pickup_sunday_orders=sun,
        push_phone_count=len(list_push_tokens()),
        firebase_ready=bool(Config.FIREBASE_CREDENTIALS),
        seasonal=get_seasonal(),
    )


@app.route("/admin/notify-test", methods=["POST"])
@admin_required
def admin_notify_test():
    result = send_admin_push(
        {
            "order_number": "TEST",
            "customer_name": "Test notification",
            "customer_phone": "",
            "customer_email": "",
            "fulfillment": "pickup",
            "pickup_date": "",
            "items": [],
            "total_cents": 0,
        }
    )
    flash(result, "error" if "Sent" not in result else "ok")
    return redirect(url_for("admin_dashboard", batch=request.form.get("batch")))


@app.route("/admin/print/orders")
@admin_required
def admin_print_orders():
    selected = _selected_batch()
    orders = list_orders(batch_week=selected)
    pickup_dates = batch_pickup_dates(selected)
    return render_template(
        "admin/print_orders.html",
        orders=orders,
        selected_batch=selected,
        batch_label=batch_week_label(selected),
        pickup_dates=pickup_dates,
        printed_at=now_local().strftime("%b %d, %Y %I:%M %p"),
    )


@app.route("/admin/print/counts")
@admin_required
def admin_print_counts():
    selected = _selected_batch()
    orders = list_orders(batch_week=selected)
    counts = aggregate_cookie_counts(orders)
    products = aggregate_product_summary(orders)
    catalog = store_catalog(include_inactive=True)
    count_rows = []
    total_cookies = 0
    for cookie_id, info in catalog.items():
        q = counts.get(cookie_id, 0)
        total_cookies += q
        count_rows.append({"name": info["name"], "qty": q})
    minis_rows, minis_total = _minis_bake_rows(orders, catalog)
    return render_template(
        "admin/print_counts.html",
        count_rows=count_rows,
        total_cookies=total_cookies,
        minis_rows=minis_rows,
        minis_total=minis_total,
        products=products,
        order_count=len(orders),
        selected_batch=selected,
        batch_label=batch_week_label(selected),
        printed_at=now_local().strftime("%Y-%m-%d %H:%M"),
    )


def _minis_bake_rows(orders: list[dict], catalog: dict) -> tuple[list[dict], int]:
    """Minis packs to bake, separate from full-size cookie counts."""
    counts = aggregate_minis_counts(orders)
    rows = []
    total_packs = 0
    seen = set()
    for cookie_id, info in catalog.items():
        seen.add(cookie_id)
        qty = int(counts.get(cookie_id, 0) or 0)
        if qty <= 0:
            continue
        rows.append(
            {
                "name": info["name"],
                "qty": qty,
                "minis": qty * Config.MINIS_PER_PACK,
            }
        )
        total_packs += qty
    for cookie_id, qty in counts.items():
        if cookie_id in seen:
            continue
        qty = int(qty or 0)
        if qty <= 0:
            continue
        rows.append(
            {
                "name": cookie_id,
                "qty": qty,
                "minis": qty * Config.MINIS_PER_PACK,
            }
        )
        total_packs += qty
    return rows, total_packs


def _order_item_summary(order: dict) -> list[str]:
    pack_parts = []
    singles = []
    minis = []
    packs = 0
    for item in order.get("items") or []:
        qty = int(item.get("qty") or 0)
        if qty <= 0:
            continue
        name = (
            (item.get("name") or "")
            .replace(" (individual)", "")
            .replace(" (in 6-pack)", "")
        )
        kind = item.get("kind")
        if kind == "single":
            singles.append(f"{qty}× {name}")
        elif kind == "six_pack_cookie":
            pack_parts.append(f"{qty} {name}")
        elif kind == "six_pack_fee":
            packs = qty
        elif kind == "minis_pack":
            minis.append(f"{qty}× {name}")
    lines = []
    if packs:
        mix = ", ".join(pack_parts)
        line = f"{packs}× 6-pack"
        if mix:
            line += f" ({mix})"
        lines.append(line)
    lines.extend(singles)
    lines.extend(minis)
    return lines or ["(see order list)"]


def _market_name_from_notes(notes: str) -> str:
    """Market name from the kitchen note, or '' when the note is not one.

    Market orders are stored as pickup. The note written at checkout is
    "MARKET PICKUP: {name}, 10am-2pm", with any customer note after it.
    """
    text = (notes or "").strip()
    lowered = text.lower()
    marker = "market pickup:"
    if not lowered.startswith(marker):
        return ""
    rest = text[len(marker):].lstrip()
    rest_lower = rest.lower()
    for needle in (", 10am-2pm", ", 10am–2pm"):
        at = rest_lower.find(needle)
        if at >= 0:
            return rest[:at].strip()
    return ""


def _packing_fulfillment(order: dict) -> tuple[str, str]:
    """(Pickup|Delivery|Market, market name) for a packing label.

    A market order is fulfillment "market", a pickup whose note starts with
    the market handoff line, or a pickup on a market Sunday. Cottage pickup
    and delivery are left as Pickup and Delivery.
    """
    raw = (order.get("fulfillment") or "pickup").strip().lower()
    if raw == "delivery":
        return "Delivery", ""
    name = _market_name_from_notes(order.get("notes") or "")
    market_day = False
    pickup = (order.get("pickup_date") or "").strip()
    if pickup:
        try:
            market_day = is_market_sunday(date.fromisoformat(pickup))
        except ValueError:
            market_day = False
    if raw != "market" and not name and not market_day:
        return "Pickup", ""
    if not name:
        name = (Config.SUNDAY_MARKET.get("name") or "").strip()
    return "Market", name


def _order_slip_payloads(orders: list[dict]) -> list[dict]:
    slips = []
    for order in orders:
        when = ""
        if order.get("pickup_date"):
            when = format_pickup_date(order["pickup_date"])
        elif order.get("pickup_day"):
            when = str(order["pickup_day"]).capitalize()
        fulfillment, market = _packing_fulfillment(order)
        slips.append(
            {
                "name": order.get("customer_name") or "Customer",
                "order_number": order.get("order_number") or "",
                "fulfillment": fulfillment,
                "market": market,
                "when": when,
                "lines": _order_item_summary(order),
            }
        )
    return slips


def _label_rows_for_batch(selected: str) -> tuple[list[dict], int]:
    orders = list_orders(batch_week=selected)
    counts = aggregate_cookie_counts(orders)
    catalog = dict(store_catalog(include_inactive=True))
    # --- candy cane limited run (Dec 2026), label only: remove with the block
    # in labels/generate_labels.py (set CANDY_CANE_LABEL_ENABLED = False). ---
    from labels.generate_labels import CANDY_CANE_LABEL_ROW_NAME, candy_cane_label_flavors

    for label_key in candy_cane_label_flavors():
        catalog[label_key] = {"name": CANDY_CANE_LABEL_ROW_NAME}
    # --- end candy cane limited run ---
    rows = []
    total = 0
    for cookie_id, info in catalog.items():
        raw = request.values.get(f"qty_{cookie_id}")
        if raw is None or str(raw).strip() == "":
            qty = int(counts.get(cookie_id, 0) or 0)
        else:
            try:
                qty = int(raw)
            except ValueError:
                qty = 0
        qty = max(0, min(qty, 500))
        ordered = int(counts.get(cookie_id, 0) or 0)
        rows.append(
            {
                "id": cookie_id,
                "name": info["name"],
                "ordered": ordered,
                "qty": qty,
            }
        )
        total += qty
    return rows, total


@app.route("/admin/print/labels")
@admin_required
def admin_print_labels():
    selected = _selected_batch()
    # Custom label rows always start at 0. The ordered count is shown for
    # reference only ("Use ordered" fills it in), so a custom print never
    # picks up this week's orders by default.
    rows, _ordered_total = _label_rows_for_batch(selected)
    for row in rows:
        row["qty"] = 0
    cookie_total = 0
    order_count = len(list_orders(batch_week=selected))
    total = cookie_total
    sheets = 0
    return render_template(
        "admin/print_labels.html",
        rows=rows,
        total_labels=total,
        cookie_labels=cookie_total,
        order_label_count=order_count,
        sheets=sheets,
        selected_batch=selected,
        batch_label=batch_week_label(selected),
        order_count=order_count,
    )


@app.route("/admin/print/labels.pdf")
@admin_required
def admin_print_labels_pdf():
    selected = _selected_batch()
    rows, cookie_total = _label_rows_for_batch(selected)
    orders = list_orders(batch_week=selected)
    slips = _order_slip_payloads(orders)
    if cookie_total <= 0 and not slips:
        flash("Enter at least one label to print.", "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    qty_map = {row["id"]: row["qty"] for row in rows}
    try:
        # 4×2 thermal pages only. A stray `format` query param is ignored.
        from labels.thermal import build_labels_pdf

        extra = {}
        seasonal_flavor = seasonal_label_flavor()
        if seasonal_flavor:
            extra[SEASONAL_ID] = seasonal_flavor
        # --- candy cane limited run (Dec 2026), label only ---
        from labels.generate_labels import candy_cane_label_flavors

        extra.update(candy_cane_label_flavors())
        # --- end candy cane limited run ---
        pdf = build_labels_pdf(
            qty_map,
            title=f"Scratch Cookie Cottage labels — {batch_week_label(selected)}",
            extra_flavors=extra,
            order_slips=slips,
            size=request.values.get("size"),
            count=request.values.get("count"),
        )
    except ImportError:
        flash(
            "Label printing needs the reportlab package. "
            "In a PythonAnywhere Bash console run: pip install reportlab",
            "error",
        )
        return redirect(url_for("admin_print_labels", batch=selected))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    filename = "labels-4x2.pdf"
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=not _pdf_inline(),
        download_name=filename,
    )


def _label_extra_flavors() -> dict:
    """Seasonal and limited-run label flavors that are not store products."""
    extra = {}
    seasonal_flavor = seasonal_label_flavor()
    if seasonal_flavor:
        extra[SEASONAL_ID] = seasonal_flavor
    # --- candy cane limited run (Dec 2026), label only ---
    from labels.generate_labels import candy_cane_label_flavors

    extra.update(candy_cane_label_flavors())
    # --- end candy cane limited run ---
    return extra


def _label_pdf_response(pdf: bytes, filename: str):
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=not _pdf_inline(),
        download_name=filename,
    )


def _custom_label_qty() -> dict[str, int]:
    """Quantities typed on the custom rows. A missing or blank qty is 0.

    Unlike _label_rows_for_batch, this never falls back to the ordered count,
    and it never reads orders at all.
    """
    catalog = dict(store_catalog(include_inactive=True))
    # --- candy cane limited run (Dec 2026), label only ---
    from labels.generate_labels import candy_cane_label_flavors

    catalog.update(candy_cane_label_flavors())
    # --- end candy cane limited run ---
    qty_map = {}
    for cookie_id in catalog:
        raw = request.values.get(f"qty_{cookie_id}")
        try:
            qty = int(str(raw).strip()) if raw is not None and str(raw).strip() else 0
        except ValueError:
            qty = 0
        qty_map[cookie_id] = max(0, min(qty, 500))
    return qty_map


# Two separate print paths (Dec 16, 2026). Neither can produce the other
# kind of label: the custom path never loads orders, and the orders path
# never reads flavor quantities. The old combined /admin/print/labels.pdf
# stays as it was for old links and bookmarks only; the Print labels page
# no longer submits to it.


@app.route("/admin/print/custom-labels.pdf")
@admin_required
def admin_print_custom_labels_pdf():
    """Custom flavor labels only, exactly the quantities entered. No orders."""
    selected = _selected_batch()
    qty_map = _custom_label_qty()
    if sum(qty_map.values()) <= 0:
        flash("Enter at least one custom label to print.", "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    try:
        from labels.thermal import build_labels_pdf

        pdf = build_labels_pdf(
            qty_map,
            title=f"Scratch Cookie Cottage custom labels — {batch_week_label(selected)}",
            extra_flavors=_label_extra_flavors(),
            order_slips=[],
            size=request.values.get("size"),
            count=request.values.get("count"),
        )
    except ImportError:
        flash(
            "Label printing needs the reportlab package. "
            "In a PythonAnywhere Bash console run: pip install reportlab",
            "error",
        )
        return redirect(url_for("admin_print_labels", batch=selected))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    return _label_pdf_response(pdf, "custom-labels-4x2.pdf")


@app.route("/admin/print/order-labels.pdf")
@admin_required
def admin_print_order_labels_pdf():
    """Packing labels for the open paid orders in the batch. No flavor labels."""
    selected = _selected_batch()
    slips = _order_slip_payloads(list_orders(batch_week=selected))
    if not slips:
        flash("There are no open paid orders in this batch to print.", "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    try:
        from labels.thermal import build_labels_pdf

        # An empty qty map means no cookie labels are queued.
        pdf = build_labels_pdf(
            {},
            title=f"Scratch Cookie Cottage order labels — {batch_week_label(selected)}",
            order_slips=slips,
        )
    except ImportError:
        flash(
            "Label printing needs the reportlab package. "
            "In a PythonAnywhere Bash console run: pip install reportlab",
            "error",
        )
        return redirect(url_for("admin_print_labels", batch=selected))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin_print_labels", batch=selected))
    return _label_pdf_response(pdf, "order-labels-4x2.pdf")


@app.route("/admin/print/stickers.pdf")
@admin_required
def admin_print_stickers_pdf():
    try:
        from labels.stickers import build_stickers_pdf, clamp_sticker_qty

        qty = clamp_sticker_qty(request.args.get("qty"))
        pdf = build_stickers_pdf(qty)
    except ImportError:
        flash(
            "Sticker printing needs the reportlab package. "
            "In a PythonAnywhere Bash console run: pip install reportlab",
            "error",
        )
        return redirect(url_for("admin_print_labels"))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin_print_labels"))
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=not _pdf_inline(),
        download_name="logo-stickers-2in.pdf",
    )


def _pdf_inline() -> bool:
    """The admin app fetches the same PDF with ?inline=1 so the WebView does not download it."""
    return (request.args.get("inline") or "").strip().lower() in {"1", "true", "yes"}


MAJOR_ALLERGENS = (
    "Wheat",
    "Eggs",
    "Milk",
    "Soy",
    "Peanuts",
    "Tree nuts",
    "Sesame",
    "Fish",
    "Shellfish",
)
ALLOWED_PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_FACTORY_EXT = ALLOWED_PHOTO_EXT | {".heic", ".mp4", ".mov", ".m4v", ".webm"}
FACTORY_FLAVORS = (
    ("chocolate_chip", "Brown Butter Chocolate Chip"),
    ("macadamia", "Macadamia White Chocolate"),
    ("salted_caramel", "Salted Caramel Chocolate Pecan"),
    ("peanut_butter", "White Miso Peanut Butter"),
    ("seasonal", "Seasonal rotation"),
    ("unsorted", "Unsorted / other"),
)


def _build_allergen_line(selected: list[str], tree_nuts: str) -> str:
    parts = []
    tree_nuts = (tree_nuts or "").strip()
    for name in MAJOR_ALLERGENS:
        if name not in selected:
            continue
        if name == "Tree nuts" and tree_nuts:
            parts.append(f"Tree nuts ({tree_nuts})")
        else:
            parts.append(name)
    return ", ".join(parts)


def _save_uploaded_seasonal_photos(files) -> int:
    from uuid import uuid4
    from werkzeug.utils import secure_filename

    saved = 0
    dest_dir = seasonal_upload_dir()
    for storage in files:
        if not storage or not storage.filename:
            continue
        ext = os.path.splitext(storage.filename)[1].lower()
        if ext not in ALLOWED_PHOTO_EXT:
            continue
        safe = secure_filename(storage.filename) or f"photo{ext}"
        filename = f"{uuid4().hex[:10]}_{safe}"
        storage.save(os.path.join(dest_dir, filename))
        add_seasonal_image(filename)
        saved += 1
    return saved


def _factory_authorized() -> bool:
    secret = (
        (request.headers.get("X-Factory-Secret") or "")
        or (request.headers.get("X-Push-Secret") or "")
        or (request.args.get("secret") or "")
    ).strip()
    expected = Config.FACTORY_SECRET
    return bool(expected) and secret == expected


@app.route("/api/factory/shots", methods=["GET", "POST"])
def api_factory_shots():
    if request.method == "POST":
        if not _factory_authorized():
            return jsonify({"ok": False, "error": "unauthorized"}), 401
        data = request.get_json(silent=True) or {}
        body = (data.get("body") or data.get("text") or "").strip()
        save_factory_shots(body)
        return jsonify({"ok": True})
    shots = get_factory_shots()
    return jsonify({"ok": True, **shots})


@app.route("/admin/factory", methods=["GET", "POST"])
@admin_required
def admin_factory():
    import drive_sync

    shots_error = ""
    upload_error = ""
    if request.method == "POST":
        action = request.form.get("action") or "upload"
        if action == "refresh_shots":
            if not drive_sync.drive_ready():
                flash(drive_sync.drive_status() or "Drive is not connected.", "error")
                return redirect(url_for("admin_factory"))
            try:
                body = drive_sync.read_shots_doc()
                save_factory_shots(body)
                flash("Shots needed refreshed from Google Drive.", "ok")
            except Exception as exc:
                flash(f"Could not read the shots doc: {exc}", "error")
            return redirect(url_for("admin_factory"))

        flavor = (request.form.get("flavor") or "unsorted").strip()
        allowed = {key for key, _ in FACTORY_FLAVORS}
        if flavor not in allowed:
            flavor = "unsorted"
        saved = 0
        files = request.files.getlist("files")
        if not files or not any(f.filename for f in files):
            flash("Choose a photo or video first.", "error")
            return redirect(url_for("admin_factory"))
        if not drive_sync.drive_ready():
            flash(drive_sync.drive_status() or "Drive is not connected.", "error")
            return redirect(url_for("admin_factory"))
        from werkzeug.utils import secure_filename
        from uuid import uuid4

        try:
            for storage in files:
                if not storage or not storage.filename:
                    continue
                ext = os.path.splitext(storage.filename)[1].lower()
                if ext not in ALLOWED_FACTORY_EXT:
                    continue
                safe = secure_filename(storage.filename) or f"clip{ext}"
                name = f"{flavor}_{uuid4().hex[:6]}_{safe}"
                drive_sync.upload_to_drop(name, storage.read(), storage.mimetype)
                saved += 1
        except Exception as exc:
            upload_error = str(exc)
            flash(f"Drive upload failed: {exc}", "error")
            return redirect(url_for("admin_factory"))
        if saved:
            flash(f"Uploaded {saved} file(s) to the factory Drive drop folder.", "ok")
        else:
            flash("No supported files in that upload (use jpg, png, heic, mp4, mov).", "error")
        return redirect(url_for("admin_factory"))

    shots = get_factory_shots()
    drop_files = []
    drive_ok = drive_sync.drive_ready()
    drive_status = drive_sync.drive_status()
    if drive_ok:
        try:
            drop_files = drive_sync.list_drop_files(12)
        except Exception as exc:
            shots_error = str(exc)
    return render_template(
        "admin/factory.html",
        shots=shots,
        shots_error=shots_error,
        upload_error=upload_error,
        drive_ok=drive_ok,
        drive_status=drive_status,
        drop_files=drop_files,
        flavors=FACTORY_FLAVORS,
        drop_url=Config.FACTORY_DRIVE_DROP_URL,
        shots_url=Config.FACTORY_SHOTS_DOC_URL,
    )


def _admin_save_blog(previous_slug: str = ""):
    title = (request.form.get("title") or "").strip()
    slug = (request.form.get("slug") or "").strip()
    description = (request.form.get("description") or "").strip()
    body = request.form.get("body") or ""
    date_value = (request.form.get("date") or "").strip()
    draft = request.form.get("publish") != "1"
    existing_image = (request.form.get("existing_image") or "").strip()
    hero_files = request.files.getlist("hero")
    extra_files = request.files.getlist("photos")
    hero_names = save_images(hero_files)
    extra_names = save_images(extra_files)
    image = hero_names[0] if hero_names else existing_image
    if extra_names:
        body = append_images_to_body(body, extra_names)
    try:
        post = save_post(
            title=title,
            slug=slug,
            date_value=date_value,
            description=description,
            body=body,
            image=image,
            draft=draft,
            previous_slug=previous_slug,
        )
    except ValueError as exc:
        flash(str(exc), "error")
        return None
    if draft:
        flash("Draft saved. It is hidden from the public blog.", "ok")
    else:
        flash("Blog note is live at /blog/" + post["slug"], "ok")
    return post


@app.route("/admin/blog")
@admin_required
def admin_blog():
    return render_template("admin/blog.html", posts=list_posts(include_drafts=True))


@app.route("/admin/blog/new", methods=["GET", "POST"])
@admin_required
def admin_blog_new():
    if request.method == "POST":
        post = _admin_save_blog()
        if post:
            return redirect(url_for("admin_blog_edit", slug=post["slug"]))
    return render_template(
        "admin/blog_edit.html",
        post=None,
        today=date.today().isoformat(),
    )


@app.route("/admin/blog/<slug>", methods=["GET", "POST"])
@admin_required
def admin_blog_edit(slug):
    post = get_post(slug, include_drafts=True)
    if not post:
        flash("That note was not found.", "error")
        return redirect(url_for("admin_blog"))
    if request.method == "POST":
        action = request.form.get("action") or "save"
        if action == "delete":
            delete_post(slug)
            flash("Note deleted.", "ok")
            return redirect(url_for("admin_blog"))
        saved = _admin_save_blog(previous_slug=post["slug"])
        if saved:
            return redirect(url_for("admin_blog_edit", slug=saved["slug"]))
        post = get_post(slug, include_drafts=True) or post
    return render_template(
        "admin/blog_edit.html",
        post=post,
        today=date.today().isoformat(),
    )


@app.route("/admin/seasonal", methods=["GET", "POST"])
@admin_required
def admin_seasonal():
    if request.method == "POST":
        action = request.form.get("action") or "save"
        if action == "delete_photo":
            try:
                image_id = int(request.form.get("image_id") or "0")
            except ValueError:
                image_id = 0
            filename = delete_seasonal_image(image_id)
            if filename:
                path = os.path.join(seasonal_upload_dir(), filename)
                if os.path.isfile(path):
                    os.remove(path)
            flash("Photo removed.", "ok")
            return redirect(url_for("admin_seasonal"))

        if action == "set_visible":
            listing = get_seasonal()
            show = request.form.get("active") == "1"
            save_seasonal(
                name=listing["name"],
                description=listing.get("description") or "",
                ingredients=listing.get("ingredients") or "",
                allergens=listing.get("allergens") or "",
                active=show,
            )
            flash(
                "Seasonal cookie is now visible on the website."
                if show
                else "Seasonal cookie is hidden from the website.",
                "ok",
            )
            nxt = request.form.get("next") or url_for("admin_seasonal")
            return redirect(nxt)

        selected = request.form.getlist("allergen")
        tree_nuts = request.form.get("tree_nuts") or ""
        save_seasonal(
            name=request.form.get("name") or "",
            description=request.form.get("description") or "",
            ingredients=request.form.get("ingredients") or "",
            allergens=_build_allergen_line(selected, tree_nuts),
            active=request.form.get("active") == "1",
        )
        uploaded = _save_uploaded_seasonal_photos(request.files.getlist("photos"))
        if uploaded:
            flash(f"Saved listing and added {uploaded} photo(s).", "ok")
        else:
            flash("Seasonal listing saved.", "ok")
        return redirect(url_for("admin_seasonal"))

    listing = get_seasonal()
    allergen_line = listing.get("allergens") or ""
    selected = []
    tree_nuts = ""
    for chunk in [c.strip() for c in allergen_line.split(",") if c.strip()]:
        low = chunk.lower()
        if low.startswith("tree nuts"):
            selected.append("Tree nuts")
            if "(" in chunk:
                tree_nuts = chunk.split("(", 1)[1].split(")", 1)[0].strip()
            continue
        for name in MAJOR_ALLERGENS:
            if name.lower() == low:
                selected.append(name)
                break
    return render_template(
        "admin/seasonal.html",
        listing=listing,
        major_allergens=MAJOR_ALLERGENS,
        selected_allergens=selected,
        tree_nuts=tree_nuts,
    )


@app.route("/admin/orders/clear", methods=["POST"])
@admin_required
def admin_clear_finished():
    """Hide finished orders in this batch. The rows stay in the database."""
    batch = _selected_batch()
    n = clear_finished_orders(batch)
    if n:
        noun = "order" if n == 1 else "orders"
        flash(f"Cleared {n} finished {noun}. Nothing was deleted.", "ok")
    else:
        flash("No finished orders to clear.", "ok")
    return redirect(url_for("admin_dashboard", batch=batch))


@app.route("/admin/orders/restore", methods=["POST"])
@admin_required
def admin_restore_cleared():
    """Remove the cleared stamp for this batch. Finished rows stay stored."""
    batch = _selected_batch()
    n = restore_cleared_orders(batch)
    if n:
        noun = "order" if n == 1 else "orders"
        flash(f"Restored {n} cleared {noun}.", "ok")
    else:
        flash("No cleared orders to restore.", "ok")
    return redirect(url_for("admin_dashboard", batch=batch, show_cleared=1))


@app.route("/admin/order/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_set_status(order_id):
    status = request.form.get("status", "new")
    if status in ORDER_STATUSES:
        set_order_status(order_id, status)
    return _dashboard_redirect(request.form.get("batch") or _selected_batch())


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database ready.")


@app.template_filter("localdt")
def localdt_filter(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%b %d, %Y %I:%M %p")
    except Exception:
        return iso_str


@app.template_filter("pickup_label")
def pickup_label_filter(day: str) -> str:
    if not day:
        return "—"
    return day.capitalize()


@app.template_filter("order_pickup_display")
def order_pickup_display_filter(order: dict) -> str:
    """Prefer full ISO pickup_date; fall back to day name + batch weekend."""
    pd = (order or {}).get("pickup_date") or ""
    if pd:
        return format_pickup_date(pd)
    day = (order or {}).get("pickup_day") or ""
    batch = (order or {}).get("batch_week") or ""
    if day and batch:
        dates = batch_pickup_dates(batch)
        if day in ("friday", "saturday", "sunday"):
            return dates.get(day, day.capitalize())
    return day.capitalize() if day else "—"


with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True, port=5000)
