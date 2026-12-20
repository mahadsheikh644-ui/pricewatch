"""One price check: fetch the page, find the price, record it, and decide whether to alert."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.alerts import Notifier
from app.config import Settings
from app.db import Alert, PriceCheck, Product, utcnow
from app.extract import ExtractError, extract_price
from app.fetch import FetchError, Fetcher


def interval(product: Product, settings: Settings) -> timedelta:
    return timedelta(minutes=product.check_every_minutes or settings.check_every_minutes)


def money(amount: Decimal | None, currency: str = "") -> str:
    if amount is None:
        return "-"
    text = f"{amount:,.0f}" if amount == amount.to_integral() else f"{amount:,.2f}"
    return f"{currency} {text}".strip()


def check_product(db: Session, product: Product, *, fetcher: Fetcher, notifier: Notifier,
                  settings: Settings, now: datetime | None = None) -> PriceCheck:
    now = now or utcnow()
    product.last_checked_at = now
    product.next_check_at = now + interval(product, settings)
    try:
        found = extract_price(fetcher.get(product.url), product.css_selector)
    except (FetchError, ExtractError) as exc:
        check = PriceCheck(product=product, checked_at=now, error=str(exc))
        db.add(check)
        product.failures += 1
        product.last_error = str(exc)
        # Alert once, when the failures reach the limit, not on every check after that.
        if product.failures == settings.fail_alert_after:
            _alert(db, notifier, product, "broken", f"Can't read the price of {product.name}",
                   f"PriceWatch couldn't read the price of {product.name} {product.failures} times "
                   f"in a row: {exc}\n{product.url}")
        db.commit()
        return check

    previous = product.last_price
    price = found.price
    check = PriceCheck(product=product, checked_at=now, price=price)
    db.add(check)
    product.last_price = price
    product.currency = found.currency or product.currency
    product.failures = 0
    product.last_error = ""

    target = product.target_price
    cur = product.currency
    if target is not None and price <= target and (previous is None or previous > target):
        _alert(db, notifier, product, "target", f"{product.name} is at your target price",
               f"{product.name} is now {money(price, cur)} (your target: {money(target, cur)})."
               f"{_was(previous, cur)}\n{product.url}")
    elif previous is not None and price < previous:
        percent = (previous - price) / previous * 100
        if percent >= Decimal(str(settings.drop_alert_percent)):
            _alert(db, notifier, product, "drop", f"{product.name} dropped {percent:.0f}%",
                   f"{product.name} dropped from {money(previous, cur)} to {money(price, cur)} "
                   f"(-{percent:.1f}%).\n{product.url}")
    db.commit()
    return check


def _was(previous: Decimal | None, currency: str) -> str:
    return f" It was {money(previous, currency)}." if previous is not None else ""


def _alert(db: Session, notifier: Notifier, product: Product, kind: str, subject: str, text: str):
    sent = notifier.send(subject, text)
    db.add(Alert(product=product, kind=kind, message=text, sent_to=", ".join(sent)))


def due_products(db: Session, now: datetime | None = None) -> list[Product]:
    now = now or utcnow()
    return list(db.scalars(select(Product).where(
        Product.active, or_(Product.next_check_at.is_(None), Product.next_check_at <= now))))
