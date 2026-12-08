"""PB cleanup part 2: mixed group shots no longer show peanut-topped PB."""

import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import seo_overrides  # noqa: E402

BLOG = ROOT / "static" / "images" / "blog"
EXPECTED = {
    # Cropped to the top-left of the bag shot (PB row removed).
    "how-to-keep-cookies-fresh-austin.jpg": ("525c70b4b2d8ba5ffb507a2d6e28bb11", (1000, 562)),
    # Swapped for the holiday gift-bag chocolate chip photo.
    "cookie-delivery-west-lake-hills-austin.jpg": ("24db47321ec9d1cf33daa9888b370de2", (1600, 900)),
}
POSTS = {
    "how-to-keep-cookies-fresh.md": "how-to-keep-cookies-fresh-austin.jpg",
    "cookie-delivery-west-lake-hills-austin.md": "cookie-delivery-west-lake-hills-austin.jpg",
}


class MixedShotsTest(unittest.TestCase):
    def test_md5_and_dims(self):
        for name, (md5, dims) in EXPECTED.items():
            data = (BLOG / name).read_bytes()
            self.assertEqual(hashlib.md5(data).hexdigest(), md5, name)
            self.assertEqual(seo_overrides.HERO_DIMS[name], dims, name)
            self.assertLess(len(data), 400_000, name)

    def test_alts_do_not_mention_peanut_butter(self):
        for post, image in POSTS.items():
            text = (ROOT / "content" / "blog" / post).read_text(encoding="utf-8")
            alt = next(l for l in text.splitlines() if l.startswith("image_alt:")).lower()
            self.assertNotIn("peanut", alt, post)
            self.assertNotIn("peanut", str(getattr(seo_overrides, "HERO_ALT", {}).get(image, "")).lower())


if __name__ == "__main__":
    unittest.main()
