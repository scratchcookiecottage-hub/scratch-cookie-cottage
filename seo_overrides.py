"""Search-appearance overrides for blog posts and curated internal links.

Kept out of content/blog/*.md on purpose: those files carry date-specific
copy that gets re-staged (for example the Dec 21 revert of the Dec 6/13/20
market-Sunday text), and the admin blog editor rewrites front matter. This
module only changes the <title>, meta description and hero-image alt text.
It never changes the visible H1 or the post body.

Rules for anything added here:
  * no date-specific fulfillment text (keeps the Dec 21 revert simple)
  * no health, allergen, vegan, gluten-free, same-day, shipping or "best" claims
  * only facts already stated on the live site
"""

from __future__ import annotations

# slug -> <title> (without the " — Scratch Cookie Cottage" suffix) and meta description.
# Titles are written keyword-first and kept to about 50 characters so the useful part
# survives truncation; Google shows the site name separately from the title link.
# The visible H1 still comes from the post front matter.
POST_SEO: dict[str, dict[str, str]] = {
    "what-does-miso-do-in-cookies": {
        "title": "What Does Miso Do in Cookies? Taste, Salt & Umami",
        "description": (
            "Curious about miso in cookies? White miso adds a gentle salty, savory "
            "note that rounds out sweetness. See how it works in a peanut butter cookie."
        ),
    },
    "soft-center-cookies-texture-guide": {
        "title": "Cookie Texture Guide: Soft Centers & Golden Edges",
        "description": (
            "A plain-English guide to cookie texture: soft centers, golden edges and "
            "crunchy mix-ins, and how each shows up in our four Austin flavors."
        ),
    },
    "small-batch-cookies-austin": {
        "title": "Small-Batch Cookies in Austin: What It Really Means",
        "description": (
            "What “small batch” means to us: mixing from scratch, a weekly bake, and "
            "cookies made for weekend pickup in the Austin / West Lake Hills area."
        ),
    },
    "fresh-cookie-delivery-austin": {
        "title": "Austin Cookie Delivery: How Weekend Orders Work",
        "description": (
            "Order small-batch cookies for weekend cottage pickup or local delivery in "
            "Austin. See how the Wednesday cutoff, pickup and local delivery work."
        ),
    },
    "corporate-cookies-austin": {
        "title": "Corporate Cookies in Austin: Offices, Gifts & Teams",
        "description": (
            "Cookies for an Austin office meeting, client gift or team treat. Here’s "
            "how small-batch orders and wholesale inquiries work at Scratch Cookie Cottage."
        ),
    },
    "cookie-gift-box-austin": {
        "title": "Austin Cookie Gift Box: How to Build One",
        "description": (
            "Build a cookie gift box from small-batch flavors for hosts, birthdays, "
            "offices and thank-yous. Three easy six-pack combinations to start from."
        ),
    },
    "sweet-and-salty-cookies": {
        "title": "Sweet and Salty Cookies: Why the Pairing Works",
        "description": (
            "Why sweet and salty cookies taste so good, and how sea salt, caramel, miso "
            "and nuts show up in the Scratch Cookie Cottage menu."
        ),
    },
    # Title is intentionally NOT overridden (Mike: Triangle post title stays as is).
    # Only the stale "first appearance Sun, Nov 15" description is replaced, with
    # date-free wording so the Dec 21 revert does not need to touch it.
    "triangle-farmers-market-austin": {
        "description": (
            "Find Scratch Cookie Cottage at the Triangle Farmers Market in Austin: all "
            "four flavors plus Minis Packs, 10am-2pm at Triangle Commons Pocket Park."
        ),
    },
}

# Hero image filename -> truthful alt text (matches what each photo shows).
# Front matter `image_alt` wins over this; this wins over the post title.
HERO_ALT: dict[str, str] = {
    "white-miso-peanut-butter-cookie-austin.jpg": (
        "White miso peanut butter cookie with a cracked top and flaky sea salt "
        "on a white plate, Scratch Cookie Cottage Austin"
    ),
    "fresh-cookie-delivery-austin.jpg": (
        "White miso peanut butter cookie with a cracked top and flaky sea salt "
        "on a white plate, Scratch Cookie Cottage Austin"
    ),
    "cottage-kitchen-mise-en-place.jpg": (
        "Cottage kitchen mise-en-place with glass mixing bowls, digital scale, "
        "cookie scoops, whisk, and spatula"
    ),
    "austin-cookie-gift-box-macadamia.jpg": (
        "Five macadamia white chocolate cookies cooling on a wire rack"
    ),
    "corporate-cookies-austin.jpg": (
        "Five macadamia white chocolate cookies cooling on a wire rack"
    ),
    "scratch-cookie-cottage-mini-chocolate-chunk-cookies.jpg": (
        "Plate of mini chocolate chunk cookies topped with flaky sea salt"
    ),
    "salted-caramel-chocolate-pecan-cookies-austin.jpg": (
        "Close-up of a baked Salted Caramel Chocolate Pecan cookie topped with "
        "pecan halves, pools of caramel, dark chocolate chunks, and flaky sea salt"
    ),
}

# Hero image filename -> (width, height) in pixels, so the browser can reserve
# space before the image loads (Core Web Vitals: CLS). Aspect ratio only; CSS
# keeps height:auto so nothing is stretched. Re-check if a file is replaced with
# a different crop.
HERO_DIMS: dict[str, tuple[int, int]] = {
    "white-miso-peanut-butter-cookie-austin.jpg": (1205, 1600),
    "fresh-cookie-delivery-austin.jpg": (1205, 1600),
    "cottage-kitchen-mise-en-place.jpg": (904, 1200),
    "austin-cookie-gift-box-macadamia.jpg": (1168, 880),
    "corporate-cookies-austin.jpg": (1168, 880),
    "scratch-cookie-cottage-mini-chocolate-chunk-cookies.jpg": (1600, 1541),
    "brown-butter-chocolate-chip-cookies-austin.jpg": (1600, 900),
    "cookie-delivery-west-lake-hills-austin.jpg": (1600, 900),
    "holiday-cookie-gifts-austin.jpg": (1600, 900),
    "how-to-keep-cookies-fresh-austin.jpg": (1000, 562),
    "salted-caramel-chocolate-pecan-cookies-austin.jpg": (1600, 1067),
}

# Curated "keep reading" links shown under each post (anchor text = post title).
# Missing/unpublished slugs are skipped, so new posts can be added here ahead of time.
RELATED: dict[str, list[str]] = {
    "what-does-miso-do-in-cookies": [
        "sweet-and-salty-cookies",
        "soft-center-cookies-texture-guide",
        "cookie-gift-box-austin",
    ],
    "sweet-and-salty-cookies": [
        "what-does-miso-do-in-cookies",
        "cookie-gift-box-austin",
        "soft-center-cookies-texture-guide",
    ],
    "soft-center-cookies-texture-guide": [
        "small-batch-cookies-austin",
        "what-does-miso-do-in-cookies",
        "sweet-and-salty-cookies",
    ],
    "small-batch-cookies-austin": [
        "soft-center-cookies-texture-guide",
        "what-does-miso-do-in-cookies",
        "fresh-cookie-delivery-austin",
    ],
    "fresh-cookie-delivery-austin": [
        "cookie-gift-box-austin",
        "corporate-cookies-austin",
        "small-batch-cookies-austin",
    ],
    "cookie-gift-box-austin": [
        "fresh-cookie-delivery-austin",
        "corporate-cookies-austin",
        "sweet-and-salty-cookies",
    ],
    "corporate-cookies-austin": [
        "cookie-gift-box-austin",
        "fresh-cookie-delivery-austin",
        "small-batch-cookies-austin",
    ],
    "triangle-farmers-market-austin": [
        "fresh-cookie-delivery-austin",
        "small-batch-cookies-austin",
        "what-does-miso-do-in-cookies",
    ],
}

# Posts linked from the home page "From the cottage kitchen" block, in order.
HOME_FEATURED: list[str] = [
    "what-does-miso-do-in-cookies",
    "soft-center-cookies-texture-guide",
    "fresh-cookie-delivery-austin",
]


# ── Answer-first copy (AEO) ────────────────────────────────────────────────
# "Short answer" shown under the date on a post. Every sentence restates a fact the
# post body (or the order page) already says. Date-free, so the Dec 21 revert of the
# post bodies never needs to touch it.
POST_ANSWER: dict[str, str] = {
    "what-does-miso-do-in-cookies": (
        "In a cookie, white miso tastes gently salty and savory (umami), not like soup. "
        "It rounds out the sweetness and makes peanut butter taste deeper. In baking, "
        "miso is a fermented soybean paste used like a seasoning, and white miso is the "
        "milder, slightly sweeter kind."
    ),
    "fresh-cookie-delivery-austin": (
        "Choose your cookies on the order page, pick a weekend date, then choose "
        "cottage pickup or local delivery. Same-weekend orders close Wednesday at 11:59 "
        "PM Central; after that, pick a future weekend."
    ),
    "small-batch-cookies-austin": (
        "For us, small batch means every cookie is mixed, scooped and baked from scratch "
        "in a cottage kitchen, and we bake for the orders that came in each weekend "
        "instead of keeping a case stocked all week."
    ),
    "soft-center-cookies-texture-guide": (
        "A soft center comes from a dough built on butter and brown sugar and from "
        "careful handling: resting the dough, scoop size and bake time all matter. We "
        "aim for a tender middle, not underbaked dough, with a light golden edge for contrast."
    ),
    "corporate-cookies-austin": (
        "For a few boxes, order online: cookies are $4 each and build-your-own six-packs "
        "are $22, mixing any current flavors. For larger counts, recurring drops or "
        "custom mixes, send a wholesale inquiry with the date, quantity, flavors and "
        "pickup or delivery, and we follow up by email."
    ),
}

# dateModified for BlogPosting + sitemap lastmod, from the real live edits
# (Nov 19-20 weekend/market-Sunday copy, Dec 4 six-pack price). Front matter
# `updated:` wins if a post ever sets it. Update when a post is genuinely edited.
POST_UPDATED: dict[str, str] = {
    "what-does-miso-do-in-cookies": "2026-11-20",
    "cookie-gift-box-austin": "2026-11-20",
    "fresh-cookie-delivery-austin": "2026-12-04",
    "corporate-cookies-austin": "2026-12-04",
    "soft-center-cookies-texture-guide": "2026-12-04",
    "small-batch-cookies-austin": "2026-12-04",
    "sweet-and-salty-cookies": "2026-12-04",
    "triangle-farmers-market-austin": "2026-11-19",
}

# Real Q&A only (each answer restates facts already on the live site). Rendered as a
# visible "Quick answers" section AND as FAQPage JSON-LD built from the same list.
# Note: Google retired the FAQ rich result in May 2026, so this is for readers and
# for answer engines that read the markup, not for a Google rich result.
POST_FAQ: dict[str, list[tuple[str, str]]] = {
    "what-does-miso-do-in-cookies": [
        (
            "What does miso taste like in a cookie?",
            "A gentle salty note and savory depth. In a miso cookie the goal is balance, "
            "not an obviously salty dessert: the sweetness feels rounded and the peanut "
            "butter lingers a little longer.",
        ),
        (
            "What is miso in baking?",
            "Miso is a fermented paste traditionally made from soybeans, salt and koji, a "
            "cultured grain. White miso, also called shiro miso, is generally milder and a "
            "little sweeter than darker varieties, which is why bakers often use it in desserts.",
        ),
        (
            "Which Scratch Cookie Cottage cookie has miso in it?",
            "White Miso Peanut Butter: creamy peanut butter with a gentle savory depth from "
            "white miso. It is $4.00 each and you can add it to a build-your-own six-pack.",
        ),
    ],
    "fresh-cookie-delivery-austin": [
        (
            "When do weekend orders close?",
            "Same-weekend orders close Wednesday at 11:59 PM Central. After that you can "
            "still order for a future weekend.",
        ),
        (
            "Is there a minimum for local delivery?",
            "Local delivery is available on cookie totals of $20 or more within the ZIP "
            "codes listed on the order page.",
        ),
        (
            "How do I get the cottage pickup address?",
            "We email the cottage address after you place a cottage pickup order.",
        ),
    ],
    "small-batch-cookies-austin": [
        (
            "What does small batch mean at Scratch Cookie Cottage?",
            "Every cookie is mixed, scooped and baked from scratch in a cottage kitchen in "
            "the Austin / West Lake Hills area, in batches sized for the weekend's orders.",
        ),
        (
            "Do you keep cookies in stock all week?",
            "No. We bake for the orders that come in each weekend rather than keeping a "
            "walk-in case stocked.",
        ),
    ],
    "soft-center-cookies-texture-guide": [
        (
            "What makes the center of a cookie soft?",
            "Dough built on butter and brown sugar, plus resting the dough, choosing the "
            "right scoop size and the right bake time. A soft center should feel tender, "
            "not like underbaked dough.",
        ),
        (
            "Why do cookies need golden edges?",
            "A light golden rim gives structure and contrast so the soft center has "
            "something to push against. Too pale can feel floppy; too dark can taste bitter.",
        ),
    ],
    "corporate-cookies-austin": [
        (
            "How do I order cookies for an Austin office?",
            "For a few boxes, use the online order page: cookies are $4 each and "
            "build-your-own six-packs are $22, mixing any current flavors.",
        ),
        (
            "When should I send a wholesale inquiry instead?",
            "For higher volume, multiple client gift boxes, a standing weekly or monthly "
            "order, or help choosing a mix for a group. Include the date, approximate "
            "quantity, preferred flavors and whether you need pickup or delivery.",
        ),
        (
            "Can you deliver to my office?",
            "Local delivery is available on cookie totals of $20 or more within the ZIP "
            "codes listed on the order page.",
        ),
    ],
}


def page_faq(path: str, ctx: dict) -> list[tuple[str, str]]:
    """Q&A for a URL path, or [] when there is no real Q&A for that page.

    `ctx` carries live values (prices, market dates) so answers never hard-code them.
    """
    if path.startswith("/blog/"):
        return list(POST_FAQ.get(path[len("/blog/"):], []))

    money = ctx["money"]
    if path == "/order":
        items = [
            (
                "How do I order cookies for weekend pickup in Austin?",
                "Choose your cookies, pick "
                + ("a Saturday or Sunday" if ctx.get("sunday_pickup_enabled") else "a Saturday")
                + " on the calendar, choose cottage pickup or local delivery, and pay by "
                "card when you place the order. We email the cottage address after a "
                "cottage pickup order.",
            ),
            (
                "When do orders close for the weekend?",
                "Same-weekend orders close Wednesday at 11:59 PM Central. After that, "
                "choose a future weekend.",
            ),
            (
                "How much do the cookies cost?",
                f"{money(ctx['price_individual'])} each, a build-your-own six-pack is "
                f"{money(ctx['price_six_pack'])}, and a Minis Pack is "
                f"{money(ctx['price_minis_pack'])} for {ctx['minis_per_pack']} mini cookies "
                "of a single flavor.",
            ),
            (
                "Do you deliver?",
                f"Yes. Local delivery is available on cookie totals of {money(ctx['delivery_min'])} "
                "or more within the delivery ZIP codes shown on the map on this page. "
                "The delivery fee is shown on the order form before you pay.",
            ),
        ]
        if ctx.get("market_dates_active"):
            m = ctx["sunday_market"]
            items.append(
                (
                    "What about Sundays at the Triangle Farmers Market?",
                    f"On {ctx['market_dates']} we are at the {m['name']}, "
                    f"{ctx['market_hours']}, {m['place']}, {m['address']}. Those Sundays "
                    "are market pickup only, with no cottage pickup and no delivery.",
                )
            )
        return items

    if path == "/markets" and ctx.get("market_dates_active") and not ctx.get("markets_paused"):
        m = ctx["sunday_market"]
        return [
            (
                "Where can I get Scratch Cookie Cottage cookies at the Triangle Farmers Market?",
                f"At the {m['name']}: {m['place']}, {m['address']}, on {ctx['market_dates']}, "
                f"{ctx['market_hours']}.",
            ),
            (
                "Can I order ahead for market pickup?",
                "Yes. Order online and choose Market pickup for that Sunday.",
            ),
            (
                "Is there cottage pickup or delivery on market Sundays?",
                "No. Market Sundays are market pickup only. Saturdays and the other "
                "Sundays are cottage pickup or local delivery.",
            ),
        ]

    if path == "/wholesale":
        return [
            (
                "What can I ask for on the wholesale page?",
                "Events, offices, gift boxes, or larger standing orders. Tell us what you "
                "need and we follow up by email.",
            ),
            (
                "What should I include in my inquiry?",
                "The event date, quantity, flavors, whether you want delivery or pickup, "
                "and anything custom.",
            ),
        ]
    return []
