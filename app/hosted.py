"""The public demo: the sample-data demo, safe to put on the internet.

Job Finder is written for one person on their own computer. Here it is wrapped so that many people
can try it at once:
  - every browser gets its own copy of the sample database, named by a random id in a cookie;
  - only the requests on the list below get through, so anything added to the app later stays
    private until it is deliberately listed here;
  - copies are small, limited in number, and deleted after an hour without use.

Run with JOBFINDER_DEMO=1 and JOBFINDER_HOSTED=1:  uvicorn --factory app.hosted:create
"""
from __future__ import annotations

import os
import re
import secrets
import tempfile
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from anyio import to_thread
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from . import db, demo, search
from .config import demo_mode, hosted_mode

COOKIE = "jobfinder_demo"
VISITOR_ID = re.compile(r"[0-9a-f]{32}")  # also used as a file name, so nothing else is accepted
MAX_BODY = 64 * 1024
MAX_COPY_BYTES = 2 * 1024 * 1024

# Everything a visitor may do. Not listed, on purpose: shutting the app down, API keys, uploading
# a CV, and AI tailoring. (Pasting a CV goes through PUT /api/profile, which refuses it itself.)
ALLOWED = [(method, re.compile(pattern)) for method, pattern in (
    ("GET", r"/"),
    ("HEAD", r"/"),
    ("GET", r"/static/.+"),
    ("GET", r"/api/(meta|profile|searches|history|jobs|tailored)"),
    ("GET", r"/api/search/\d+"),
    ("GET", r"/api/jobs/\w+"),
    ("GET", r"/api/tailored/\d+(/docx|/view)?"),
    ("PUT", r"/api/profile"),
    ("POST", r"/api/search"),
    ("POST", r"/api/search/\d+/cancel"),
    ("POST", r"/api/jobs/\w+/status"),
    ("POST", r"/api/claude-prompt"),
    ("POST", r"/api/history/clear"),
    ("DELETE", r"/api/tailored/\d+"),
)]


class TooMany(Exception):
    """This address has started too many demos lately."""


@dataclass
class Copy:
    path: Path
    last_used: float


class Copies:
    """The visitors' databases."""

    def __init__(self, folder: Path, limit: int = 100, idle_seconds: int = 3600, per_hour: int = 30,
                 clock: Callable[[], float] = time.monotonic):
        self.folder, self.limit, self.idle_seconds, self.per_hour = folder, limit, idle_seconds, per_hour
        self.clock = clock
        self._copies: OrderedDict[str, Copy] = OrderedDict()  # least recently used first
        self._started: dict[str, deque[float]] = {}  # address -> when it started demos
        self._lock = threading.Lock()

    def open(self, visitor: str, address: str) -> Path:
        """The visitor's database, filled with sample data if this is a new or expired copy."""
        with self._lock:  # a page sends several requests at once; they must end up with one copy
            now = self.clock()
            self._drop_idle(now)
            copy = self._copies.get(visitor)
            if copy and copy.path.stat().st_size > MAX_COPY_BYTES and not search.is_running(copy.path):
                self._drop(visitor)
                copy = None
            if not copy:
                self._check_rate(address, now)
                self._make_room()
                copy = Copy(self.folder / f"{visitor}.db", now)
                with db.using(copy.path):
                    demo.seed()
                self._copies[visitor] = copy
            copy.last_used = now
            self._copies.move_to_end(visitor)
            return copy.path

    def _drop_idle(self, now: float) -> None:
        for visitor, copy in list(self._copies.items()):
            if now - copy.last_used < self.idle_seconds:
                break  # the rest were used more recently
            if not search.is_running(copy.path):  # it's still writing to the database
                self._drop(visitor)

    def _make_room(self) -> None:
        """Before adding a copy: if the demo is full, the least recently used one goes."""
        for visitor, copy in list(self._copies.items()):
            if len(self._copies) < self.limit:
                break
            if not search.is_running(copy.path):
                self._drop(visitor)

    def _drop(self, visitor: str) -> None:
        copy = self._copies.pop(visitor)
        search.forget(copy.path)
        copy.path.unlink(missing_ok=True)

    def _check_rate(self, address: str, now: float) -> None:
        for known, times in list(self._started.items()):
            while times and now - times[0] >= 3600:
                times.popleft()
            if not times:
                del self._started[known]
        times = self._started.setdefault(address, deque())
        if len(times) >= self.per_hour:
            raise TooMany
        times.append(now)


class PublicDemo:
    """ASGI middleware around the normal app."""

    def __init__(self, app, copies: Copies):
        self.app, self.copies = app, copies

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return None  # no WebSockets here

        headers = Headers(scope=scope)
        path = scope["path"]
        visitor = _visitor_id(headers)
        new_cookie = None
        refusal = _refusal(scope["method"], path, headers)
        if not refusal and path == "/" and not visitor:
            new_cookie = secrets.token_hex(16)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["X-Content-Type-Options"] = "nosniff"
                out["X-Frame-Options"] = "DENY"
                out["X-Robots-Tag"] = "noindex"  # made-up jobs don't belong in search engines
                if new_cookie:
                    secure = "; Secure" if headers.get("x-forwarded-proto") == "https" else ""
                    out.append("Set-Cookie", f"{COOKIE}={new_cookie}; Path=/; HttpOnly; SameSite=Lax{secure}")
            await send(message)

        if refusal:
            return await refusal(scope, receive, send_with_headers)
        if not path.startswith("/api/"):
            return await self.app(scope, receive, send_with_headers)
        if not visitor:
            return await _error(403, "This demo keeps your copy separate with a cookie. Allow cookies for this site, "
                                     "then reload the page.")(scope, receive, send_with_headers)
        try:
            copy = await to_thread.run_sync(self.copies.open, visitor, _address(scope, headers))
        except TooMany:
            return await _error(429, "Too many demos were started from your network. Try again in an hour.")(
                scope, receive, send_with_headers)
        with db.using(copy):
            return await self.app(scope, receive, send_with_headers)


def _refusal(method: str, path: str, headers: Headers):
    if not any(method == m and pattern.fullmatch(path) for m, pattern in ALLOWED):
        return _error(404, "That isn't available in the online demo.")
    if "transfer-encoding" in headers:  # the size has to be known up front
        return _error(411, "Send the request with a Content-Length.")
    length = headers.get("content-length", "0")
    if not length.isdecimal() or int(length) > MAX_BODY:
        return _error(413, "That's too much for the online demo.")
    return None


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


def _visitor_id(headers: Headers) -> str | None:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
    except CookieError:
        return None
    return cookie.value if cookie and VISITOR_ID.fullmatch(cookie.value) else None


def _address(scope, headers: Headers) -> str:
    # On Fly.io every request comes from its proxy, which puts the visitor's address in this header
    # (and overwrites one sent by the visitor). Anywhere else the header could be made up.
    if os.environ.get("FLY_APP_NAME") and headers.get("fly-client-ip"):
        return headers["fly-client-ip"]
    return scope["client"][0] if scope.get("client") else "unknown"


def create() -> PublicDemo:
    """The app to serve. Refuses to start with anything but sample data."""
    if not (demo_mode() and hosted_mode()):
        raise RuntimeError("Set JOBFINDER_DEMO=1 and JOBFINDER_HOSTED=1 to run the public demo.")
    from .main import app

    return PublicDemo(app, Copies(Path(tempfile.mkdtemp(prefix="jobfinder-visitors-"))))
