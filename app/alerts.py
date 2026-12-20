"""Sends alerts by Telegram and email. Without either configured, alerts are only logged and
shown in the dashboard."""

import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import Settings

log = logging.getLogger("pricewatch.alerts")


class Notifier:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    def send(self, subject: str, text: str) -> list[str]:
        """Send to every configured channel. Returns the channels that worked; a failing channel
        is logged and never stops the price check."""
        sent = []
        s = self.settings
        if s.telegram_bot_token and s.telegram_chat_id:
            try:
                self._telegram(text)
                sent.append("telegram")
            except Exception:
                log.exception("Telegram alert failed")
        if s.smtp_host and s.alert_email_to:
            try:
                self._email(subject, text)
                sent.append("email")
            except Exception:
                log.exception("Email alert failed")
        log.info("ALERT %s: %s (sent to: %s)", subject, text, ", ".join(sent) or "dashboard only")
        return sent

    def _telegram(self, text: str) -> None:
        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
        with httpx.Client(timeout=15, transport=self.transport) as client:
            response = client.post(url, json={"chat_id": self.settings.telegram_chat_id,
                                              "text": text, "disable_web_page_preview": True})
            response.raise_for_status()

    def _email(self, subject: str, text: str) -> None:
        s = self.settings
        message = EmailMessage()
        message["Subject"] = f"PriceWatch: {subject}"
        message["From"] = s.alert_email_from or s.smtp_user
        message["To"] = s.alert_email_to
        message.set_content(text)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(message)
