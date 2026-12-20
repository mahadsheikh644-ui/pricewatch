"""Database tables: the products being watched, every price check, and the alerts sent."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import ForeignKey, Numeric, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # stored as naive UTC


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2000))
    # Optional CSS selector for pages without standard price markup, e.g. "span.price"
    css_selector: Mapped[str] = mapped_column(String(300), default="")
    target_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    active: Mapped[bool] = mapped_column(default=True)
    # Minutes between checks; empty means the global CHECK_EVERY_MINUTES
    check_every_minutes: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    last_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(8), default="")
    last_checked_at: Mapped[datetime | None]
    next_check_at: Mapped[datetime | None]
    last_error: Mapped[str] = mapped_column(String(500), default="")
    failures: Mapped[int] = mapped_column(default=0)  # failed checks in a row

    checks: Mapped[list["PriceCheck"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="PriceCheck.checked_at")
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="Alert.created_at.desc()")


class PriceCheck(Base):
    __tablename__ = "price_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    checked_at: Mapped[datetime] = mapped_column(default=utcnow)
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # None when the check failed
    error: Mapped[str] = mapped_column(String(500), default="")

    product: Mapped[Product] = relationship(back_populates="checks")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # drop, target, broken
    message: Mapped[str] = mapped_column(String(1000))
    sent_to: Mapped[str] = mapped_column(String(100), default="")  # e.g. "telegram, email"
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    product: Mapped[Product] = relationship(back_populates="alerts")


def make_sessionmaker(database_url: str) -> sessionmaker:
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        Path(database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    is_sqlite = database_url.startswith("sqlite")
    engine = create_engine(database_url, connect_args={"timeout": 30} if is_sqlite else {})
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _sqlite_setup(conn, _):
            # The web app and the worker write at the same time: WAL lets readers and a writer
            # work together, and foreign keys make deletes cascade.
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
