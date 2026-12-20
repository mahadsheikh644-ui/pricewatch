from datetime import timedelta

from app import tasks
from app.db import Product, make_sessionmaker, utcnow


def test_enqueue_due_queues_each_product_once(settings, monkeypatch):
    sessions = make_sessionmaker(settings.database_url)
    with sessions() as db:
        db.add_all([Product(name="A", url="https://a.example"), Product(name="B", url="https://b.example",
                    next_check_at=utcnow() + timedelta(hours=1))])
        db.commit()
    queued = []
    monkeypatch.setattr(tasks, "_runtime", lambda: (sessions, None, None))
    monkeypatch.setattr(tasks.check_product_task, "delay", queued.append)
    assert tasks.enqueue_due() == 1
    assert tasks.enqueue_due() == 0  # already moved to its next slot
    assert len(queued) == 1


def test_beat_runs_every_minute():
    assert tasks.celery.conf.beat_schedule["enqueue-due-checks"]["schedule"] == 60.0
