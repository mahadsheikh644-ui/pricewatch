"""Create .env from .env.example with a random dashboard password. Never overwrites .env."""

import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
env = root / ".env"
if env.exists():
    sys.exit(".env already exists; edit it instead.")
password = secrets.token_urlsafe(12)
text = (root / ".env.example").read_text(encoding="utf-8")
env.write_text(text.replace("DASHBOARD_PASSWORD=change-me", f"DASHBOARD_PASSWORD={password}"),
               encoding="utf-8", newline="\n")  # LF, so shells can source it too
print("Created .env")
print(f"Dashboard login: admin / {password}   (also saved in .env)")
