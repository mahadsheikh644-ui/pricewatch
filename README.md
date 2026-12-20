# PriceWatch

**Track competitors' prices and get a Telegram or email alert when a price drops.**
Add a product page from any online shop, set a target price if you like, and PriceWatch checks it
on a schedule, keeps the history, and tells you when it matters: a drop, your target reached, or a
page it can no longer read.

![Dashboard](docs/dashboard.jpg)

## What it does

- **Finds the price on its own** on most shops, from the data shops publish for Google (JSON-LD),
  social media (meta tags) or microdata. For any other page, give a CSS selector.
- **"Test it" before saving**: paste a product address and see the price PriceWatch reads.
- **Alerts** by Telegram and email:
  - the price dropped by at least `DROP_ALERT_PERCENT` (1% by default)
  - the price reached your target (once, when it crosses, not on every check after)
  - a page failed `FAIL_ALERT_AFTER` checks in a row (the shop changed its layout or blocks bots),
    so a silent failure never looks like "no change"
- **Price history** per product with a chart, the lowest and highest price, and every check.
- **Polite scraping**: an honest user agent, `robots.txt` respected, at most 30 pages a minute per
  worker, pages over 5 MB refused.

![Product history](docs/product.jpg)

## How it works

| Part | Where |
|---|---|
| Reading the price from a page | `app/extract.py` |
| Downloading pages, robots.txt | `app/fetch.py` |
| One check: record, compare, decide on alerts | `app/checker.py` |
| Telegram and email | `app/alerts.py` |
| Scheduling with Celery and Redis | `app/tasks.py` |
| Dashboard (FastAPI + Jinja) | `app/web.py`, `app/templates/` |
| Built-in demo shop | `app/demo_shop.py` |

```
celery beat ──every minute──▶ enqueue_due ──▶ Redis queue ──▶ celery worker ──▶ product page
                                                                   │
                                     SQLite ◀── price, alerts ─────┘──▶ Telegram / email
```

**Design choices**

- **Machine-readable prices first.** Shops redesign their pages often, but rarely the data they
  give Google, so JSON-LD and meta tags survive redesigns that break CSS selectors.
- **No double checks.** Beat moves each due product to its next time slot *before* queueing it,
  so a slow queue never checks the same product twice.
- **Alerts on changes, not states.** "At target" alerts once when the price crosses the target;
  "can't read the page" alerts once on the third failure in a row.
- **The demo needs no internet.** A small fake shop inside the app publishes prices three different
  ways and changes them every 10 minutes, so you can watch drops and alerts happen.

## Run it

```bash
python3 scripts/init_env.py        # creates .env with a random dashboard password and prints it
docker compose up -d --build --wait
```

Open http://localhost:8002 and log in as `admin` with the password from `.env`. Three demo
products are already there, checked every 10 minutes.

**Alerts.** Without settings, alerts show in the dashboard and the log. For Telegram, create a bot
with [@BotFather](https://t.me/BotFather), send it a message, and put the bot token and your chat id
in `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`. For email, fill in the `SMTP_*` and `ALERT_EMAIL_*`
settings (e.g. Gmail with an app password). Then `docker compose up -d`.

**Without Docker** (needs Redis running locally):

```bash
pip install -r requirements-dev.txt
uvicorn app.asgi:app --port 8000           # dashboard and demo shop
celery -A app.tasks worker --loglevel INFO  # in a second terminal
celery -A app.tasks beat --loglevel INFO    # in a third terminal
```

## Test it

```bash
pytest
```

53 tests cover reading prices (JSON-LD, meta tags, microdata, selectors, and number formats like
`Rs 1,00,000` and `1.299,00 €`), robots.txt, bad pages, every alert rule, scheduling, the
dashboard (login, adding with a live test, editing, cross-site form protection) and Telegram/email
sending. The tests never touch the internet: a fake web serves the pages.

GitHub Actions runs them, then starts the whole stack and waits for the worker to check the demo
products by itself.

## Limits and next steps

- Pages that only show the price after running JavaScript need a headless browser (Playwright);
  that would be a second fetcher for the products that need it.
- Some big shops block bots. Respecting that is deliberate; an official API or feed is the way in.
- One user. SQLite is fine for thousands of products; set `DATABASE_URL` to PostgreSQL for more.

## What I can build for you

**Price monitoring for your shop or your buying.** Know within the hour when a competitor changes a
price, when a supplier's price drops, or when a product you resell gets cheaper, with alerts on
Telegram, email or WhatsApp and a weekly price report. I can also build scrapers that collect
listings, stock levels or reviews into a spreadsheet or database on a schedule.
