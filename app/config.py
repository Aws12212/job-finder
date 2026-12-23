"""App settings, read from environment variables."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("JOBFINDER_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "jobfinder.db"
STATIC_DIR = ROOT / "static"

# Bump together with APP_VERSION in static/app.js. The page compares the two and asks for a
# restart when the browser has new files but the running program is older.
APP_VERSION = "12"


def hosted_mode() -> bool:
    """Set on the server that runs the public demo (app/hosted.py)."""
    return os.environ.get("JOBFINDER_HOSTED") == "1"


def demo_mode() -> bool:
    """Set by `python -m app --demo`: sample data, no online searches."""
    return os.environ.get("JOBFINDER_DEMO") == "1"
