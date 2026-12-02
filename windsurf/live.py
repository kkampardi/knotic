"""Live observations from weather stations (e.g. the Rio–Antirrio bridge).

Author: PyCat

The Rio station belongs to the National Observatory of Athens (meteo.gr).
Its data may only be used with their consent, so no fetcher is registered
yet: the API answers "not available" and the website shows "coming soon".

When permission arrives, write a function that returns an observation dict
(see `_demo_observation` for the shape) and add it to `FETCHERS`, e.g.

    FETCHERS["rio"] = fetch_rio_from_meteo_gr

For local previews only, KNOTIC_LIVE_DEMO=1 serves clearly-labelled fake data.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Callable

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

# station id -> function returning an observation dict (raise sources.SourceError on failure)
FETCHERS: dict[str, Callable[[dict], dict]] = {}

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
                "message": "Live data coming soon — waiting for permission from meteo.gr."}

    now = time.time()
    with _lock:
        hit = _cache.get(station_id)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        obs = dict(fetch(station))
    except sources.SourceError:
        return {**base, "available": False, "message": "Live data temporarily unavailable."}

    direction = obs.get("direction_deg")
    obs["direction"] = None if direction is None else analysis.compass(direction)
    if obs.get("wind_kn") is not None:
        obs["beaufort"] = analysis.beaufort(obs["wind_kn"])
    result = {**base, "available": True, "demo": demo, "observation": obs}
    with _lock:
        _cache[station_id] = (now, result)
    return result
