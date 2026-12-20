from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///data/pricewatch.db"
    redis_url: str = "redis://localhost:6379/0"

    dashboard_user: str = "admin"
    dashboard_password: str = ""

    check_every_minutes: int = 60
    drop_alert_percent: float = 1.0
    fail_alert_after: int = 3
    respect_robots: bool = True
    user_agent: str = "PriceWatch/1.0 (price monitoring bot)"
    request_timeout: float = 20.0

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    alert_email_from: str = ""
    alert_email_to: str = ""

    seed_demo: bool = True
    # Where the worker reaches the built-in demo shop (in Docker: the web container)
    demo_shop_url: str = "http://localhost:8000/demo-shop"
