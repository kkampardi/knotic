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
    monkeypatch.delenv("KNOTIC_LIVE_RIO", raising=False)
    live._cache.clear()


def test_live_station_without_fetcher(clean_live):
    status, _, body = _call(APP, "/knotic/api/live/rio")
    data = json.loads(body)
    assert status.startswith("200") and data["available"] is False
    assert data["station"]["name"] == "Rio Bridge"


def test_rio_meteo_gr_is_off_by_default(clean_live, monkeypatch):
    """Nothing is fetched from meteo.gr unless KNOTIC_LIVE_RIO=1."""
    monkeypatch.delenv("KNOTIC_LIVE_RIO", raising=False)
    def must_not_run(station):
        raise AssertionError("meteo.gr must not be fetched")
    monkeypatch.setitem(live.OPTIONAL_FETCHERS, "rio", ("KNOTIC_LIVE_RIO", must_not_run))
    data = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    assert data["available"] is False and "coming soon" in data["message"]
    assert "meteo" not in data["message"].lower()


def test_rio_can_be_switched_on(clean_live, monkeypatch):
    monkeypatch.setenv("KNOTIC_LIVE_RIO", "1")
    monkeypatch.setitem(live.OPTIONAL_FETCHERS, "rio",
                        ("KNOTIC_LIVE_RIO", lambda st: live.parse_meteo_gr_station(STATION_PAGE)))
    data = json.loads(_call(APP, "/knotic/api/live/rio")[2])
    assert data["available"] is True and data["observation"]["direction"] == "WNW"
    assert live.OPTIONAL_FETCHERS is not None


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


# --- meteo.gr station page parsing (synthetic page with the same structure) ------

STATION_PAGE = """<html><head><title>Latest Conditions in Rio</title>
<script>var x = "<b>Wind</b>";</script></head><body>
<div>Latest Values / &Tau;&epsilon;&lambda;&epsilon;&upsilon;&tau;&alpha;ί&epsilon;&sigmaf; &Tau;&iota;&mu;έ&sigmaf;</div>
<div>02/12/2026 14:00</div>
<table>
<tr><td>Temperature</td><td>Θερμοκρασία</td><td>10.1 &deg;C</td></tr>
<tr><td>Wind</td><td>Άνεμος</td><td>27.8 Km/h at WNW</td></tr>
<tr><td>High Wind Gust</td><td>46.7 Km/h at 11:40</td></tr>
</table></body></html>"""


def test_parse_meteo_gr_station():
    obs = live.parse_meteo_gr_station(STATION_PAGE)
    assert obs["observed_at"] == "2026-12-02T12:00:00+00:00"     # 14:00 Athens = 12:00 UTC
    assert obs["wind_kn"] == 15.0                                 # 27.8 km/h
    assert obs["direction_deg"] == 292.5                          # WNW
    assert obs["temperature_c"] == 10.1
    assert obs["max_gust_today_kn"] == 25.2 and obs["max_gust_today_time"] == "11:40"
    assert obs["gust_kn"] is None


def test_parse_calm_wind_without_direction():
    page = STATION_PAGE.replace("27.8 Km/h at WNW", "0.0 Km/h")
    obs = live.parse_meteo_gr_station(page)
    assert obs["wind_kn"] == 0 and obs["direction_deg"] is None


def test_parse_unknown_layout_raises():
    with pytest.raises(sources.SourceError):
        live.parse_meteo_gr_station("<html><body>maintenance</body></html>")


def test_old_reading_is_flagged_stale(clean_live, monkeypatch):
    old_page = STATION_PAGE.replace("02/12/2026 14:00", "01/01/2020 14:00")
    monkeypatch.setitem(live.FETCHERS, "rio", lambda st: live.parse_meteo_gr_station(old_page))
    obs = json.loads(_call(APP, "/knotic/api/live/rio")[2])["observation"]
    assert obs["stale"] is True and obs["direction"] == "WNW"
