"""Tests the merging logic with fake sources (no internet needed)."""
from datetime import datetime, timedelta, timezone

import pytest

from windsurf import analysis, forecast, sources

SPOT = {"id": "t", "name": "Test", "lat": 38.0, "lon": 21.0,
        "timezone": "Europe/Athens", "sea_bearing": 0}


def _hours(n=48):
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    return [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(n)]


@pytest.fixture(autouse=True)
def clear_cache():
    forecast._cache.clear()


def _install(monkeypatch, om=None, marine=None, met=None):
    def make(result):
        def fetch(lat, lon, days):
            if isinstance(result, Exception):
                raise result
            return result
        return fetch
    monkeypatch.setattr(forecast, "SOURCES", {
        "Open-Meteo": (make(om), "a"),
        "Open-Meteo Marine": (make(marine), "b"),
        "MET Norway": (make(met), "c"),
    })


def _model(wind, direction, gust=None):
    return {"wind": wind, "gust": gust, "direction": direction}


def test_merges_models_from_all_sources(monkeypatch):
    keys = _hours()
    om = {"hours": {k: {"models": {"ECMWF": _model(16, 350, 20), "GFS": _model(18, 0, 24)},
                        "temperature_2m": 12} for k in keys},
          "daily": {}}
    met = {"hours": {k: {"models": {"MET Norway": _model(20, 10)}} for k in keys}}
    marine = {"hours": {k: {"wave_height": 0.5} for k in keys}}
    _install(monkeypatch, om, marine, met)

    result = forecast.build_forecast(SPOT, days=1, weight_kg=75)
    h = result["hours"][0]
    assert h["wind_kn"] == 18                      # average of 16, 18, 20
    assert h["wind_by_model"] == {"ECMWF": 16, "GFS": 18, "MET Norway": 20}
    assert h["model_count"] == 3
    assert h["gust_kn"] == 22                      # average of the gusts that exist
    assert h["direction"] == "N"                   # 350°, 0°, 10° → north
    assert h["shore"] == "onshore"
    assert h["agreement"] == "high"
    assert h["temperature_c"] == 12
    assert h["wave_height_m"] == 0.5
    assert all(s["ok"] for s in result["sources"])
    assert result["days"]


def test_each_model_has_its_own_view(monkeypatch):
    keys = _hours()
    om = {"hours": {k: {"models": {"ECMWF": _model(16, 350, 20), "GFS": _model(18, 180)}} for k in keys},
          "daily": {}}
    _install(monkeypatch, om, {"hours": {}}, {"hours": {}})

    h = forecast.build_forecast(SPOT, days=1, weight_kg=75)["hours"][0]
    ecmwf, gfs = h["by_model"]["ECMWF"], h["by_model"]["GFS"]
    assert (ecmwf["wind_kn"], ecmwf["gust_kn"], ecmwf["direction"]) == (16, 20, "N")
    assert ecmwf["shore"] == "onshore" and ecmwf["stars"] > 0 and ecmwf["sail_m2"]
    assert gfs["gust_kn"] is None and gfs["direction"] == "S" and gfs["shore"] == "offshore"


def test_disagreeing_models_warn(monkeypatch):
    keys = _hours()
    om = {"hours": {k: {"models": {"A": _model(5, 0), "B": _model(20, 0)}} for k in keys}, "daily": {}}
    _install(monkeypatch, om, {"hours": {}}, {"hours": {}})

    h = forecast.build_forecast(SPOT, days=1)["hours"][0]
    assert h["agreement"] == "low"
    assert "uncertain" in [w["code"] for w in h["warnings"]]


def test_models_missing_later_hours_are_skipped(monkeypatch):
    keys = _hours()
    om = {"hours": {k: {"models": {"ECMWF": _model(15, 0),
                                   **({"ICON-2I": _model(25, 0)} if i < 3 else {})}}
                    for i, k in enumerate(keys)}, "daily": {}}
    _install(monkeypatch, om, {"hours": {}}, {"hours": {}})

    hours = forecast.build_forecast(SPOT, days=1)["hours"]
    assert hours[0]["model_count"] == 2 and hours[0]["wind_kn"] == 20
    assert hours[5]["model_count"] == 1 and hours[5]["wind_kn"] == 15
    assert hours[5]["agreement"] is None           # one model: nothing to compare


def test_works_when_one_source_is_down(monkeypatch):
    keys = _hours()
    met = {"hours": {k: {"models": {"MET Norway": _model(15, 0)}} for k in keys}}
    _install(monkeypatch, sources.SourceError("down"), sources.SourceError("down"), met)

    result = forecast.build_forecast(SPOT, days=1)
    assert result["hours"][0]["wind_kn"] == 15
    assert result["hours"][0]["wave_height_m"] is None
    assert [s["ok"] for s in result["sources"]] == [False, False, True]


def test_fails_when_no_wind_source(monkeypatch):
    err = sources.SourceError("down")
    _install(monkeypatch, err, {"hours": {}}, err)
    with pytest.raises(sources.SourceError):
        forecast.build_forecast(SPOT, days=1)


def test_open_meteo_parses_multi_model_response(monkeypatch):
    """Open-Meteo suffixes each field with the model name when several are requested."""
    fake = {
        "hourly": {
            "time": ["2026-12-02T10:00", "2026-12-02T11:00"],
            "wind_speed_10m_ecmwf_ifs025": [12.0, 13.0],
            "wind_gusts_10m_ecmwf_ifs025": [18.0, 19.0],
            "wind_direction_10m_ecmwf_ifs025": [90, 95],
            "temperature_2m_ecmwf_ifs025": [None, 9.0],
            "wind_speed_10m_icon_eu": [14.0, None],     # ICON-EU stops early
            "wind_gusts_10m_icon_eu": [20.0, None],
            "wind_direction_10m_icon_eu": [100, None],
            "temperature_2m_icon_eu": [8.0, None],
        },
        "daily": {"sunrise_ecmwf_ifs025": ["2026-12-02T05:30"], "sunset_ecmwf_ifs025": ["2026-12-02T15:10"]},
    }
    monkeypatch.setattr(sources, "_get_json", lambda url, params: fake)
    out = sources.open_meteo_weather(38, 21, 1)
    first, second = out["hours"]["2026-12-02T10:00"], out["hours"]["2026-12-02T11:00"]
    assert set(first["models"]) == {"ECMWF", "ICON-EU"}
    assert first["models"]["ICON-EU"] == {"wind": 14.0, "gust": 20.0, "direction": 100}
    assert set(second["models"]) == {"ECMWF"}
    assert first["temperature_2m"] == 8.0          # ECMWF missing → next model
    assert second["temperature_2m"] == 9.0
    assert out["daily"][0] == {"sunrise": "2026-12-02T05:30", "sunset": "2026-12-02T15:10"}


def test_today_starts_in_the_morning_and_marks_past_hours(monkeypatch):
    """Hours earlier today are included (flagged past) and don't count for the best window."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    keys = [(now + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(-6, 24)]
    # Great wind in the past, light wind from now on.
    om = {"hours": {k: {"models": {"ECMWF": _model(20 if i < 6 else 13, 0)}}
                    for i, k in enumerate(keys)}, "daily": {}}
    _install(monkeypatch, om, {"hours": {}}, {"hours": {}})
    spot = {**SPOT, "timezone": "UTC"}

    result = forecast.build_forecast(spot, days=1)
    past = [h for h in result["hours"] if h["past"]]
    ahead = [h for h in result["hours"] if not h["past"]]
    assert ahead and ahead[0]["time"].startswith(now.strftime("%Y-%m-%dT%H"))
    assert len(past) == min(6, now.hour)          # only today's earlier hours
    today = result["days"][0]
    if any(h["daylight"] for h in ahead if h["time"][:10] == today["date"]):
        assert today["best_stars"] == analysis.rate(13, None, "onshore", None)[0]
