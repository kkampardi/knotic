"""Live conditions for the header cards: Rio bridge and Araxos airport.

Author: PyCat

Each station has an ordered list of sources; the first one that works wins.

Rio bridge
  1. meteo.gr station (National Observatory of Athens) — a real measurement.
     Switched OFF until further notice; set KNOTIC_LIVE_RIO=1 to switch it on
     (needs NOA's permission, and a host that may reach meteo.gr).
  2. Open-Meteo "current" — a MODEL ESTIMATE for the bridge, not a measurement.

Araxos airport (LGRX, ~30 km west of the bridge)
  1. METAR from aviationweather.gov (NOAA, public domain) — a real measurement.

Results are cached for 5 minutes. KNOTIC_LIVE_DEMO=1 serves labelled fake data
for local previews.
"""
from __future__ import annotations

import html
import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import requests

from . import analysis, sources

STATIONS = {
    "rio": {
        "id": "rio",
        "name": "Rio Bridge",
        "note": None,
        "lat": 38.32,
        "lon": 21.77,
        "timezone": "Europe/Athens",
        "meteo_gr_url": "https://penteli.meteo.gr/stations/rio/",
    },
    "araxos": {
        "id": "araxos",
        "name": "Araxos Airport",
        "note": "≈30 km west of the bridge",
        "icao": "LGRX",
        "lat": 38.15,
        "lon": 21.42,
        "timezone": "Europe/Athens",
    },
}

KMH_TO_KN = 1 / 1.852
STALE_MINUTES = 60          # older readings are flagged so the card can say so
CACHE_SECONDS = 5 * 60
_DIRECTIONS = {name: i * 22.5 for i, name in enumerate(
    ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
     "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"])}

Fetcher = Callable[[dict], dict]


def _get(url: str, **params) -> requests.Response:
    try:
        resp = requests.get(url, params=params or None, timeout=sources.TIMEOUT,
                            headers={"User-Agent": sources.USER_AGENT})
        resp.raise_for_status()
        return resp
    except requests.RequestException as exc:
        raise sources.SourceError(str(exc)) from exc


# --- meteo.gr station page (real measurement; off by default) ---------------------

def _page_lines(page: str) -> list[str]:
    """Visible text of an HTML page, one trimmed line per text node."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", "\n", page))
    return [line.strip() for line in text.splitlines() if line.strip()]


def _after(lines: list[str], label: str, pattern: str, within: int = 4):
    """First match of `pattern` in the few lines after the line that is (or starts with) `label`."""
    for i, line in enumerate(lines):
        if line == label or line.startswith(label + " /"):
            for candidate in lines[i + 1:i + 1 + within]:
                m = re.search(pattern, candidate, re.I)
                if m:
                    return m
    return None


def parse_meteo_gr_station(page: str, tz_name: str = "Europe/Athens") -> dict:
    """Read the 'Latest Values' block of a meteo.gr (NOA) station page."""
    lines = _page_lines(page)
    stamp = _after(lines, "Latest Values", r"(\d{2})/(\d{2})/(\d{4}) (\d{1,2}):(\d{2})")
    wind = _after(lines, "Wind", r"([\d.]+)\s*km/h(?:\s+at\s+([NSEW]{1,3}))?")
    if not stamp or not wind:
        raise sources.SourceError("Station page layout not recognised")
    day, month, year, hour, minute = map(int, stamp.groups())
    observed = datetime(year, month, day, hour, minute, tzinfo=ZoneInfo(tz_name))

    temp = _after(lines, "Temperature", r"(-?[\d.]+)\s*°C")
    dew = _after(lines, "Dew Point", r"(-?[\d.]+)\s*°C")
    gust = _after(lines, "High Wind Gust", r"([\d.]+)\s*km/h\s+at\s+(\d{1,2}:\d{2})", within=3)
    return {
        "observed_at": observed.astimezone(timezone.utc).isoformat(),
        "wind_kn": round(float(wind.group(1)) * KMH_TO_KN, 1),
        "gust_kn": None,  # the page has no current gust, only today's maximum
        "max_gust_today_kn": round(float(gust.group(1)) * KMH_TO_KN, 1) if gust else None,
        "max_gust_today_time": gust.group(2) if gust else None,
        "direction_deg": _DIRECTIONS.get((wind.group(2) or "").upper()),
        "temperature_c": float(temp.group(1)) if temp else None,
        "dew_point_c": float(dew.group(1)) if dew else None,
    }


def fetch_meteo_gr(station: dict) -> dict:
    resp = _get(station["meteo_gr_url"])
    # The server sends no charset; the page is UTF-8 (Greek labels).
    obs = parse_meteo_gr_station(resp.content.decode("utf-8", errors="replace"), station["timezone"])
    return {**obs, "kind": "measurement",
            "source_name": "National Observatory of Athens / meteo.gr",
            "source_url": station["meteo_gr_url"]}


# --- Open-Meteo "current" (model estimate) ------------------------------------------

def fetch_open_meteo_current(station: dict) -> dict:
    data = _get("https://api.open-meteo.com/v1/forecast",
                latitude=station["lat"], longitude=station["lon"],
                current="wind_speed_10m,wind_gusts_10m,wind_direction_10m,temperature_2m,dew_point_2m",
                wind_speed_unit="kn", timezone="GMT").json()
    cur = data.get("current") or {}
    if cur.get("wind_speed_10m") is None or not cur.get("time"):
        raise sources.SourceError("No current values from Open-Meteo")
    observed = datetime.fromisoformat(cur["time"]).replace(tzinfo=timezone.utc)
    return {
        "kind": "model",
        "observed_at": observed.isoformat(),
        "wind_kn": round(cur["wind_speed_10m"], 1),
        "gust_kn": None if cur.get("wind_gusts_10m") is None else round(cur["wind_gusts_10m"], 1),
        "direction_deg": cur.get("wind_direction_10m"),
        "temperature_c": cur.get("temperature_2m"),
        "dew_point_c": cur.get("dew_point_2m"),
        "source_name": "Open-Meteo",
        "source_url": "https://open-meteo.com/",
    }


# --- METAR (airport measurement) -----------------------------------------------------

def parse_metar(report: dict, icao: str) -> dict:
    """One report from aviationweather.gov's JSON METAR API."""
    if report.get("obsTime") is not None:
        observed = datetime.fromtimestamp(int(report["obsTime"]), tz=timezone.utc)
    elif report.get("reportTime"):
        observed = datetime.fromisoformat(report["reportTime"].replace("Z", "+00:00"))
    else:
        raise sources.SourceError("METAR without a time")
    wdir = report.get("wdir")
    return {
        "kind": "measurement",
        "observed_at": observed.astimezone(timezone.utc).isoformat(),
        "wind_kn": float(report.get("wspd") or 0),
        "gust_kn": None if report.get("wgst") is None else float(report["wgst"]),
        "direction_deg": float(wdir) if isinstance(wdir, (int, float)) else None,  # "VRB" = variable
        "variable_direction": wdir == "VRB",
        "temperature_c": report.get("temp"),
        "dew_point_c": report.get("dewp"),
        "raw": report.get("rawOb"),
        "source_name": f"METAR {icao} (NOAA aviationweather.gov)",
        "source_url": f"https://aviationweather.gov/data/metar/?ids={icao}",
    }


def fetch_metar(station: dict) -> dict:
    reports = _get("https://aviationweather.gov/api/data/metar",
                   ids=station["icao"], format="json", hours=3).json()
    if not reports:
        raise sources.SourceError("No recent METAR (the airport may be closed)")
    latest = max(reports, key=lambda r: r.get("obsTime") or 0)
    return parse_metar(latest, station["icao"])


# --- source selection, cache ---------------------------------------------------------

# station id -> ordered list of (env var that must be "1", or None) and fetcher
SOURCES: dict[str, list[tuple[str | None, Fetcher]]] = {
    "rio": [("KNOTIC_LIVE_RIO", fetch_meteo_gr),       # off until further notice
            (None, fetch_open_meteo_current)],
    "araxos": [(None, fetch_metar)],
}

_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def _demo_observation(station: dict) -> dict:
    """Fake but realistic reading, for previewing the cards locally."""
    return {
        "kind": "measurement",
        "observed_at": datetime.now(timezone.utc).replace(second=0, microsecond=0).isoformat(),
        "wind_kn": 17.4,
        "gust_kn": 23.8,
        "direction_deg": 300,
        "temperature_c": 14.2,
        "dew_point_c": 8.6,
        "source_name": "Demo data",
        "source_url": None,
    }


def _candidates(station_id: str) -> list[tuple[Fetcher, bool]]:
    if os.environ.get("KNOTIC_LIVE_DEMO") == "1":
        return [(_demo_observation, True)]
    return [(fetch, False) for env_var, fetch in SOURCES.get(station_id, [])
            if env_var is None or os.environ.get(env_var) == "1"]


def get_live(station_id: str) -> dict | None:
    """Latest conditions for a station, or None if the station is unknown."""
    station = STATIONS.get(station_id)
    if station is None:
        return None
    public = {k: v for k, v in station.items() if k not in ("meteo_gr_url",)}
    base = {"station": public}

    candidates = _candidates(station_id)
    if not candidates:
        return {**base, "available": False, "message": "Live data coming soon."}

    now = time.time()
    with _lock:
        hit = _cache.get(station_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]

    obs, demo = None, False
    for fetch, demo in candidates:
        try:
            obs = dict(fetch(station))
            break
        except (sources.SourceError, ValueError, KeyError, TypeError):
            continue
    if obs is None:
        return {**base, "available": False, "message": "Live data temporarily unavailable."}

    age_min = (datetime.now(timezone.utc) - datetime.fromisoformat(obs["observed_at"])).total_seconds() / 60
    obs["stale"] = age_min > STALE_MINUTES
    direction = obs.get("direction_deg")
    obs["direction"] = None if direction is None else analysis.compass(direction)
    if obs.get("wind_kn") is not None:
        obs["beaufort"] = analysis.beaufort(obs["wind_kn"])
    result = {**base, "available": True, "demo": demo, "observation": obs}
    with _lock:
        _cache[station_id] = (now, result)
    return result
