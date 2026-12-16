"""Forecast verification: how close were the models to what was measured?

Author: PyCat

For each station with real measurements we compare, hour by hour, the
wind each model forecast the DAY BEFORE (Open-Meteo "Previous Runs" API)
with the wind that was measured:

  Araxos airport (LGRX)  METAR archive of the Iowa Environmental Mesonet
  Rio bridge             needs the meteo.gr station (NOA) — waiting for
                         permission, so it is listed but not computed

Run by the GitHub Action in .github/workflows/relay.yml, which publishes
stats/<station>.json on the "data" branch; the website reads it from there.

    python -m windsurf.verify OUTPUT_DIR
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

from . import analysis, sources

DAYS = 30                 # history kept in the file (the page also shows the last 7)
WINDOWS = (7, 30)
WINDY_KN = 10             # "windsurf hours": measured wind at least this strong
DIRECTION_MIN_KN = 5      # direction errors only when there is real wind

STATIONS = {
    "araxos": {"id": "araxos", "name": "Araxos Airport", "icao": "LGRX",
               "lat": 38.151, "lon": 21.426, "available": True,
               "measured_by": "METAR LGRX (Iowa Environmental Mesonet archive)"},
    "rio": {"id": "rio", "name": "Rio Bridge", "available": False,
            "message": "Needs the meteo.gr (National Observatory of Athens) station data. "
                       "Waiting for permission."},
}

STATS_URL = os.environ.get(
    "KNOTIC_STATS_URL", "https://raw.githubusercontent.com/kkampardi/knotic/data/stats")
CACHE_SECONDS = 30 * 60


# --- data -------------------------------------------------------------------------

def _hour_key(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:00")


def nearest_hour(t: datetime) -> datetime:
    """METARs are issued at :50 (or :20/:50); 10:50 belongs to 11:00."""
    return (t + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def parse_iem_csv(text: str) -> dict[str, dict]:
    """IEM ASOS/METAR CSV (station,valid,sknt,drct) -> {UTC hour: {wind, direction}}."""
    obs = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            wind = float(row["sknt"])
        except (KeyError, TypeError, ValueError):
            continue  # missing value ("null")
        try:
            direction = float(row["drct"])
        except (KeyError, TypeError, ValueError):
            direction = None
        t = datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        # Calm is reported as 0 kn from 0°: no direction.
        obs[_hour_key(nearest_hour(t))] = {"wind": wind,
                                           "direction": direction if wind > 0 else None}
    return obs


def fetch_observations(icao: str, start: date, end: date) -> dict[str, dict]:
    import requests
    try:
        resp = requests.get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", params={
            "station": icao, "data": ["sknt", "drct"],
            "year1": start.year, "month1": start.month, "day1": start.day,
            "year2": end.year, "month2": end.month, "day2": end.day,
            "tz": "Etc/UTC", "format": "onlycomma", "latlon": "no",
            "missing": "null", "trace": "null", "report_type": 3,
        }, timeout=60, headers={"User-Agent": sources.USER_AGENT})
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise sources.SourceError(str(exc)) from exc
    return parse_iem_csv(resp.text)


def parse_previous_runs(data: dict) -> dict[str, dict[str, dict]]:
    """Open-Meteo Previous Runs answer -> {model label: {UTC hour: {wind, direction}}}."""
    hourly = data["hourly"]
    out: dict[str, dict[str, dict]] = {}
    for api_name, label in sources.OPEN_METEO_MODELS.items():
        speeds = hourly.get(f"wind_speed_10m_previous_day1_{api_name}") or []
        dirs = hourly.get(f"wind_direction_10m_previous_day1_{api_name}") or []
        hours = {}
        for i, t in enumerate(hourly["time"]):
            if i < len(speeds) and speeds[i] is not None:
                hours[t] = {"wind": speeds[i], "direction": dirs[i] if i < len(dirs) else None}
        if hours:
            out[label] = hours
    return out


def fetch_previous_runs(lat: float, lon: float, days: int) -> dict[str, dict[str, dict]]:
    data = sources._get_json("https://previous-runs-api.open-meteo.com/v1/forecast", {
        "latitude": lat, "longitude": lon,
        "hourly": "wind_speed_10m_previous_day1,wind_direction_10m_previous_day1",
        "models": ",".join(sources.OPEN_METEO_MODELS),
        "wind_speed_unit": "kn", "timezone": "GMT",
        "past_days": days, "forecast_days": 1,
    })
    return parse_previous_runs(data)


# --- statistics -------------------------------------------------------------------

def model_stats(pairs: list[tuple[dict, dict]]) -> dict:
    """pairs = [(measured, forecast)] for the same hours."""
    if not pairs:
        return {"n": 0}
    errors = [f["wind"] - o["wind"] for o, f in pairs]
    windy = [f["wind"] - o["wind"] for o, f in pairs if o["wind"] >= WINDY_KN]
    dir_errors = [analysis.angle_diff(f["direction"], o["direction"]) for o, f in pairs
                  if o["wind"] >= DIRECTION_MIN_KN
                  and o["direction"] is not None and f["direction"] is not None]
    return {
        "n": len(errors),
        "bias_kn": round(mean(errors), 1),                       # + = forecast too windy
        "mae_kn": round(mean(abs(e) for e in errors), 1),        # typical error
        "rmse_kn": round(math.sqrt(mean(e * e for e in errors)), 1),
        "within3_pct": round(100 * sum(abs(e) <= 3 for e in errors) / len(errors)),
        "n_windy": len(windy),
        "mae_windy_kn": round(mean(abs(e) for e in windy), 1) if windy else None,
        "dir_err_deg": round(mean(dir_errors)) if dir_errors else None,
    }


def average_forecast(models: dict[str, dict[str, dict]]) -> dict[str, dict]:
    """Knotic's own number: the mean of the models (circular mean for direction)."""
    hours = sorted(set().union(*[m.keys() for m in models.values()])) if models else []
    out = {}
    for h in hours:
        vals = [m[h] for m in models.values() if h in m]
        dirs = [v["direction"] for v in vals if v["direction"] is not None]
        out[h] = {"wind": mean(v["wind"] for v in vals),
                  "direction": analysis.circular_mean(dirs) if dirs else None}
    return out


def build_stats(station: dict, obs: dict[str, dict], models: dict[str, dict[str, dict]],
                now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    end = now.replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=DAYS)
    hours = []
    t = start
    while t <= end:
        hours.append(_hour_key(t))
        t += timedelta(hours=1)

    forecasts = {**models, "Knotic average": average_forecast(models)} if models else {}
    windows = {}
    for days in WINDOWS:
        since = _hour_key(end - timedelta(days=days))
        windows[str(days)] = sorted(
            ({"name": name, **model_stats([(obs[h], f[h]) for h in hours
                                            if h >= since and h in obs and h in f])}
             for name, f in forecasts.items()),
            key=lambda s: (s["n"] == 0, s.get("mae_kn") or 0))

    def series(src):
        return [None if h not in src else round(src[h]["wind"], 1) for h in hours]

    return {
        "station": {k: v for k, v in station.items() if k != "available"},
        "generated_at": now.isoformat(timespec="minutes"),
        "lead": "Forecast made the day before (about 24 h ahead)",
        "days": DAYS,
        "windy_kn": WINDY_KN,
        "measured_hours": sum(h in obs for h in hours),
        "stats": windows,
        "series": {"time": hours, "measured": series(obs),
                   "models": {name: series(f) for name, f in forecasts.items()}},
    }


def run(out_dir: Path) -> int:
    folder = out_dir / "stats"
    folder.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).date()
    ok = 0
    for station in STATIONS.values():
        if not station["available"]:
            continue
        try:
            obs = fetch_observations(station["icao"], today - timedelta(days=DAYS + 1),
                                     today + timedelta(days=1))
            models = fetch_previous_runs(station["lat"], station["lon"], DAYS + 1)
        except (sources.SourceError, KeyError, TypeError, ValueError) as exc:
            print(f"{station['id']}: FAILED {exc}")
            continue
        result = build_stats(station, obs, models)
        (folder / f"{station['id']}.json").write_text(
            json.dumps(result, separators=(",", ":")), encoding="utf-8")
        best = result["stats"]["30"][0]
        print(f"{station['id']}: {result['measured_hours']} measured hours, "
              f"best 30 days: {best['name']} (±{best.get('mae_kn')} kn)")
        ok += 1
    return 0 if ok else 1


# --- website side: read the published file ------------------------------------------

_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def get_stats(station_id: str) -> dict | None:
    """Stats for the page, or None for an unknown station. Raises SourceError."""
    station = STATIONS.get(station_id)
    if station is None:
        return None
    if not station["available"]:
        return {"station": {k: v for k, v in station.items() if k != "available"},
                "available": False, "message": station["message"]}
    now = time.time()
    with _lock:
        hit = _cache.get(station_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    data = {**sources._get_json(f"{STATS_URL}/{station_id}.json", {}), "available": True}
    with _lock:
        _cache[station_id] = (now, data)
    return data


def list_stations() -> list[dict]:
    return [{"id": s["id"], "name": s["name"], "available": s["available"]}
            for s in STATIONS.values()]


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1] if len(sys.argv) > 1 else "relay-out")))
