"""Background checks with Celery: beat asks every minute which products are due, and workers
check them (at most 30 pages a minute per worker, to stay polite to the shops).

Run:  celery -A app.tasks worker   and   celery -A app.tasks beat
"""

import functools

from celery import Celery
from celery.utils.log import get_task_logger

from app.alerts import Notifier
from app.checker import check_product, due_products, interval
from app.config import Settings
from app.db import Product, make_sessionmaker, utcnow
from app.fetch import Fetcher

log = get_task_logger(__name__)  # shown in the worker log at its --loglevel
settings = Settings()

celery = Celery("pricewatch", broker=settings.redis_url)
celery.conf.update(
    beat_schedule={"enqueue-due-checks": {"task": "app.tasks.enqueue_due", "schedule": 60.0}},
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
)


@functools.cache
def _runtime():
    """Created once per worker process (after the fork, so nothing is shared between processes)."""
    fetcher = Fetcher(user_agent=settings.user_agent, respect_robots=settings.respect_robots,
                      timeout=settings.request_timeout)
    return make_sessionmaker(settings.database_url), fetcher, Notifier(settings)


@celery.task
def enqueue_due() -> int:
    """Queue a check for every product that is due. Each is moved to its next slot first, so a
    slow queue never gets the same product twice."""
    sessions, _, _ = _runtime()
    with sessions() as db:
        now = utcnow()
        products = due_products(db, now)
        for product in products:
            product.next_check_at = now + interval(product, settings)
        db.commit()
        ids = [p.id for p in products]
    for product_id in ids:
        check_product_task.delay(product_id)
    return len(ids)


@celery.task(rate_limit="30/m")
def check_product_task(product_id: int) -> None:
    sessions, fetcher, notifier = _runtime()
    with sessions() as db:
        product = db.get(Product, product_id)
        if product is None or not product.active:
            return
        check = check_product(db, product, fetcher=fetcher, notifier=notifier, settings=settings)
        log.info("%s: %s", product.name, check.price if check.price is not None else check.error)
