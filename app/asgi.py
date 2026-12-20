"""Entry point for the web server: uvicorn app.asgi:app"""

import logging

from app.web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
