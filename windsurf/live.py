"""Live observations from weather stations (e.g. the Rio–Antirrio bridge).

Author: PyCat

The Rio station belongs to the National Observatory of Athens (meteo.gr).
Reading it is switched OFF for now: the card shows "coming soon" and nothing
is fetched from meteo.gr. To switch it on, set KNOTIC_LIVE_RIO=1 (e.g. in the
PythonAnywhere WSGI file). Then the page is read at most once every 5 minutes
(cache) and the source is credited on the card.

For local previews only, KNOTIC_LIVE_DEMO=1 serves clearly-labelled fake data.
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
        "lat": 38.32,
        "lon": 21.77,
        "timezone": "Europe/Athens",
        "provider": "National Observatory of Athens / meteo.gr",
        "provider_url": "https://penteli.meteo.gr/stations/rio/",
    },
}

KMH_TO_KN = 1 / 1.852
STALE_MINUTES = 60          # older readings are flagged so the card can say so
_DIRECTIONS = {name: i * 22.5 for i, name in enumerate(
    ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
     "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"])}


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
    gust = _after(lines, "High Wind Gust", r"([\d.]+)\s*km/h\s+at\s+(\d{1,2}:\d{2})", within=3)
    speed_kmh = float(wind.group(1))
    return {
        "observed_at": observed.astimezone(timezone.utc).isoformat(),
        "wind_kn": round(speed_kmh * KMH_TO_KN, 1),
        "gust_kn": None,  # the page has no current gust, only today's maximum
        "max_gust_today_kn": round(float(gust.group(1)) * KMH_TO_KN, 1) if gust else None,
        "max_gust_today_time": gust.group(2) if gust else None,
        "direction_deg": _DIRECTIONS.get((wind.group(2) or "").upper()),
        "temperature_c": float(temp.group(1)) if temp else None,
    }


def fetch_meteo_gr(station: dict) -> dict:
    try:
        resp = requests.get(station["provider_url"], timeout=sources.TIMEOUT,
                            headers={"User-Agent": sources.USER_AGENT})
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise sources.SourceError(str(exc)) from exc
    # The server sends no charset; the page is UTF-8 (Greek labels).
    return parse_meteo_gr_station(resp.content.decode("utf-8", errors="replace"), station["timezone"])


# station id -> function returning an observation dict (raise sources.SourceError on failure)
FETCHERS: dict[str, Callable[[dict], dict]] = {}

# Fetchers that stay off unless their environment variable is "1".
OPTIONAL_FETCHERS: dict[str, tuple[str, Callable[[dict], dict]]] = {
    "rio": ("KNOTIC_LIVE_RIO", fetch_meteo_gr),   # off until further notice
}

CACHE_SECONDS = 5 * 60
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def _demo_observation(station: dict) -> dict:
    """Fake but realistic reading, for previewing the card locally."""
    return {
        "observed_at": datetime.now(timezone.utc).replace(second=0, microsecond=0).isoformat(),
        "wind_kn": 17.4,
        "gust_kn": 23.8,
        "direction_deg": 300,
        "temperature_c": 14.2,
    }


def _fetcher(station_id: str) -> tuple[Callable[[dict], dict] | None, bool]:
    if station_id in FETCHERS:
        return FETCHERS[station_id], False
    if station_id in OPTIONAL_FETCHERS:
        env_var, fetch = OPTIONAL_FETCHERS[station_id]
        if os.environ.get(env_var) == "1":
            return fetch, False
    if os.environ.get("KNOTIC_LIVE_DEMO") == "1":
        return _demo_observation, True
    return None, False


def get_live(station_id: str) -> dict | None:
    """Latest observation for a station, or None if the station is unknown."""
    station = STATIONS.get(station_id)
    if station is None:
        return None
    base = {"station": station}

    fetch, demo = _fetcher(station_id)
    if fetch is None:
        return {**base, "available": False,
                "message": "Live wind at the bridge — coming soon."}

    now = time.time()
    with _lock:
        hit = _cache.get(station_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        obs = dict(fetch(station))
    except sources.SourceError:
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
