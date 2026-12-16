"""App settings, read from environment variables and the local .env file."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv, set_key

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
DATA_DIR = Path(os.environ.get("JOBFINDER_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "jobfinder.db"
STATIC_DIR = ROOT / "static"

load_dotenv(ENV_FILE)

DEFAULT_MODEL = "claude-opus-5-5"

# Bump together with APP_VERSION in static/app.js. The page compares the two and asks for a
# restart when the browser has new files but the running program is older.
APP_VERSION = "11"


def hosted_mode() -> bool:
    """Set on the server that runs the public demo (app/hosted.py)."""
    return os.environ.get("JOBFINDER_HOSTED") == "1"


def demo_mode() -> bool:
    """Set by `python -m app --demo`: sample data, no online searches, no AI."""
    return os.environ.get("JOBFINDER_DEMO") == "1"


def claude_model() -> str:
    return os.environ.get("CLAUDE_MODEL") or DEFAULT_MODEL


def claude_effort() -> str:
    return os.environ.get("CLAUDE_EFFORT") or "medium"


def ai_enabled() -> bool:
    if demo_mode():
        return False  # the demo never spends anyone's API credit
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def save_api_key(key: str) -> None:
    """Store the Claude API key in the local .env file and the running process."""
    key = key.strip()
    ENV_FILE.touch(exist_ok=True)
    set_key(str(ENV_FILE), "ANTHROPIC_API_KEY", key)
    os.environ["ANTHROPIC_API_KEY"] = key
