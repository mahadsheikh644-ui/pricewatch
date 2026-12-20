import json

import httpx

from app.alerts import Notifier
from tests.conftest import make_settings


def test_nothing_configured_means_dashboard_only(tmp_path):
    assert Notifier(make_settings(tmp_path)).send("Drop", "text") == []


def test_telegram(tmp_path):
    seen = []

    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"ok": True})

    settings = make_settings(tmp_path, telegram_bot_token="123:abc", telegram_chat_id="42")
    sent = Notifier(settings, transport=httpx.MockTransport(handler)).send("Drop", "Earbuds dropped")
    assert sent == ["telegram"]
    url, body = seen[0]
    assert url == "https://api.telegram.org/bot123:abc/sendMessage"
    assert body["chat_id"] == "42" and body["text"] == "Earbuds dropped"


def test_a_failing_channel_does_not_stop_the_others(tmp_path, monkeypatch):
    messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            self.host = host
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def starttls(self):
            pass
        def login(self, user, password):
            pass
        def send_message(self, message):
            messages.append(message)

    monkeypatch.setattr("app.alerts.smtplib.SMTP", FakeSMTP)
    settings = make_settings(tmp_path, telegram_bot_token="t", telegram_chat_id="1",
                             smtp_host="smtp.example", smtp_user="me@example.com", alert_email_to="you@example.com")
    broken_telegram = httpx.MockTransport(lambda request: httpx.Response(500))
    sent = Notifier(settings, transport=broken_telegram).send("Drop", "Earbuds dropped")
    assert sent == ["email"]
    assert messages[0]["Subject"] == "PriceWatch: Drop" and messages[0]["To"] == "you@example.com"
