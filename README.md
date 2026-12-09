# Scratch Cookie Cottage — Order System

Flask storefront for **Scratch Cookie Cottage**:

- **Individual cookies** — $4.00 each  
- **Build-your-own 6-pack** (half dozen) — $22.00  
- **Minis Pack** — $10.00 (8 minis, one flavor)  
- Flavors: Brown Butter Chocolate Chip, Macadamia White Chocolate, Salted Caramel Chocolate Pecan, White Miso Peanut Butter  
- **Order anytime** for pickup at the Triangle Farmers Market (pickup only, card only, no sampling)  
- **Market dates:** choose a listed market Sunday (`MARKET_SUNDAY_DATES`)  
- **Weekly cutoff:** after Wednesday 11:59 PM Central, that week's market Sunday is closed  
- **Stripe** card checkout (embedded on-site) + email receipt  
- **Admin** bake sheet: cookie counts by flavor, orders, Sat/Sun split  
- **Merch** via Printify Pop-Up Store (24/7, third-party fulfillment)

## Quick start (Windows)

```powershell
cd $env:USERPROFILE\Documents\scratch-cookie-cottage
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
notepad .env
python app.py
```

Open:

- Storefront: http://127.0.0.1:5000  
- Order: http://127.0.0.1:5000/order  
- Our Story: http://127.0.0.1:5000/story  
- Blog: http://127.0.0.1:5000/blog  
- Markets: http://127.0.0.1:5000/markets  
- Admin: http://127.0.0.1:5000/admin  
- Merch: http://127.0.0.1:5000/merch  

## What you need to provide

### 1. Stripe (card payments + email receipts)

| Item | Where to get it |
|------|-----------------|
| **Secret key** `sk_test_…` / `sk_live_…` | [Stripe Dashboard → Developers → API keys](https://dashboard.stripe.com/apikeys) |
| **Publishable key** `pk_test_…` / `pk_live_…` | Same page |
| **Business details** | Settings → Business (name, support email, address for receipts) |

**Email receipts (yes — Stripe does this):**

1. In the app we set `receipt_email` and `customer_email` on checkout.  
2. In Stripe Dashboard: **Settings → Business → Customer emails** → enable **Successful payments**.  
3. Customers who pay by card get a Stripe receipt email automatically.

Put keys in `.env`:

```
STRIPE_SECRET_KEY=sk_test_...
STRIPE_PUBLISHABLE_KEY=pk_test_...
PUBLIC_BASE_URL=http://127.0.0.1:5000
```

Without Stripe keys, the site still works with **pay at pickup** only.

### 2. Admin login

Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env` before going live.

### 3. Printify merch (optional API)

Merch works **today** by linking to your Pop-Up Store (`PRINTIFY_SHOP_URL`). No API required for that.

For a deeper on-site merch checkout later:

| Item | Where |
|------|--------|
| **API token** | [Printify → Account → API](https://printify.com/app/account/api) (Personal Access Token) |
| **Shop ID** | Printify shop settings / API shops list |

```
PRINTIFY_SHOP_URL=https://scratchcookiecottage.printify.me/
PRINTIFY_API_TOKEN=
PRINTIFY_SHOP_ID=
```

### 4. Salted Caramel photos

Add image URLs in `config.py` under `salted_caramel` (`img_default` / `img_hover`), or place files under `static/images/` and point the paths there. Facebook CDN links expire — host images yourself when you can.

## Ordering & weekly pickup cutoff

**Market pickup only** (Dec 9, 2026). The only way to order is pickup at the Triangle Farmers Market, Sundays 10am–2pm, Triangle Commons Pocket Park, 722 W. 46th St., Austin, TX 78751 (near 45th and Guadalupe). Pickup only, card only, no sampling. Cottage pickup and local delivery are gone: the server rejects any `fulfillment` value other than `market` and any date that is not a listed, still-open market Sunday.

**Prices** (defaults in `config.py`):

- **Individual cookies** — $4.00 each (`PRICE_INDIVIDUAL_CENTS`, 400)
- **Build-your-own 6-pack** — $22.00 (`PRICE_SIX_PACK_CENTS`, 2200). The mix must total a multiple of 6 cookies. Each set of 6 is one pack.
- **Minis Pack** — $10.00 (`PRICE_MINIS_PACK_CENTS`, 1000) for 8 mini cookies (`MINIS_PER_PACK`). One flavor per pack; flavors are not mixed.

**Market dates.** `Config.MARKET_SUNDAY_DATES` is the one list of orderable dates (default Dec 6, 13 and 20, 2026; override with `MARKET_SUNDAY_DATES` in `.env`, comma-separated ISO Sundays). **Add new dates there to keep taking orders.** After the last listed date (or once its cutoff passes) the order page shows "Next market dates are coming soon", takes no orders, and the rest of the site keeps working. Past dates drop off on their own. An empty list means ordering is closed.

| Order placed | Sun Dec 13 | Sun Dec 20 |
|--------------|------------|------------|
| By Wed Dec 9, 11:59 PM Central | **Open** | Open |
| Thu Dec 10 – Wed Dec 16, 11:59 PM | Closed | **Open** |
| After Wed Dec 16, 11:59 PM | Closed | Closed (coming soon until new dates are added) |

The cutoff is Wednesday 11:59 PM Central (`CUTOFF_WEEKDAY` / `CUTOFF_HOUR` / `CUTOFF_MINUTE`, `TIMEZONE`) for the Sunday of that same week. A market Sunday shares its Monday batch key (the Monday before it).

**Stored value.** New orders are stored with `fulfillment = "pickup"` (the value the admin pages, packing labels and Android admin app already read), `pickup_day = "sunday"`, the market date in `pickup_date`, an empty `address`, `delivery_fee_cents = 0`, and the kitchen note `MARKET PICKUP: Triangle Farmers Market, 10am-2pm` (packing labels read it as a market handoff). Older `delivery` and cottage-pickup orders keep rendering as before. `DELIVERY_*` and `SUNDAY_PICKUP_ENABLED` are no longer read.

Change `TIMEZONE` / `CUTOFF_*` / `PICKUP_WEEKS_AHEAD` / `MARKET_SUNDAY_DATES` / `PRICE_*` in `.env`.

Batch week in admin is based on the **chosen pickup date’s weekend**, not the day the order was placed.

## Admin & printing

1. Log in at `/admin`  
2. Pick the batch week  
3. **Cookie counts** — how many of each flavor to bake (singles + 6-pack mix)  
4. **Print labels** — 4×2 thermal PDF. Choose **Cookie label (single)** (Regular, 1 ct) or **Mini pack label (8 ct)** (Mini, 8 ct). The same page prints 2 in round logo stickers. Labels do not show a net weight.  
5. **Print order list** — names, Sat/Sun, items, paid vs collect (letter size)  
6. **Print bake sheet** — totals for the oven (letter size)  

## Printing labels (MUNBYN 4×2 thermal)

**Print labels** builds one PDF, `labels-4x2.pdf`. Every page is 4 in wide × 2 in tall, one label per page. Packing labels for paid orders come first (customer, order number, pickup, market, or delivery, date, and items). A long order continues on another packing label, marked 1 of 2, instead of leaving items off. Cottage-food cookie labels follow. The order list and the bake sheet stay letter-size.

Two choices, not a toggle:

- **Cookie label (single)** — the count line is `Regular, 1 ct`.
- **Mini pack label (8 ct)** — the count line is `Mini, 8 ct`. One flavor per pack.

Net weight is not printed. Each label shows Scratch Cookie Cottage, the flavor plus “Cookies” (minis add “Mini”), a Contains line that names the tree nuts, `DSHS ID #17384`, and the exact cottage-food disclosure. **Preview** downloads the PDF. **Print** in the SCC Admin app sends that card’s PDF straight to the paired printer (`?inline=1` through `SCCPrinter`).

Run the printer’s label-gap calibration once when you load a roll.

### From the phone

In the SCC Admin app, **Print** on either cookie card sends that card’s PDF straight to the paired printer, and **Print** in the stickers section sends the 2×2 sticker PDF. **Test print** there is one 2×2 sticker. **Preview** downloads the cookie PDF. See `android-admin/README.md` for pairing.

Otherwise, open the PDF in the MUNBYN app, or use Android’s print sheet. Paper size 4×2 in. Scale **Actual size / 100%**. No margins. No dithering or photo mode.

### From a PC

Install the MUNBYN driver for that model. Set the paper to 4.00 × 2.00 in, media “label with gaps”. In Chrome, Edge, or Acrobat: scale **Actual size / 100%**, margins none, paper = that 4×2 size. Don’t use Fit.

Print one page first. If the disclosure box is clipped, check the paper size and that scaling is 100%. If the ingredient text looks light, raise the darkness one notch. Direct-thermal labels fade in heat and sunlight.

## Printing logo stickers (MUNBYN 2 in circle)

**Print stickers**, on the Print labels page, downloads `logo-stickers-2in.pdf`. Each page is 2×2 in with the logo centered, one sticker per page. Load the 2 in round roll, set the paper to 2×2 in (50×50 mm), scale **Actual size / 100%**, turn dithering off, and run label calibration after switching rolls.

## Deploy

1. Host on Render, Railway, Fly.io, etc.  
2. Set the same env vars (use **live** Stripe keys in production)  
3. Point `www.scratchcookiecottage.com` DNS at the host  
4. Set `PUBLIC_BASE_URL=https://www.scratchcookiecottage.com`  

Your site is currently on **Google Sites**, which cannot run this Flask app. Options:

- Run this app on a free/cheap host and either replace Google Sites or link **Order Cookies** from Google Sites to your app URL  
- Or put the domain’s DNS on the host that runs Flask  

## Tests

```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests
```

## Project layout

```
app.py              # Routes: storefront, order, Stripe, admin
config.py           # Catalog, prices, env
db.py               # SQLite orders
order_window.py     # Mon–Wed open / cutoff
labels/             # 4×2 thermal labels and 2×2 logo stickers
templates/          # Pages
static/             # CSS & JS
data/orders.db      # Created automatically
```

## Security

- Change the default admin password before production  
- Never commit `.env` or Stripe secret keys  
- Use HTTPS in production  
