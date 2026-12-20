"""A tiny fake shop, so PriceWatch can be tried (and tested) without scraping real stores.

Each product page publishes its price a different common way, and prices move every
DEMO_PERIOD seconds following a fixed pattern, so drops and target alerts happen during a demo.
"""

import html
import json
import time
from decimal import Decimal

DEMO_PERIOD = 600  # prices change every 10 minutes

PRODUCTS = {
    "wireless-earbuds": {"name": "Wireless Earbuds Pro", "base": 8999, "style": "json-ld",
                         "pattern": [1.0, 1.0, 0.95, 0.95, 0.9, 1.0, 1.05, 0.85]},
    "smart-watch": {"name": "Smart Watch S2", "base": 14500, "style": "meta",
                    "pattern": [1.0, 0.97, 0.97, 1.0, 0.93, 0.93, 1.02, 1.0]},
    "power-bank": {"name": "Power Bank 20000mAh", "base": 4250, "style": "plain",
                   "pattern": [1.0, 1.0, 1.0, 0.9, 0.9, 1.0, 0.8, 1.0]},
}


def price_at(slug: str, when: float | None = None) -> Decimal:
    product = PRODUCTS[slug]
    step = int((time.time() if when is None else when) // DEMO_PERIOD)
    factor = product["pattern"][step % len(product["pattern"])]
    return Decimal(round(product["base"] * factor / 10) * 10)  # round to 10 rupees


def page(slug: str) -> str:
    product = PRODUCTS[slug]
    name, price = html.escape(product["name"]), price_at(slug)
    head = ""
    if product["style"] == "json-ld":
        data = {"@context": "https://schema.org", "@type": "Product", "name": product["name"],
                "offers": {"@type": "Offer", "price": str(price), "priceCurrency": "PKR"}}
        head = f'<script type="application/ld+json">{json.dumps(data)}</script>'
    elif product["style"] == "meta":
        head = (f'<meta property="product:price:amount" content="{price}">'
                '<meta property="product:price:currency" content="PKR">')
    # "plain": no machine-readable price at all; PriceWatch needs a CSS selector (span.now).
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{name} - Demo Shop</title>{head}
<style>body{{font-family:system-ui;max-width:640px;margin:3rem auto}} .now{{font-size:2rem;color:#b91c1c}}</style>
</head><body><p><a href="./">Demo Shop</a></p><h1>{name}</h1>
<p>Price: <span class="now">Rs. {price:,}</span></p><p><button>Add to cart</button></p></body></html>"""


def index() -> str:
    items = "".join(f'<li><a href="{slug}">{html.escape(p["name"])}</a> - Rs. {price_at(slug):,}</li>'
                    for slug, p in PRODUCTS.items())
    return (f"<!doctype html><html><head><title>Demo Shop</title></head><body><h1>Demo Shop</h1>"
            f"<p>A fake shop whose prices change every {DEMO_PERIOD // 60} minutes.</p>"
            f"<ul>{items}</ul></body></html>")


# The CSS selector each demo product needs (empty: found automatically).
SELECTORS = {"wireless-earbuds": "", "smart-watch": "", "power-bank": "span.now"}
TARGETS = {"wireless-earbuds": Decimal(7700), "smart-watch": Decimal(13500), "power-bank": Decimal(3500)}
