"""The public demo: visitors are kept apart, and only safe requests get through."""
import threading

import pytest
from fastapi.testclient import TestClient

from app import demo, hosted, search
from tests.test_api import wait_until_done


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def site(tmp_path, monkeypatch, clock):
    """Returns a function that opens the demo's page in a new browser."""
    from app import main

    monkeypatch.setenv("JOBFINDER_DEMO", "1")
    monkeypatch.setenv("JOBFINDER_HOSTED", "1")
    monkeypatch.setattr(demo, "DELAY", (0, 0))
    search.PROGRESS.clear()
    search.CANCEL.clear()
    copies = hosted.Copies(tmp_path, limit=5, idle_seconds=3600, per_hour=8, clock=clock)
    app = hosted.PublicDemo(main.app, copies)

    def visit():
        browser = TestClient(app)
        assert browser.get("/").status_code == 200
        return browser

    visit.app, visit.copies, visit.folder = app, copies, tmp_path
    return visit


@pytest.fixture
def finish_searches(monkeypatch):
    """Searches keep running until the test sets this event, however fast or slow the computer is."""
    event = threading.Event()

    def held(fetch):
        def wait_then_fetch(*args):
            event.wait(10)
            return fetch(*args)
        return wait_then_fetch

    for name in ("search_boards", "fetch_company"):
        monkeypatch.setattr(demo, name, held(getattr(demo, name)))
    yield event
    event.set()


def titles(browser):
    return browser.get("/api/profile").json()["titles"]


def job_id(browser):
    return browser.get("/api/jobs").json()["jobs"][0]["id"]


# ---------- visitors are kept apart ----------

def test_visitors_never_see_each_others_changes(site):
    ana, ben = site(), site()
    job = job_id(ana)
    ana.put("/api/profile", json={"titles": ["Pilot"]})
    ana.post(f"/api/jobs/{job}/status", json={"status": "offer"})

    assert titles(ana) == ["Pilot"]
    assert titles(ben) == demo.PROFILE["titles"]
    assert ben.get(f"/api/jobs/{job}").json()["status"] == ""
    assert titles(site()) == demo.PROFILE["titles"]  # nor does anyone who comes later


def test_visitors_can_search_at_the_same_time(site, finish_searches):
    ana, ben = site(), site()
    ben.put("/api/profile", json={"titles": ["Mobile"]})
    ana_search = ana.post("/api/search", json={"period": "week"}).json()["search_id"]
    ben_search = ben.post("/api/search", json={"period": "week"}).json()["search_id"]
    assert ana_search == ben_search  # the same number in two databases: the case to get right
    assert ana.post("/api/search", json={"period": "week"}).status_code == 400  # still one each

    ben.post(f"/api/search/{ben_search}/cancel", json={})
    assert wait_until_done(ben, ben_search)["search"]["status"] == "cancelled"
    finish_searches.set()
    assert wait_until_done(ana, ana_search)["search"]["status"] == "done"
    assert ana.get("/api/jobs").json()["jobs"]


def test_clearing_history_only_clears_your_own(site):
    ana, ben = site(), site()
    ana.post("/api/history/clear", json={"keep_saved": False})
    assert ana.get("/api/history").json() == {"searches": 0, "jobs": 0, "saved": 0}
    assert ben.get("/api/history").json()["saved"] == 5


def test_a_page_load_makes_one_copy_and_bots_make_none(site):
    browser = site()
    assert list(site.folder.iterdir()) == []  # only the page so far, as a bot would fetch it
    for path in ("meta", "profile", "jobs", "history"):
        assert browser.get(f"/api/{path}").status_code == 200
    assert len(list(site.folder.iterdir())) == 1


def test_the_cookie_is_random_and_hidden_from_scripts(site):
    response = TestClient(site.app).get("/", headers={"X-Forwarded-Proto": "https"})
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" in cookie
    assert site().cookies[hosted.COOKIE] != site().cookies[hosted.COOKIE]


@pytest.mark.parametrize("cookie", ["", "../../etc/passwd", "A" * 32, "a" * 31, "a" * 33, "a" * 32 + "%00"])
def test_only_a_proper_id_opens_a_copy(site, cookie):
    response = TestClient(site.app).get("/api/profile", headers={"Cookie": f"{hosted.COOKIE}={cookie}"})
    assert response.status_code == 403
    assert "cookie" in response.json()["detail"]
    assert list(site.folder.iterdir()) == []


# ---------- what is switched off ----------

@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/shutdown"), ("POST", "/api/cv"), ("GET", "/docs"), ("GET", "/openapi.json"),
    ("GET", "/api/something-new"), ("DELETE", "/api/profile"),
])
def test_unlisted_requests_do_not_reach_the_app(site, method, path):
    response = site().request(method, path, json={"confirm": True} if method == "POST" else None)
    assert response.status_code == 404
    assert response.json()["detail"] == "That isn't available in the online demo."


def test_the_sample_cv_cannot_be_replaced(site):
    browser = site()
    assert browser.put("/api/profile", json={"cv_text": "A real person's CV"}).status_code == 400
    assert browser.get("/api/profile").json()["cv_text"] == demo.CV


def test_everything_the_page_needs_works(site):
    browser = site()
    meta = browser.get("/api/meta").json()
    assert meta["demo"] and meta["hosted"]
    assert demo.PROFILE["country"] in [c["value"] for c in meta["countries"]]
    assert browser.get(f"/api/jobs/{job_id(browser)}").json()["description"]
    assert browser.get("/static/app.js").status_code == 200
    assert browser.get("/static/../app/config.py").status_code == 404


def test_it_refuses_to_start_with_real_data(monkeypatch):
    monkeypatch.setenv("JOBFINDER_HOSTED", "1")
    monkeypatch.delenv("JOBFINDER_DEMO", raising=False)
    with pytest.raises(RuntimeError):
        hosted.create()


# ---------- limits ----------

def test_large_requests_are_refused(site):
    browser = site()
    assert browser.put("/api/profile", json={"titles": ["x" * hosted.MAX_BODY]}).status_code == 413
    streamed = browser.put("/api/profile", content=iter([b"{}"]), headers={"Content-Type": "application/json"})
    assert streamed.status_code == 411  # sent without saying how long it is


def test_copies_are_deleted_after_an_hour_without_use(site, clock):
    ana, ben = site(), site()
    ana.put("/api/profile", json={"titles": ["Pilot"]})
    titles(ben)
    clock.now += 3000
    titles(ben)  # still in use
    clock.now += 1000
    titles(ben)
    assert len(list(site.folder.iterdir())) == 1
    assert titles(ana) == demo.PROFILE["titles"]  # a fresh copy, under the same cookie


def test_when_full_the_least_recently_used_copy_goes(site):
    browsers = [site() for _ in range(5)]
    for i, browser in enumerate(browsers):
        browser.put("/api/profile", json={"titles": [f"Title {i}"]})
    for i, browser in enumerate(browsers):  # being full doesn't cost anyone here their copy
        assert titles(browser) == [f"Title {i}"]
    titles(site())  # a sixth visitor
    assert len(list(site.folder.iterdir())) == 5
    assert titles(browsers[1]) == ["Title 1"]
    assert titles(browsers[0]) == demo.PROFILE["titles"]


def test_a_copy_is_not_deleted_while_its_search_runs(site, clock, finish_searches):
    ana, ben = site(), site()
    search_id = ana.post("/api/search", json={"period": "week"}).json()["search_id"]
    clock.now += 4000
    titles(ben)
    assert ana.get(f"/api/search/{search_id}").json()["progress"]["status"] == "running"
    finish_searches.set()
    assert wait_until_done(ana, search_id)["search"]["status"] == "done"


def test_one_address_cannot_keep_starting_demos(site, clock):
    for _ in range(8):
        titles(site())
    response = site().get("/api/profile")
    assert response.status_code == 429
    assert "Try again" in response.json()["detail"]
    clock.now += 3600
    assert site().get("/api/profile").status_code == 200


def test_the_address_header_is_only_trusted_on_fly(site, monkeypatch):
    def start(address):
        return site().get("/api/profile", headers={"Fly-Client-IP": address}).status_code

    assert [start(f"203.0.113.{i}") for i in range(9)][-1] == 429  # made-up addresses don't help
    monkeypatch.setenv("FLY_APP_NAME", "demo")
    assert start("203.0.113.50") == 200  # on Fly.io each visitor counts separately
