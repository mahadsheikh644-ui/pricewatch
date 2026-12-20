"""The dashboard: products, price history, alerts, and adding a product with a live test."""

import secrets
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app import demo_shop
from app.alerts import Notifier
from app.checker import check_product, money
from app.config import Settings
from app.db import Alert, Product, make_sessionmaker
from app.extract import ExtractError, extract_price
from app.fetch import FetchError, Fetcher
from app.seed import seed_demo

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["money"] = lambda amount, currency="": money(amount, currency)


def sparkline(prices: list[Decimal], width: int = 120, height: int = 28) -> str:
    """SVG polyline points for a small price chart."""
    if len(prices) < 2:
        return ""
    low, high = min(prices), max(prices)
    spread = (high - low) or 1
    step = width / (len(prices) - 1)
    return " ".join(f"{i * step:.1f},{height - 2 - float((p - low) / spread) * (height - 4):.1f}"
                    for i, p in enumerate(prices))


def last_change(prices: list[Decimal]) -> float | None:
    """Percent change at the most recent price change (not just since the last check)."""
    if not prices:
        return None
    current = prices[-1]
    before = next((p for p in reversed(prices) if p != current), None)
    return None if before is None else float((current - before) / before * 100)


templates.env.globals["sparkline"] = sparkline
templates.env.globals["last_change"] = last_change


def create_app(settings: Settings | None = None, *, fetcher: Fetcher | None = None,
               notifier: Notifier | None = None) -> FastAPI:
    settings = settings or Settings()
    sessions = make_sessionmaker(settings.database_url)
    fetcher = fetcher or Fetcher(user_agent=settings.user_agent,
                                 respect_robots=settings.respect_robots, timeout=settings.request_timeout)
    notifier = notifier or Notifier(settings)
    if settings.seed_demo:
        with sessions() as db:
            seed_demo(db, settings.demo_shop_url)

    app = FastAPI(title="PriceWatch", docs_url=None, redoc_url=None)
    basic = HTTPBasic(auto_error=False)

    def owner(request: Request, credentials: HTTPBasicCredentials | None = Depends(basic)):
        if not settings.dashboard_password:
            raise HTTPException(503, "Set DASHBOARD_PASSWORD in .env to use the dashboard")
        ok = credentials is not None and secrets.compare_digest(
            credentials.username.encode(), settings.dashboard_user.encode()) & secrets.compare_digest(
            credentials.password.encode(), settings.dashboard_password.encode())
        if not ok:
            raise HTTPException(401, "Log in to PriceWatch", headers={"WWW-Authenticate": "Basic"})
        # The browser resends the login on every request, so a form on another site could post
        # here in our name. Refuse changes that come from another site.
        if request.method == "POST":
            origin = request.headers.get("origin") or request.headers.get("referer") or ""
            if origin and urlsplit(origin).netloc != request.url.netloc:
                raise HTTPException(403, "Request from another site refused")

    def db_session():
        with sessions() as db:
            yield db

    def page(request, name, status_code=200, **context):
        return templates.TemplateResponse(request, name, context, status_code=status_code)

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def index(request: Request, db=Depends(db_session)):
        products = list(db.scalars(select(Product).order_by(Product.name)))
        alerts = list(db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(8)))
        return page(request, "index.html", products=products, alerts=alerts)

    @app.get("/products/new", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def new_product(request: Request):
        return page(request, "new.html", form={}, test=None)

    @app.post("/products", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def add_product(request: Request, name: str = Form(""), url: str = Form(""),
                    css_selector: str = Form(""), target_price: str = Form(""),
                    action: str = Form("save"), db=Depends(db_session)):
        form = {"name": name.strip(), "url": url.strip(), "css_selector": css_selector.strip(),
                "target_price": target_price.strip()}
        error, target = _validate(form)
        if error or action == "test":
            test = None if error else _try(fetcher, form["url"], form["css_selector"])
            return page(request, "new.html", form=form, error=error, test=test,
                        status_code=400 if error else 200)
        product = Product(name=form["name"], url=form["url"], css_selector=form["css_selector"],
                          target_price=target)
        db.add(product)
        db.commit()
        check_product(db, product, fetcher=fetcher, notifier=notifier, settings=settings)
        return RedirectResponse(f"/products/{product.id}", status_code=303)

    @app.get("/products/{product_id}", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def product_page(request: Request, product_id: int, db=Depends(db_session)):
        product = _get(db, product_id)
        return page(request, "product.html", p=product, checks=product.checks[-50:][::-1],
                    prices=[c.price for c in product.checks[-60:] if c.price is not None])

    @app.post("/products/{product_id}/check", dependencies=[Depends(owner)])
    def check_now(product_id: int, db=Depends(db_session)):
        check_product(db, _get(db, product_id), fetcher=fetcher, notifier=notifier, settings=settings)
        return RedirectResponse(f"/products/{product_id}", status_code=303)

    @app.post("/products/{product_id}", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def update_product(request: Request, product_id: int, target_price: str = Form(""),
                       css_selector: str = Form(""), active: str = Form(""), db=Depends(db_session)):
        product = _get(db, product_id)
        target = _price_or_none(target_price)
        if target is False:
            return PlainTextResponse("Target price must be a number", status_code=400)
        product.target_price, product.css_selector = target, css_selector.strip()
        product.active = active == "on"
        db.commit()
        return RedirectResponse(f"/products/{product_id}", status_code=303)

    @app.post("/products/{product_id}/delete", dependencies=[Depends(owner)])
    def delete_product(product_id: int, db=Depends(db_session)):
        db.delete(_get(db, product_id))
        db.commit()
        return RedirectResponse("/", status_code=303)

    # ---------- public: health check and the demo shop ----------

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots():
        return "User-agent: *\nDisallow: /products\nAllow: /demo-shop/\n"

    @app.get("/demo-shop/", response_class=HTMLResponse)
    def shop_index():
        return demo_shop.index()

    @app.get("/demo-shop/{slug}", response_class=HTMLResponse)
    def shop_page(slug: str):
        if slug not in demo_shop.PRODUCTS:
            raise HTTPException(404)
        return demo_shop.page(slug)

    return app


def _get(db, product_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, "No such product")
    return product


def _price_or_none(text: str):
    """Decimal, None for an empty field, or False if it isn't a number."""
    if not text.strip():
        return None
    try:
        value = Decimal(text.replace(",", "").strip())
    except InvalidOperation:
        return False
    return value if value >= 0 else False


def _validate(form: dict) -> tuple[str, Decimal | None]:
    if not form["name"]:
        return "Give the product a name.", None
    parts = urlsplit(form["url"])
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "Enter the full address of the product page, starting with https://", None
    target = _price_or_none(form["target_price"])
    if target is False:
        return "The target price must be a number, e.g. 7500.", None
    return "", target


def _try(fetcher: Fetcher, url: str, css_selector: str) -> dict:
    """Fetch the page now and show what PriceWatch would read, before saving."""
    try:
        found = extract_price(fetcher.get(url), css_selector)
    except (FetchError, ExtractError) as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"Found {money(found.price, found.currency)} (from {found.source})"}
