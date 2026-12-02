"""The WSGI dispatcher used to run Knotic under /knotic next to another site."""
from wsgiref.util import setup_testing_defaults

from windsurf import wsgi


def _call(app, path, query=""):
    environ = {"PATH_INFO": path, "QUERY_STRING": query, "REQUEST_METHOD": "GET"}
    setup_testing_defaults(environ)
    environ["PATH_INFO"], environ["QUERY_STRING"] = path, query
    result = {}

    def start_response(status, headers, exc_info=None):
        result["status"], result["headers"] = status, dict(headers)

    body = b"".join(app(environ, start_response))
    return result["status"], result["headers"], body


def _other_site(environ, start_response):
    start_response("200 OK", [("Content-Type", "text/plain")])
    return [f"other:{environ['PATH_INFO']}".encode()]


APP = wsgi.mount(_other_site, "/knotic")


def test_other_paths_go_to_the_other_site():
    assert _call(APP, "/")[2] == b"other:/"
    assert _call(APP, "/about/")[2] == b"other:/about/"
    assert _call(APP, "/knotical")[2] == b"other:/knotical"     # only exact prefix


def test_prefix_without_slash_redirects():
    status, headers, _ = _call(APP, "/knotic", "x=1")
    assert status.startswith("301") and headers["Location"] == "/knotic/?x=1"


def test_knotic_page_and_api_under_prefix():
    status, headers, body = _call(APP, "/knotic/")
    assert status.startswith("200") and b"Knotic" in body
    status, _, body = _call(APP, "/knotic/api/styles")
    assert status.startswith("200") and b"freeride" in body
    assert _call(APP, "/knotic/img/icon.svg")[0].startswith("200")


# --- plain-WSGI app: API, validation, static files, and *no threads* ---------

import json
import threading

import pytest

from windsurf import forecast, sources


@pytest.fixture
def fake_sources(monkeypatch):
    """Fake weather sources (no network) and an empty cache."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    keys = [(now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(48)]
    model = {"wind": 18.0, "gust": 22.0, "direction": 0}
    om = {"hours": {k: {"models": {"ECMWF": model}} for k in keys}, "daily": {}}
    met = {"hours": {k: {"models": {"MET Norway": model}} for k in keys}}
    monkeypatch.setattr(forecast, "SOURCES", {
        "Open-Meteo": (lambda *a: om, "a"),
        "Open-Meteo Marine": (lambda *a: {"hours": {}}, "b"),
        "MET Norway": (lambda *a: met, "c"),
    })
    forecast._cache.clear()


@pytest.fixture
def no_threads(monkeypatch):
    """Fail loudly if anything starts a thread (PythonAnywhere would hang)."""
    def forbidden(self, *args, **kwargs):
        raise AssertionError(f"thread started: {self!r}")
    monkeypatch.setattr(threading.Thread, "start", forbidden)


def test_forecast_through_wsgi_starts_no_threads(fake_sources, no_threads):
    status, headers, body = _call(APP, "/knotic/api/forecast/drepano", "days=2&weight=80&style=wave")
    assert status.startswith("200"), body
    data = json.loads(body)
    assert data["style"] == "wave" and data["weight_kg"] == 80
    assert data["hours"][0]["wind_kn"] == 18
    assert headers["Content-Type"].startswith("application/json")


def test_whole_page_load_starts_no_threads(fake_sources, no_threads):
    for path in ("/knotic/", "/knotic/app.js", "/knotic/style.css", "/knotic/img/mascot.svg",
                 "/knotic/fonts/fredoka-latin.woff2", "/knotic/api/spots", "/knotic/api/styles"):
        assert _call(APP, path)[0].startswith("200"), path


@pytest.mark.parametrize("query", ["days=0", "days=9", "days=x", "weight=10", "style=kite"])
def test_bad_parameters_give_422(fake_sources, query):
    status, _, body = _call(APP, "/knotic/api/forecast/drepano", query)
    assert status.startswith("422") and b"detail" in body


def test_unknown_spot_and_api_path_give_404(fake_sources):
    assert _call(APP, "/knotic/api/forecast/nowhere")[0].startswith("404")
    assert _call(APP, "/knotic/api/nothing")[0].startswith("404")
    assert _call(APP, "/knotic/missing.png")[0].startswith("404")


def test_cannot_read_files_outside_static():
    for path in ("/knotic/../windsurf/sources.py", "/knotic/..%2Fspots.json", "/knotic/../../etc/passwd"):
        assert _call(APP, path)[0].startswith("404"), path


def test_content_types():
    assert _call(APP, "/knotic/fonts/fredoka-latin.woff2")[1]["Content-Type"] == "font/woff2"
    assert _call(APP, "/knotic/img/icon.svg")[1]["Content-Type"].startswith("image/svg+xml")
    assert _call(APP, "/knotic/")[1]["Content-Type"].startswith("text/html")


def test_post_is_rejected():
    environ = {"PATH_INFO": "/knotic/api/spots", "REQUEST_METHOD": "POST", "QUERY_STRING": ""}
    setup_testing_defaults(environ)
    environ.update(PATH_INFO="/knotic/api/spots", REQUEST_METHOD="POST")
    got = {}
    APP(environ, lambda s, h, e=None: got.setdefault("s", s))
    assert got["s"].startswith("405")


# --- live station endpoint --------------------------------------------------------

from windsurf import live


@pytest.fixture
def clean_live(monkeypatch):
    monkeypatch.delenv("KNOTIC_LIVE_DEMO", raising=False)
    monkeypatch.setattr(live, "FETCHERS", {})
    live._cache.clear()


def test_live_rio_not_available_yet(clean_live):
    status, _, body = _call(APP, "/knotic/api/live/rio")
    data = json.loads(body)
    assert status.startswith("200") and data["available"] is False
    assert "meteo.gr" in data["message"] and data["station"]["name"] == "Rio Bridge"


def test_live_unknown_station_404(clean_live):
    assert _call(APP, "/knotic/api/live/atlantis")[0].startswith("404")


def test_live_demo_mode(clean_live, monkeypatch, no_threads):
    monkeypatch.setenv("KNOTIC_LIVE_DEMO", "1")
    data = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    assert data["available"] and data["demo"]
    obs = data["observation"]
    assert obs["direction"] == "WNW" and obs["beaufort"] == 5


def test_live_registered_fetcher_and_failure(clean_live, monkeypatch):
    calls = []
    def fake(station):
        calls.append(station["id"])
        return {"observed_at": "2026-12-02T12:00:00+00:00", "wind_kn": 21.0,
                "gust_kn": 27.0, "direction_deg": 270, "temperature_c": 15.0}
    monkeypatch.setitem(live.FETCHERS, "rio", fake)
    first = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    second = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    assert first["available"] and not first["demo"] and first["observation"]["direction"] == "W"
    assert second == first and calls == ["rio"]          # served from the 5-minute cache

    live._cache.clear()
    def broken(station):
        raise sources.SourceError("down")
    monkeypatch.setitem(live.FETCHERS, "rio", broken)
    data = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    assert data["available"] is False and "temporarily" in data["message"]
