"""Forecast verification: measured vs day-before forecast."""
import json
from datetime import datetime, timezone

import pytest

from windsurf import sources, verify, wsgi
from tests.test_wsgi import _call

IEM_CSV = """station,valid,sknt,drct
LGRX,2026-12-05 09:50,10.00,90.00
LGRX,2026-12-05 10:50,0.00,0.00
LGRX,2026-12-05 11:50,null,null
LGRX,2026-12-05 12:20,14.00,270.00
"""


def test_metar_csv_goes_to_the_nearest_hour_and_skips_missing():
    obs = verify.parse_iem_csv(IEM_CSV)
    assert obs["2026-12-05T10:00"] == {"wind": 10.0, "direction": 90.0}
    assert obs["2026-12-05T11:00"] == {"wind": 0.0, "direction": None}   # calm: no direction
    assert "2026-12-05T12:00" in obs and obs["2026-12-05T12:00"]["wind"] == 14.0
    assert len(obs) == 3


def test_previous_runs_are_read_per_model():
    data = {"hourly": {"time": ["2026-12-05T10:00", "2026-12-05T11:00"],
                       "wind_speed_10m_previous_day1_icon_eu": [12.0, None],
                       "wind_direction_10m_previous_day1_icon_eu": [80, 90]}}
    models = verify.parse_previous_runs(data)
    assert models == {"ICON-EU": {"2026-12-05T10:00": {"wind": 12.0, "direction": 80}}}


def test_model_stats():
    pairs = [({"wind": 10, "direction": 0}, {"wind": 13, "direction": 350}),
             ({"wind": 10, "direction": 0}, {"wind": 9, "direction": 20}),
             ({"wind": 2, "direction": 0}, {"wind": 2, "direction": 180})]   # too light for direction
    s = verify.model_stats(pairs)
    assert s["n"] == 3
    assert s["bias_kn"] == 0.7            # (+3 -1 +0) / 3
    assert s["mae_kn"] == 1.3             # (3 + 1 + 0) / 3
    assert s["within3_pct"] == 100
    assert s["n_windy"] == 2 and s["mae_windy_kn"] == 2.0
    assert s["dir_err_deg"] == 15         # 10° and 20°, the calm hour is ignored
    assert verify.model_stats([]) == {"n": 0}


def test_build_stats_ranks_models_and_adds_the_average():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    hours = [f"2026-12-06T{h:02d}:00" for h in range(0, 12)]
    obs = {h: {"wind": 15.0, "direction": 270.0} for h in hours}
    models = {"GOOD": {h: {"wind": 15.5, "direction": 270.0} for h in hours},
              "BAD": {h: {"wind": 22.0, "direction": 90.0} for h in hours}}
    result = verify.build_stats(verify.STATIONS["araxos"], obs, models, now=now)
    ranking = [s["name"] for s in result["stats"]["7"]]
    assert ranking == ["GOOD", "Knotic average", "BAD"]
    assert result["stats"]["30"][0]["bias_kn"] == 0.5
    assert result["measured_hours"] == 12
    assert len(result["series"]["time"]) == verify.DAYS * 24 + 1
    assert result["series"]["measured"][-13] == 15.0 and result["series"]["measured"][-1] is None
    assert "available" not in result["station"]


def test_rio_is_listed_but_waits_for_permission(monkeypatch):
    monkeypatch.setattr(sources, "_get_json", lambda *a: pytest.fail("must not fetch"))
    data = verify.get_stats("rio")
    assert data["available"] is False and "permission" in data["message"]
    assert verify.get_stats("nowhere") is None


def test_stats_api_through_wsgi(monkeypatch):
    verify._cache.clear()
    published = {"station": {"id": "araxos"}, "stats": {}, "series": {}}
    seen = []
    monkeypatch.setattr(sources, "_get_json", lambda url, params: seen.append(url) or published)
    status, _, body = _call(wsgi.application, "/api/stats/araxos")
    assert status.startswith("200") and json.loads(body)["available"] is True
    assert seen[0].endswith("/stats/araxos.json")
    _call(wsgi.application, "/api/stats/araxos")
    assert len(seen) == 1                                     # cached
    status, _, body = _call(wsgi.application, "/api/stats")
    assert [s["id"] for s in json.loads(body)] == ["araxos", "rio"]
    assert _call(wsgi.application, "/api/stats/nowhere")[0].startswith("404")

    verify._cache.clear()
    monkeypatch.setattr(sources, "_get_json", lambda *a: (_ for _ in ()).throw(sources.SourceError("down")))
    assert _call(wsgi.application, "/api/stats/araxos")[0].startswith("502")
    verify._cache.clear()
