from datetime import timedelta
from decimal import Decimal

from app.checker import check_product, due_products, money
from app.db import Alert, Product, utcnow
from tests.conftest import json_ld_page

URL = "https://shop.example/item"


def add(db, **fields):
    product = Product(name="Earbuds", url=URL, **fields)
    db.add(product)
    db.commit()
    return product


def check(db, product, fetcher, notifier, settings, price=None, minutes=0):
    return check_product(db, product, fetcher=fetcher, notifier=notifier, settings=settings,
                         now=utcnow() + timedelta(minutes=minutes))


def test_first_check_records_the_price(db, web, fetcher, notifier, settings):
    web.set(URL, json_ld_page(8999))
    product = add(db)
    result = check(db, product, fetcher, notifier, settings)
    assert result.price == Decimal(8999) and product.last_price == Decimal(8999)
    assert product.currency == "PKR" and notifier.sent == []


def test_price_drop_alert(db, web, fetcher, notifier, settings):
    product = add(db)
    web.set(URL, json_ld_page(10000))
    check(db, product, fetcher, notifier, settings)
    web.set(URL, json_ld_page(9000))
    check(db, product, fetcher, notifier, settings, minutes=60)
    assert len(notifier.sent) == 1
    subject, text = notifier.sent[0]
    assert "dropped 10%" in subject and "PKR 10,000 to PKR 9,000" in text
    assert db.query(Alert).one().kind == "drop"


def test_small_drops_and_rises_are_quiet(db, web, fetcher, notifier, settings):
    product = add(db)
    for price in (10000, 9950, 12000):  # -0.5%, then up
        web.set(URL, json_ld_page(price))
        check(db, product, fetcher, notifier, settings)
    assert notifier.sent == []


def test_target_alert_only_when_crossing(db, web, fetcher, notifier, settings):
    product = add(db, target_price=Decimal(8000))
    for price in (9000, 7900, 7800, 9000, 7500):
        web.set(URL, json_ld_page(price))
        check(db, product, fetcher, notifier, settings)
    kinds = [a.kind for a in db.query(Alert).order_by(Alert.id)]
    # 7900 crosses the target; 7800 is a further drop under it; 7500 crosses again after 9000.
    assert kinds == ["target", "drop", "target"]


def test_broken_page_alerts_once_after_three_failures(db, web, fetcher, notifier, settings):
    product = add(db)
    web.set(URL, "<p>redesigned page</p>")
    for _ in range(5):
        check(db, product, fetcher, notifier, settings)
    assert product.failures == 5 and "No price found" in product.last_error
    assert [a.kind for a in db.query(Alert)] == ["broken"]
    web.set(URL, json_ld_page(500))
    check(db, product, fetcher, notifier, settings)
    assert product.failures == 0 and product.last_error == ""


def test_a_failed_check_keeps_the_last_good_price(db, web, fetcher, notifier, settings):
    product = add(db)
    web.set(URL, json_ld_page(700))
    check(db, product, fetcher, notifier, settings)
    web.set(URL, "down", status=500)
    result = check(db, product, fetcher, notifier, settings)
    assert result.price is None and product.last_price == Decimal(700)


def test_due_products(db, web, fetcher, notifier, settings):
    web.set(URL, json_ld_page(100))
    hourly, every_ten, paused = add(db), add(db, check_every_minutes=10), add(db, active=False)
    assert {p.id for p in due_products(db)} == {hourly.id, every_ten.id}
    now = utcnow()
    for product in (hourly, every_ten):
        check_product(db, product, fetcher=fetcher, notifier=notifier, settings=settings, now=now)
    assert due_products(db, now + timedelta(minutes=11)) == [every_ten]
    assert {p.id for p in due_products(db, now + timedelta(minutes=61))} == {hourly.id, every_ten.id}
    assert paused not in due_products(db, now + timedelta(days=1))


def test_money():
    assert money(Decimal("2500"), "PKR") == "PKR 2,500"
    assert money(Decimal("19.9"), "USD") == "USD 19.90"
    assert money(None) == "-"
