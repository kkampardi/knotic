"""Live cards: Rio bridge (meteo.gr off → model estimate) and Araxos METAR.

No network: every source is replaced by a fake.
"""
import json
import threading

import pytest

from test_wsgi import APP, _call
from windsurf import live, sources

STATION_PAGE = """<html><head><title>Latest Conditions in Rio</title>
<script>var x = "<b>Wind</b>";</script></head><body>
<div>Latest Values / &Tau;&epsilon;&lambda;&epsilon;&upsilon;&tau;&alpha;ί&epsilon;&sigmaf; &Tau;&iota;&mu;έ&sigmaf;</div>
<div>02/12/2026 14:00</div>
<table>
<tr><td>Temperature</td><td>Θερμοκρασία</td><td>10.1 &deg;C</td></tr>
<tr><td>Dew Point</td><td>Σημείο Δρόσου</td><td>-0.7 &deg;C</td></tr>
<tr><td>Wind</td><td>Άνεμος</td><td>27.8 Km/h at WNW</td></tr>
<tr><td>High Wind Gust</td><td>46.7 Km/h at 11:40</td></tr>
</table></body></html>"""

METAR = {"icaoId": "LGRX", "obsTime": 1796212200, "reportTime": "2026-12-02T12:00:00.000Z",
         "wdir": 20, "wspd": 4, "wgst": 12, "temp": 12, "dewp": 0,
         "rawOb": "METAR LGRX 021150Z 02004G12KT 9999 FEW025 12/M00 Q1024"}


def model_obs(station):
    from datetime import datetime, timezone
    return {"kind": "model", "observed_at": datetime.now(timezone.utc).isoformat(),
            "wind_kn": 14.2, "gust_kn": 23.9, "direction_deg": 88, "temperature_c": 9.8,
            "dew_point_c": -1.2,
            "source_name": "Open-Meteo", "source_url": "https://open-meteo.com/"}


def must_not_run(station):
    raise AssertionError("meteo.gr must not be fetched")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for var in ("KNOTIC_LIVE_DEMO", "KNOTIC_LIVE_RIO"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(live, "SOURCES", {
        "rio": [("KNOTIC_LIVE_RIO", must_not_run), (None, model_obs)],
        "araxos": [(None, lambda st: live.parse_metar(METAR, "LGRX"))],
    })
    live._cache.clear()


def get(station_id):
    status, _, body = _call(APP, f"/knotic/api/live/{station_id}")
    return status, json.loads(body)


def test_unknown_station_404():
    assert get("atlantis")[0].startswith("404")


def test_rio_is_a_model_estimate_and_meteo_gr_is_not_called():
    status, data = get("rio")
    assert status.startswith("200") and data["available"]
    obs = data["observation"]
    assert obs["kind"] == "model" and obs["source_name"] == "Open-Meteo"
    assert obs["direction"] == "E" and obs["wind_kn"] == 14.2
    assert "meteo_gr_url" not in data["station"]            # nothing about meteo.gr in the API


def test_rio_switches_to_meteo_gr_when_enabled(monkeypatch):
    monkeypatch.setenv("KNOTIC_LIVE_RIO", "1")
    monkeypatch.setitem(live.SOURCES, "rio", [
        ("KNOTIC_LIVE_RIO", lambda st: {**live.parse_meteo_gr_station(STATION_PAGE),
                                        "kind": "measurement", "source_name": "NOA", "source_url": None}),
        (None, model_obs)])
    obs = get("rio")[1]["observation"]
    assert obs["kind"] == "measurement" and obs["direction"] == "WNW"


def test_rio_falls_back_to_model_if_meteo_gr_fails(monkeypatch):
    monkeypatch.setenv("KNOTIC_LIVE_RIO", "1")
    def down(station):
        raise sources.SourceError("blocked")
    monkeypatch.setitem(live.SOURCES, "rio", [("KNOTIC_LIVE_RIO", down), (None, model_obs)])
    assert get("rio")[1]["observation"]["kind"] == "model"


def test_araxos_metar_measurement():
    data = get("araxos")[1]
    obs = data["observation"]
    assert data["station"]["note"].startswith("≈30 km")
    assert obs["kind"] == "measurement" and obs["wind_kn"] == 4 and obs["gust_kn"] == 12
    assert obs["direction"] == "NNE" and obs["raw"].startswith("METAR LGRX")
    assert obs["dew_point_c"] == 0


def test_metar_variable_direction_and_calm():
    obs = live.parse_metar({**METAR, "wdir": "VRB", "wspd": 0, "wgst": None}, "LGRX")
    assert obs["direction_deg"] is None and obs["variable_direction"] and obs["wind_kn"] == 0


def test_no_metar_means_unavailable(monkeypatch):
    def none(station):
        raise sources.SourceError("No recent METAR")
    monkeypatch.setitem(live.SOURCES, "araxos", [(None, none)])
    data = get("araxos")[1]
    assert data["available"] is False and "unavailable" in data["message"]


def test_results_are_cached(monkeypatch):
    calls = []
    def counting(station):
        calls.append(1)
        return model_obs(station)
    monkeypatch.setitem(live.SOURCES, "rio", [(None, counting)])
    assert get("rio")[1] == get("rio")[1] and len(calls) == 1


def test_demo_mode(monkeypatch):
    monkeypatch.setenv("KNOTIC_LIVE_DEMO", "1")
    data = get("araxos")[1]
    assert data["available"] and data["demo"] and data["observation"]["beaufort"] == 5


def test_live_requests_start_no_threads(monkeypatch):
    def forbidden(self, *a, **k):
        raise AssertionError("thread started")
    monkeypatch.setattr(threading.Thread, "start", forbidden)
    assert get("rio")[1]["available"] and get("araxos")[1]["available"]


# --- meteo.gr station page parsing (kept for when it is switched on) -------------

def test_parse_meteo_gr_station():
    obs = live.parse_meteo_gr_station(STATION_PAGE)
    assert obs["observed_at"] == "2026-12-02T12:00:00+00:00"     # 14:00 Athens = 12:00 UTC
    assert obs["wind_kn"] == 15.0 and obs["direction_deg"] == 292.5
    assert obs["temperature_c"] == 10.1 and obs["dew_point_c"] == -0.7
    assert obs["max_gust_today_kn"] == 25.2 and obs["max_gust_today_time"] == "11:40"


def test_parse_meteo_gr_unknown_layout_raises():
    with pytest.raises(sources.SourceError):
        live.parse_meteo_gr_station("<html><body>maintenance</body></html>")


def test_old_reading_is_flagged_stale(monkeypatch):
    old = dict(METAR, obsTime=1577880000)        # 2020
    monkeypatch.setitem(live.SOURCES, "araxos", [(None, lambda st: live.parse_metar(old, "LGRX"))])
    assert get("araxos")[1]["observation"]["stale"] is True
