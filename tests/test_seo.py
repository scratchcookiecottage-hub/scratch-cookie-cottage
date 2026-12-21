"""Search-appearance checks: titles, descriptions, JSON-LD, redirects, internal links."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

from freezegun import freeze_time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BANNED = re.compile(
    r"friday|gluten|vegan|allergen|same-day|same day|shipping|shipped|\bbest\b|healthy",
    re.I,
)


def _jsonld(html: str) -> list[dict]:
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return [json.loads(b) for b in blocks]


def _meta(html: str, attr: str, key: str) -> str:
    m = re.search(rf'<meta {attr}="{key}" content="([^"]*)"', html)
    return m.group(1) if m else ""


class SeoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        from blog import list_posts

        app.config["TESTING"] = True
        cls.client = app.test_client()
        cls.slugs = [p["slug"] for p in list_posts()]

    def get(self, path):
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    def test_every_public_page_has_unique_title_and_sane_description(self):
        paths = ["/", "/order", "/story", "/blog", "/markets", "/wholesale"] + [
            f"/blog/{s}" for s in self.slugs
        ]
        titles = {}
        for path in paths:
            with self.subTest(path=path):
                html = self.get(path)
                title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
                desc = _meta(html, "name", "description")
                self.assertTrue(title and desc)
                self.assertLessEqual(len(desc), 165, f"{path} description too long: {len(desc)}")
                self.assertGreaterEqual(len(desc), 70, path)
                self.assertEqual(_meta(html, "property", "og:description"), desc, path)
                self.assertEqual(_meta(html, "name", "twitter:description"), desc, path)
                self.assertNotIn(title, titles, f"duplicate title {path} / {titles.get(title)}")
                titles[title] = path
                self.assertIsNone(BANNED.search(title + " " + desc), f"{path}: {title} | {desc}")

    def test_home_has_site_name_and_bakery_markup_without_invented_facts(self):
        blocks = _jsonld(self.get("/"))
        types = [b.get("@type") for b in blocks]
        self.assertIn("Bakery", types)
        self.assertIn("WebSite", types)
        bakery = next(b for b in blocks if b.get("@type") == "Bakery")
        self.assertEqual(bakery["name"], "Scratch Cookie Cottage")
        names = {a["name"] for a in bakery["areaServed"]}
        self.assertEqual(names, {"Austin", "West Lake Hills"})
        for forbidden in ("telephone", "openingHours", "openingHoursSpecification",
                          "aggregateRating", "review", "streetAddress", "postalCode"):
            self.assertNotIn(forbidden, bakery)
            self.assertNotIn(forbidden, bakery["address"])

    def test_home_title_leads_with_keywords(self):
        html = self.get("/")
        self.assertIn("<title>Small-Batch Cookies in Austin, TX | Scratch Cookie Cottage</title>", html)

    def test_home_product_offer_markup_uses_live_prices(self):
        from config import Config

        html = self.get("/")
        graph = next(b for b in _jsonld(html) if "@graph" in b)["@graph"]
        by_name = {p["name"]: p for p in graph}
        self.assertEqual(len(graph), 6)
        self.assertEqual(
            by_name["Brown Butter Chocolate Chip"]["offers"]["price"],
            f"{Config.PRICE_INDIVIDUAL_CENTS / 100:.2f}",
        )
        self.assertEqual(
            by_name["Build-your-own six-pack of cookies"]["offers"]["price"],
            f"{Config.PRICE_SIX_PACK_CENTS / 100:.2f}",
        )
        self.assertEqual(
            by_name["Minis Pack"]["offers"]["price"],
            f"{Config.PRICE_MINIS_PACK_CENTS / 100:.2f}",
        )
        for p in graph:
            self.assertEqual(p["offers"]["priceCurrency"], "USD")
            self.assertNotIn("availability", p["offers"])

    def test_instagram_in_same_as(self):
        bakery = next(b for b in _jsonld(self.get("/")) if b.get("@type") == "Bakery")
        self.assertIn("https://www.instagram.com/scratchcookiecottage/", bakery["sameAs"])

    def test_links_page_has_jsonld_and_site_name(self):
        html = self.get("/links")
        self.assertIn("Bakery", [b.get("@type") for b in _jsonld(html)])
        self.assertIn('property="og:site_name"', html)

    def test_faq_only_where_real_qa_exists_and_matches_visible_text(self):
        with_faq = ["/order", "/markets", "/wholesale", "/blog/what-does-miso-do-in-cookies",
                    "/blog/fresh-cookie-delivery-austin", "/blog/small-batch-cookies-austin",
                    "/blog/soft-center-cookies-texture-guide", "/blog/corporate-cookies-austin"]
        for path in with_faq:
            with self.subTest(path=path):
                html = self.get(path)
                faq = next(b for b in _jsonld(html) if b.get("@type") == "FAQPage")
                self.assertIn('id="faq-title"', html)
                import html as htmllib
                visible = htmllib.unescape(html)
                for q in faq["mainEntity"]:
                    self.assertIn(q["name"], visible)
                    self.assertIn(q["acceptedAnswer"]["text"], visible)
                    self.assertIsNone(BANNED.search(q["name"] + q["acceptedAnswer"]["text"]))
        for path in ("/", "/story", "/blog", "/blog/sweet-and-salty-cookies",
                     "/blog/cookie-gift-box-austin", "/blog/triangle-farmers-market-austin"):
            with self.subTest(path=path):
                self.assertNotIn("FAQPage", [b.get("@type") for b in _jsonld(self.get(path))])

    def test_short_answer_and_modified_date(self):
        html = self.get("/blog/what-does-miso-do-in-cookies")
        self.assertIn('class="short-answer"', html)
        post = next(b for b in _jsonld(html) if b.get("@type") == "BlogPosting")
        self.assertEqual(post["dateModified"], "2026-11-20")
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertRegex(xml, r"/blog/what-does-miso-do-in-cookies</loc>\s*<lastmod>2026-11-20")

    def test_sitemap_core_pages_have_lastmod(self):
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        for loc in re.findall(r"<url>(.*?)</url>", xml, re.S):
            self.assertIn("<lastmod>", loc)

    def test_wholesale_has_h2(self):
        self.assertIn("<h2>Tell us about your order</h2>", self.get("/wholesale"))

    @freeze_time("2026-12-09 18:00:00")
    def test_order_has_h2_sections(self):
        html = self.get("/order")
        for heading in ("Your info", "Sunday delivery date", "Delivery address", "Payment"):
            self.assertIn(f"<h2>{heading}</h2>", html)
        self.assertNotIn("<h3>Payment</h3>", html)

    def test_website_markup_only_on_home(self):
        self.assertNotIn("WebSite", [b.get("@type") for b in _jsonld(self.get("/order"))])

    def test_posts_have_blogposting_and_breadcrumb(self):
        for slug in self.slugs:
            with self.subTest(slug=slug):
                html = self.get(f"/blog/{slug}")
                blocks = {b.get("@type"): b for b in _jsonld(html)}
                self.assertIn("BlogPosting", blocks)
                self.assertIn("BreadcrumbList", blocks)
                crumbs = blocks["BreadcrumbList"]["itemListElement"]
                self.assertEqual([c["position"] for c in crumbs], [1, 2, 3])
                self.assertTrue(crumbs[2]["item"].endswith(f"/blog/{slug}"))
                self.assertEqual(blocks["BlogPosting"]["author"]["@type"], "Organization")
                self.assertIn('aria-label="Breadcrumb"', html)

    def test_triangle_title_unchanged_but_description_not_stale(self):
        html = self.get("/blog/triangle-farmers-market-austin")
        self.assertIn(
            "<title>Find Us at the Triangle Farmers Market in Austin This Sunday — Scratch Cookie Cottage</title>",
            html,
        )
        self.assertNotIn("Nov 15", _meta(html, "name", "description"))
        self.assertIn("-og.jpg", _meta(html, "property", "og:image"))

    def test_post_hero_alt_is_descriptive_not_the_title(self):
        html = self.get("/blog/what-does-miso-do-in-cookies")
        self.assertIn(
            'alt="White miso peanut butter cookie with a cracked top and flaky '
            'sea salt on a white plate, Scratch Cookie Cottage Austin"',
            html,
        )
        self.assertIn('width="1205" height="1600"', html)

    def test_internal_links(self):
        html = self.get("/blog/what-does-miso-do-in-cookies")
        self.assertIn("More from the cottage kitchen", html)
        self.assertIn('href="/blog/sweet-and-salty-cookies"', html)
        self.assertIn('href="/order"', html)
        home = self.get("/")
        self.assertIn('href="/blog/what-does-miso-do-in-cookies"', home)
        self.assertIn("From the cottage kitchen", home)

    def test_redirects(self):
        for src, dst in (("/home", "/"), ("/order/", "/order"), ("/blog/", "/blog"),
                         ("/story/", "/story"), ("/blog/sweet-and-salty-cookies/",
                                                 "/blog/sweet-and-salty-cookies")):
            with self.subTest(src=src):
                resp = self.client.get(src)
                self.assertEqual(resp.status_code, 301)
                self.assertTrue(resp.headers["Location"].endswith(dst))
        resp = self.client.get("/order/?x=1")
        self.assertEqual(resp.status_code, 301)
        self.assertTrue(resp.headers["Location"].endswith("/order?x=1"))
        self.assertEqual(self.client.get("/definitely-not-a-page").status_code, 404)

    def test_redirects_do_not_touch_post_or_admin(self):
        # POST must never be redirected (forms/payments); admin keeps its own rules.
        self.assertNotEqual(self.client.post("/order").status_code, 301)
        self.assertNotEqual(self.client.get("/admin/login").status_code, 301)

    def test_sitemap_lists_every_post(self):
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        for slug in self.slugs:
            self.assertIn(f"/blog/{slug}</loc>", xml)


if __name__ == "__main__":
    unittest.main()
