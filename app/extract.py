"""Finds the price on a product page.

Most shops publish the price in a machine-readable form for Google and social media, so that is
tried first; it survives redesigns far better than CSS selectors:
  1. a CSS selector you gave for this product (for pages without standard markup)
  2. JSON-LD (schema.org Product / Offer), used by Shopify, WooCommerce, Daraz and most big shops
  3. meta tags: product:price:amount / og:price:amount
  4. microdata: itemprop="price"
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup


class ExtractError(Exception):
    pass


@dataclass
class Found:
    price: Decimal
    currency: str
    source: str  # which method found it, shown in the dashboard


_NUMBER = re.compile(r"\d[\d.,'\s]*\d|\d")


def parse_price(text: str) -> Decimal | None:
    """'Rs. 1,299', 'PKR 2,500.00', '1.299,00 €', '$19.99' -> Decimal. None if there's no number.

    Separators: the last '.' or ',' followed by one or two digits is the decimal point; any other
    separator groups thousands. So '1,299' is 1299 and '12,5' is 12.5.
    """
    match = _NUMBER.search(text or "")
    if not match:
        return None
    raw = re.sub(r"[\s']", "", match.group())
    last = max(raw.rfind("."), raw.rfind(","))
    if last != -1 and 1 <= len(raw) - last - 1 <= 2:
        whole, fraction = raw[:last], raw[last + 1:]
    else:
        whole, fraction = raw, ""
    whole = re.sub(r"[.,]", "", whole)
    try:
        return Decimal(f"{whole}.{fraction}" if fraction else whole)
    except InvalidOperation:
        return None


def extract_price(html: str, css_selector: str = "") -> Found:
    soup = BeautifulSoup(html, "html.parser")

    if css_selector:
        node = soup.select_one(css_selector)
        if node is None:
            raise ExtractError(f"The selector {css_selector!r} matched nothing on the page")
        price = parse_price(node.get("content") or node.get_text(" "))
        if price is None:
            raise ExtractError(f"The selector {css_selector!r} matched, but it holds no price")
        return Found(price, _page_currency(soup), "your CSS selector")

    for finder in (_from_json_ld, _from_meta, _from_microdata):
        found = finder(soup)
        if found:
            return found
    raise ExtractError("No price found on the page. Add a CSS selector for this product.")


def _from_json_ld(soup) -> Found | None:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue
        for item in _walk(data):
            types = item.get("@type", [])
            types = types if isinstance(types, list) else [types]
            if "Product" not in types:
                continue
            offers = item.get("offers") or []
            for offer in offers if isinstance(offers, list) else [offers]:
                if not isinstance(offer, dict):
                    continue
                value = offer.get("price", offer.get("lowPrice"))
                if value is None and isinstance(offer.get("priceSpecification"), dict):
                    value = offer["priceSpecification"].get("price")
                price = parse_price(str(value)) if value is not None else None
                if price is not None:
                    return Found(price, str(offer.get("priceCurrency", "")), "JSON-LD")
    return None


def _walk(data):
    """Every dict in a JSON-LD document, including ones inside @graph lists."""
    if isinstance(data, dict):
        yield data
        for value in data.values():
            if isinstance(value, (dict, list)):
                yield from _walk(value)
    elif isinstance(data, list):
        for value in data:
            yield from _walk(value)


def _from_meta(soup) -> Found | None:
    for prefix in ("product", "og"):
        tag = soup.find("meta", property=f"{prefix}:price:amount")
        price = parse_price(tag.get("content", "")) if tag else None
        if price is not None:
            currency = soup.find("meta", property=f"{prefix}:price:currency")
            return Found(price, currency.get("content", "") if currency else "", "meta tags")
    return None


def _from_microdata(soup) -> Found | None:
    tag = soup.find(attrs={"itemprop": "price"})
    if tag is None:
        return None
    price = parse_price(tag.get("content") or tag.get_text(" "))
    if price is None:
        return None
    return Found(price, _page_currency(soup), "microdata")


def _page_currency(soup) -> str:
    tag = soup.find(attrs={"itemprop": "priceCurrency"})
    if tag is not None:
        return tag.get("content") or tag.get_text(strip=True)
    tag = soup.find("meta", property="product:price:currency")
    return tag.get("content", "") if tag else ""
