import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import make_sessionmaker
from app.fetch import Fetcher
from app.web import create_app


class FakeWeb:
    """Stands in for the internet: url -> (status, body, content type)."""

    def __init__(self):
        self.pages = {"https://shop.example/robots.txt": (404, "", "text/plain")}
        self.requests = []

    def set(self, url, body, status=200, kind="text/html; charset=utf-8"):
        self.pages[url] = (status, body, kind)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        status, body, kind = self.pages.get(str(request.url), (404, "not found", "text/html"))
        return httpx.Response(status, text=body, headers={"content-type": kind})


class RecordingNotifier:
    def __init__(self):
        self.sent = []

    def send(self, subject, text):
        self.sent.append((subject, text))
        return ["test"]


def json_ld_page(price, currency="PKR"):
    return ('<html><head><script type="application/ld+json">{"@type": "Product", "offers": '
            f'{{"price": "{price}", "priceCurrency": "{currency}"}}}}</script></head><body></body></html>')


@pytest.fixture
def web():
    return FakeWeb()


@pytest.fixture
def fetcher(web):
    return Fetcher(user_agent="PriceWatchTest", transport=httpx.MockTransport(web.handler))


@pytest.fixture
def notifier():
    return RecordingNotifier()


def make_settings(tmp_path, **overrides):
    values = dict(database_url=f"sqlite:///{tmp_path / 'test.db'}", dashboard_password="secret",
                  seed_demo=False, check_every_minutes=60, drop_alert_percent=1, fail_alert_after=3)
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def db(settings):
    with make_sessionmaker(settings.database_url)() as session:
        yield session


def login(app, user="admin", password="secret") -> TestClient:
    client = TestClient(app)
    if user is not None:
        client.auth = (user, password)
    return client


@pytest.fixture
def client(settings, fetcher, notifier):
    return login(create_app(settings, fetcher=fetcher, notifier=notifier))
