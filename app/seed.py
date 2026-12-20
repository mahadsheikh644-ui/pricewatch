"""Demo data: three products from the built-in demo shop, with two hours of history."""

from datetime import UTC, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import demo_shop
from app.db import PriceCheck, Product, utcnow


def seed_demo(db: Session, shop_url: str) -> bool:
    """Add the demo products to an empty database. Returns False if there were products already."""
    if db.scalar(select(func.count()).select_from(Product)):
        return False
    now = utcnow()
    for slug, item in demo_shop.PRODUCTS.items():
        product = Product(name=item["name"], url=f"{shop_url.rstrip('/')}/{slug}",
                          css_selector=demo_shop.SELECTORS[slug], target_price=demo_shop.TARGETS[slug],
                          currency="PKR", check_every_minutes=demo_shop.DEMO_PERIOD // 60,
                          next_check_at=now)
        # The prices the demo shop showed over the last two hours.
        for steps_back in range(12, 0, -1):
            when = now - timedelta(seconds=steps_back * demo_shop.DEMO_PERIOD)
            price = demo_shop.price_at(slug, when.replace(tzinfo=UTC).timestamp())
            product.checks.append(PriceCheck(checked_at=when, price=price))
        product.last_price = product.checks[-1].price
        product.last_checked_at = product.checks[-1].checked_at
        db.add(product)
    db.commit()
    return True
