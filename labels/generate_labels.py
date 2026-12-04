"""
Scratch Cookie Cottage — Texas cottage-food label copy.

Flavor text, allergens, the DSHS id, and the required disclosure live here
so every printed label uses the same words. Drawing is in labels/thermal.py
(one 4×2 in page per label, for the MUNBYN thermal printer).

Uses the DSHS unique identification number in place of the home address
(Texas Health & Safety Code §437.0193(b-1)).
"""

from pathlib import Path

DIR = Path(__file__).resolve().parent
LOGO = DIR / "logo.png"

# --- edit these before printing for sale ---
BUSINESS_NAME = "Scratch Cookie Cottage"
# Texas HSC §437.0193(b-1): DSHS unique ID may replace the home address
DSHS_ID = "17384"
PRODUCER_LINE = f"DSHS ID #{DSHS_ID}"
WEBSITE = "scratchcookiecottage.com"

# Net weight in grams, keyed by (flavor id, "regular" or "mini").
# Leave an entry out to print no weight for that pack size. Mini is never
# copied or scaled from the regular weight (no regular/8). The print page
# has a separate Net Wt field on the single-cookie card and on the mini
# card; each one overrides only that size. Cookie ids work too:
# chocolate_chip, macadamia, salted_caramel, peanut_butter.
#
#   ("brown-butter-chocolate-chip", "regular"): ...
#   ("brown-butter-chocolate-chip", "mini"): ...
#   ("macadamia-white-chocolate", "regular"): ...
#   ("macadamia-white-chocolate", "mini"): ...
#   ("salted-caramel-chocolate-pecan", "regular"): ...
#   ("salted-caramel-chocolate-pecan", "mini"): ...
#   ("white-miso-peanut-butter", "regular"): ...
#   ("white-miso-peanut-butter", "mini"): ...
#   ("seasonal", "regular"): ...
#   ("seasonal", "mini"): ...
DEFAULT_NET_WEIGHTS_G: dict[tuple[str, str], float] = {}

# Texas Health & Safety Code §437.0193 — must be exact, all caps
DISCLOSURE = (
    "THIS PRODUCT WAS PRODUCED IN A PRIVATE RESIDENCE THAT IS NOT "
    "SUBJECT TO GOVERNMENTAL LICENSING OR INSPECTION."
)

CROSS_CONTACT = "Made in a kitchen that also processes peanuts and tree nuts."

FLAVORS = [
    {
        "id": "brown-butter-chocolate-chip",
        "name": "Brown Butter Chocolate Chip",
        "contains": "Contains: Wheat, Eggs, Milk, Soy",
        "ingredients": (
            "Unbleached Flour, Dark Brown Sugar, Butter, Chocolate, "
            "Eggs, Vanilla Bean Extract, Salt."
        ),
    },
    {
        "id": "macadamia-white-chocolate",
        "name": "Macadamia White Chocolate",
        "contains": "Contains: Wheat, Eggs, Milk, Soy, Tree nuts (Macadamia, Almonds)",
        "ingredients": (
            "Unbleached Flour, Sugar, Butter, Macadamia Nuts, White Chocolate, "
            "Brown Sugar, Eggs, Milk Powder, Salt, Vanilla Bean Extract, "
            "Almond Extract, Vanilla Bean."
        ),
    },
    {
        "id": "salted-caramel-chocolate-pecan",
        "name": "Salted Caramel Chocolate Pecan",
        "contains": "Contains: Wheat, Eggs, Milk, Soy, Tree nuts (Pecans)",
        "ingredients": (
            "Unbleached Flour, Dark Brown Sugar, Butter, Chocolate, Sugar, "
            "Eggs, Pecan, Milk Powder, Caramel, Vanilla Bean Extract, Salt."
        ),
    },
    {
        "id": "white-miso-peanut-butter",
        "name": "White Miso Peanut Butter",
        "contains": "Contains: Wheat, Eggs, Milk, Soy, Peanuts, Tree nuts (Almonds)",
        "ingredients": (
            "Unbleached Flour, Peanut Butter, Butter, Sugar, Brown Sugar, "
            "Peanuts, Eggs, White Miso, Vanilla, Honey, Almond Extract, Salt."
        ),
    },
]

# Order-catalog cookie_id -> label flavor id
COOKIE_ID_TO_FLAVOR_ID = {
    "chocolate_chip": "brown-butter-chocolate-chip",
    "macadamia": "macadamia-white-chocolate",
    "salted_caramel": "salted-caramel-chocolate-pecan",
    "peanut_butter": "white-miso-peanut-butter",
}
FLAVOR_BY_ID = {f["id"]: f for f in FLAVORS}


def flavor_for_cookie_id(cookie_id: str):
    flavor_id = COOKIE_ID_TO_FLAVOR_ID.get(cookie_id, cookie_id)
    return FLAVOR_BY_ID.get(flavor_id)
