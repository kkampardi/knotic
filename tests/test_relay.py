"""Open-Meteo relay: fallback when Open-Meteo refuses us, and the relay script."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from windsurf import relay, sources

ANSWER = {
    "hourly": {"time": ["2026-12-06T10:00"],
               "wind_speed_10m_ecmwf_ifs025": [15.0], "wind_gusts_10m_ecmwf_ifs025": [20.0],
               "wind_direction_10m_ecmwf_ifs025": [300]},
    "daily": {},
}


def _relay_copy(hours_old=1):
    fetched = datetime.now(timezone.utc) - timedelta(hours=hours_old)
    return {"fetched_at": fetched.isoformat(), "data": ANSWER}


def _fake_get(live_ok, relay_copy):
    calls = []

    def get(url, params):
        calls.append(url)
        if "open-meteo.com" in url:
            if live_ok:
                return ANSWER
            raise sources.SourceError("429 Client Error: Too Many Requests")
        if relay_copy is None:
            raise sources.SourceError("404 Not Found")
        return relay_copy
    return get, calls


def test_live_open_meteo_does_not_touch_the_relay(monkeypatch):
    get, calls = _fake_get(live_ok=True, relay_copy=_relay_copy())
    monkeypatch.setattr(sources, "_get_json", get)
    result = sources.open_meteo_weather(38.33, 21.85, 3)
    assert "relay_fetched_at" not in result
    assert len(calls) == 1


def test_429_falls_back_to_the_relay(monkeypatch):
    get, calls = _fake_get(live_ok=False, relay_copy=_relay_copy())
    monkeypatch.setattr(sources, "_get_json", get)
    result = sources.open_meteo_weather(38.33, 21.85, 3)
    assert result["hours"]["2026-12-06T10:00"]["models"]["ECMWF"]["wind"] == 15.0
    assert result["relay_fetched_at"]
    assert calls[1].endswith("/38.3300_21.8500.json")


def test_old_relay_copy_is_not_used(monkeypatch):
    get, _ = _fake_get(live_ok=False, relay_copy=_relay_copy(hours_old=10))
    monkeypatch.setattr(sources, "_get_json", get)
    with pytest.raises(sources.SourceError, match="429.*relay copy is 10 h old"):
        sources.open_meteo_weather(38.33, 21.85, 3)


def test_relay_can_be_switched_off(monkeypatch):
    get, calls = _fake_get(live_ok=False, relay_copy=_relay_copy())
    monkeypatch.setattr(sources, "_get_json", get)
    monkeypatch.setattr(sources, "RELAY_URL", "")
    with pytest.raises(sources.SourceError, match="relay switched off"):
        sources.open_meteo_weather(38.33, 21.85, 3)
    assert len(calls) == 1


def test_relay_script_saves_every_spot_and_keeps_old_files_on_failure(monkeypatch, tmp_path):
    spots = [{"id": "a", "lat": 38.0, "lon": 21.0}, {"id": "b", "lat": 37.5, "lon": 24.0}]
    monkeypatch.setattr(relay.forecast, "load_spots", lambda: spots)
    monkeypatch.setattr(relay, "RETRY_SECONDS", 0)
    old = tmp_path / "open-meteo" / "37.5000_24.0000.json"
    old.parent.mkdir(parents=True)
    old.write_text("previous")

    def get(url, params):
        if params["latitude"] == 37.5:
            raise sources.SourceError("429")
        assert params["forecast_days"] == sources.RELAY_DAYS
        return ANSWER
    monkeypatch.setattr(sources, "_get_json", get)

    assert relay.run(tmp_path) == 0
    saved = json.loads((tmp_path / "open-meteo" / "38.0000_21.0000.json").read_text())
    assert saved["data"] == ANSWER and saved["spot"] == "a"
    assert old.read_text() == "previous"


def test_relay_script_fails_when_every_spot_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(relay.forecast, "load_spots", lambda: [{"id": "a", "lat": 38.0, "lon": 21.0}])
    monkeypatch.setattr(relay, "RETRY_SECONDS", 0)
    monkeypatch.setattr(sources, "_get_json", lambda url, params: (_ for _ in ()).throw(sources.SourceError("429")))
    assert relay.run(tmp_path) == 1
