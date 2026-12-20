from decimal import Decimal

import pytest

from app import demo_shop
from app.extract import ExtractError, extract_price, parse_price


@pytest.mark.parametrize("text, expected", [
    ("Rs. 1,299", "1299"), ("PKR 2,500.00", "2500.00"), ("$19.99", "19.99"),
    ("1.299,00 €", "1299.00"), ("12,5", "12.5"), ("1 234 567", "1234567"),
    ("CHF 1'250.50", "1250.50"), ("Price: 7", "7"), ("Rs 1,00,000", "100000"),
])
def test_parse_price(text, expected):
    assert parse_price(text) == Decimal(expected)


def test_parse_price_without_a_number():
    assert parse_price("Call for price") is None


def test_json_ld_offer():
    html = '<script type="application/ld+json">{"@type": "Product", "offers": {"price": 8999, "priceCurrency": "PKR"}}</script>'
    found = extract_price(html)
    assert (found.price, found.currency, found.source) == (Decimal(8999), "PKR", "JSON-LD")


def test_json_ld_in_a_graph_with_several_offers():
    html = ('<script type="application/ld+json">{"@graph": [{"@type": "WebPage"}, '
            '{"@type": ["Product"], "offers": [{"lowPrice": "1,499.50", "priceCurrency": "USD"}]}]}</script>')
    assert extract_price(html).price == Decimal("1499.50")


def test_broken_json_ld_is_skipped():
    html = ('<script type="application/ld+json">{not json</script>'
            '<meta property="og:price:amount" content="250">')
    assert extract_price(html).price == Decimal(250)


def test_meta_tags():
    html = '<meta property="product:price:amount" content="14500"><meta property="product:price:currency" content="PKR">'
    found = extract_price(html)
    assert (found.price, found.currency, found.source) == (Decimal(14500), "PKR", "meta tags")


def test_microdata():
    html = '<div itemscope><span itemprop="price" content="3999">Rs 3,999</span><meta itemprop="priceCurrency" content="PKR"></div>'
    found = extract_price(html)
    assert (found.price, found.currency) == (Decimal(3999), "PKR")


def test_css_selector_wins_over_markup():
    html = '<meta property="og:price:amount" content="999"><div class="sale">Now Rs. 799</div>'
    assert extract_price(html, "div.sale").price == Decimal(799)


def test_css_selector_that_matches_nothing():
    with pytest.raises(ExtractError, match="matched nothing"):
        extract_price("<p>Rs 100</p>", "span.price")


def test_page_without_a_price():
    with pytest.raises(ExtractError, match="No price found"):
        extract_price("<h1>Out of stock</h1>")


@pytest.mark.parametrize("slug", demo_shop.PRODUCTS)
def test_every_demo_shop_page_can_be_read(slug):
    found = extract_price(demo_shop.page(slug), demo_shop.SELECTORS[slug])
    assert found.price == demo_shop.price_at(slug)
