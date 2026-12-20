from decimal import Decimal

from app.db import Product, make_sessionmaker
from app.web import create_app, last_change, sparkline
from tests.conftest import json_ld_page, login, make_settings

URL = "https://shop.example/item"


def products(settings):
    with make_sessionmaker(settings.database_url)() as db:
        return db.query(Product).all()


def test_dashboard_needs_the_login(settings, fetcher, notifier):
    app = create_app(settings, fetcher=fetcher, notifier=notifier)
    assert login(app, None).get("/").status_code == 401
    assert login(app, "admin", "wrong").get("/").status_code == 401
    assert login(app).get("/").status_code == 200


def test_dashboard_is_off_without_a_password(tmp_path, fetcher, notifier):
    app = create_app(make_settings(tmp_path, dashboard_password=""), fetcher=fetcher, notifier=notifier)
    assert login(app, "admin", "").get("/").status_code == 503


def test_test_button_shows_the_price_without_saving(client, web, settings):
    web.set(URL, json_ld_page(8999))
    res = client.post("/products", data={"name": "Earbuds", "url": URL, "action": "test"})
    assert res.status_code == 200 and "Found PKR 8,999 (from JSON-LD)" in res.text
    assert products(settings) == []


def test_test_button_explains_failures(client, web):
    web.set(URL, "<p>no price here</p>")
    res = client.post("/products", data={"name": "Earbuds", "url": URL, "action": "test"})
    assert "Add a CSS selector" in res.text


def test_add_product_checks_it_right_away(client, web, settings):
    web.set(URL, json_ld_page(8999))
    res = client.post("/products", data={"name": "Earbuds", "url": URL, "target_price": "7,500"},
                      follow_redirects=False)
    assert res.status_code == 303
    [product] = products(settings)
    assert (product.last_price, product.target_price) == (Decimal(8999), Decimal(7500))
    page = client.get(res.headers["location"])
    assert "PKR 8,999" in page.text and "PKR 7,500" not in page.text  # target shown in the form field
    assert "Earbuds" in client.get("/").text


def test_invalid_products_are_rejected(client, settings):
    for data in ({"name": "", "url": URL}, {"name": "X", "url": "shop.example/item"},
                 {"name": "X", "url": URL, "target_price": "cheap"}):
        assert client.post("/products", data=data).status_code == 400
    assert products(settings) == []


def test_edit_check_now_and_delete(client, web, settings):
    web.set(URL, json_ld_page(1000))
    location = client.post("/products", data={"name": "Item", "url": URL}, follow_redirects=False).headers["location"]
    client.post(location, data={"target_price": "900", "css_selector": ""})  # active unticked = paused
    [product] = products(settings)
    assert product.target_price == Decimal(900) and not product.active
    web.set(URL, json_ld_page(850))
    client.post(f"{location}/check")
    assert products(settings)[0].last_price == Decimal(850)
    client.post(f"{location}/delete")
    assert products(settings) == []


def test_posts_from_other_sites_are_refused(client, web, settings):
    web.set(URL, json_ld_page(1))
    res = client.post("/products", data={"name": "X", "url": URL}, headers={"Origin": "https://evil.example"})
    assert res.status_code == 403 and products(settings) == []


def test_demo_shop_and_seed(tmp_path, fetcher, notifier):
    settings = make_settings(tmp_path, seed_demo=True)
    client = login(create_app(settings, fetcher=fetcher, notifier=notifier))
    create_app(settings, fetcher=fetcher, notifier=notifier)  # a restart must not add them twice
    with make_sessionmaker(settings.database_url)() as db:
        seeded = db.query(Product).all()
        assert len(seeded) == 3 and all(len(p.checks) == 12 and p.check_every_minutes == 10 for p in seeded)
    assert "Smart Watch S2" in client.get("/").text
    assert client.get("/demo-shop/power-bank").status_code == 200
    assert client.get("/demo-shop/nope").status_code == 404
    assert client.get("/health").json() == {"ok": True}


def test_sparkline():
    assert sparkline([Decimal(1)]) == ""
    assert sparkline([Decimal(10), Decimal(20)], width=100, height=20) == "0.0,18.0 100.0,2.0"


def test_last_change_looks_past_unchanged_checks():
    assert last_change([Decimal(14500), Decimal(14060), Decimal(14060)]) == -3.0344827586206895
    assert last_change([Decimal(100), Decimal(100)]) is None and last_change([]) is None
