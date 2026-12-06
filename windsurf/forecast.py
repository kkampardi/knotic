"""Collects data from all sources, merges it and adds the windsurf analysis.

Author: PyCat
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from . import analysis, quips, sources

SPOTS_FILE = Path(__file__).resolve().parent.parent / "spots.json"
CACHE_SECONDS = 30 * 60

# name -> (fetch function, attribution shown to users)
SOURCES = {
    "Open-Meteo": (sources.open_meteo_weather, "Open-Meteo.com (CC BY 4.0)"),
    "Open-Meteo Marine": (sources.open_meteo_marine, "Open-Meteo.com (CC BY 4.0)"),
    "MET Norway": (sources.met_no, "MET Norway / yr.no (CC BY 4.0)"),
}
WIND_SOURCES = ("Open-Meteo", "MET Norway")

# Fetch the sources at the same time using threads. Hosts that disable threads
# in web apps (e.g. PythonAnywhere's uWSGI) must set this to False — the WSGI
# entry point (windsurf/wsgi.py) does — or requests hang forever.
PARALLEL_FETCH = True

_cache: dict[tuple, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def load_spots() -> list[dict]:
    return json.loads(SPOTS_FILE.read_text(encoding="utf-8"))


def get_spot(spot_id: str) -> dict | None:
    return next((s for s in load_spots() if s["id"] == spot_id), None)


def _fetch_all(spot: dict, days: int) -> dict[str, dict]:
    """Fetch every source (in parallel if allowed). Failed sources map to {"error": ...}."""
    key = (spot["lat"], spot["lon"], days)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]

    def run(fetch):
        try:
            return fetch(spot["lat"], spot["lon"], days)
        except sources.SourceError as exc:
            return {"error": str(exc)}

    if PARALLEL_FETCH:
        with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
            futures = {name: pool.submit(run, fetch) for name, (fetch, _) in SOURCES.items()}
            raw = {name: f.result() for name, f in futures.items()}
    else:
        raw = {name: run(fetch) for name, (fetch, _) in SOURCES.items()}

    # Only cache if at least one wind source worked, so outages retry soon.
    if any("error" not in raw[n] for n in WIND_SOURCES):
        with _cache_lock:
            _cache[key] = (now, raw)
    return raw


def _utc(key: str) -> datetime:
    return datetime.fromisoformat(key).replace(tzinfo=timezone.utc)


def _r(value, digits=1):
    return None if value is None else round(value, digits)


def build_forecast(spot: dict, days: int = 3, weight_kg: float = 75,
                   style: str = analysis.DEFAULT_STYLE) -> dict:
    raw = _fetch_all(spot, days)
    wind_ok = [n for n in WIND_SOURCES if "error" not in raw[n]]
    if not wind_ok:
        raise sources.SourceError("No wind source responded")

    tz = ZoneInfo(spot["timezone"])
    om = raw["Open-Meteo"].get("hours", {})
    met = raw["MET Norway"].get("hours", {})
    marine = raw["Open-Meteo Marine"].get("hours", {})

    # Daylight periods (UTC) from Open-Meteo, if available.
    daylight = []
    for d in raw["Open-Meteo"].get("daily", {}).values():
        if d.get("sunrise") and d.get("sunset"):
            daylight.append((_utc(d["sunrise"]), _utc(d["sunset"])))

    def is_daylight(t_utc: datetime) -> bool:
        # From an hour before sunrise (first light, e.g. 07:00 in winter) to sunset.
        # Fallback when sunrise data is missing: 07:00–18:00 local.
        if daylight:
            return any(rise - timedelta(hours=1) <= t_utc <= sset for rise, sset in daylight)
        return 7 <= t_utc.astimezone(tz).hour <= 18

    # Today starts at local midnight (so the morning is shown too); hours
    # before now are marked "past".
    now_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = (datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
             .astimezone(timezone.utc))
    end = start + timedelta(days=days)
    keys = sorted(k for k in (om.keys() | met.keys()) if start <= _utc(k) < end)

    hours = []
    for k in keys:
        o, w = om.get(k, {}), marine.get(k, {})
        models = {**o.get("models", {}), **met.get(k, {}).get("models", {})}
        if not models:
            continue

        winds = [m["wind"] for m in models.values()]
        wind = mean(winds)
        direction = analysis.circular_mean([m["direction"] for m in models.values()])
        gusts = [g for m in models.values() if (g := m["gust"]) is not None]
        gust = max(mean(gusts), wind) if gusts else None
        shore = None if direction is None else analysis.shore_relation(direction, spot["sea_bearing"])
        stars, warnings = analysis.rate(wind, gust, shore, w.get("wave_height"))
        agreement, sd = analysis.model_agreement(winds)
        if agreement == "low":
            warnings.append({"code": "uncertain", "text": "Models disagree — uncertain forecast"})

        t_utc = _utc(k)
        hours.append({
            "time": t_utc.astimezone(tz).isoformat(timespec="minutes"),
            "daylight": is_daylight(t_utc),
            "past": t_utc < now_hour,
            "wind_kn": _r(wind),
            "wind_by_model": {n: _r(m["wind"]) for n, m in models.items()},
            "by_model": {n: _model_hour(m, spot, w.get("wave_height"), weight_kg, style)
                         for n, m in models.items()},
            "model_count": len(models),
            "model_stdev_kn": _r(sd),
            "agreement": agreement,
            "gust_kn": _r(gust),
            "beaufort": analysis.beaufort(wind),
            "direction_deg": _r(direction, 0),
            "direction": None if direction is None else analysis.compass(direction),
            "shore": shore,
            "shore_label": analysis.SHORE_LABELS.get(shore),
            "temperature_c": _r(o.get("temperature_2m")),
            "precipitation_mm": _r(o.get("precipitation")),
            "cloud_cover_pct": o.get("cloud_cover"),
            "wave_height_m": _r(w.get("wave_height")),
            "wave_period_s": _r(w.get("wave_period")),
            "wave_direction_deg": _r(w.get("wave_direction"), 0),
            "swell_height_m": _r(w.get("swell_wave_height")),
            "swell_period_s": _r(w.get("swell_wave_period")),
            "sea_temperature_c": _r(w.get("sea_surface_temperature")),
            "sail_m2": analysis.sail_size(wind, weight_kg, style),
            "stars": stars,
            "warnings": warnings,
        })

    return {
        "spot": spot,
        "weight_kg": weight_kg,
        "style": style,
        "generated_at": datetime.now(tz).isoformat(timespec="minutes"),
        "sources": [
            {"name": n, "ok": "error" not in raw[n], "error": raw[n].get("error"),
             "attribution": attr, "relay_fetched_at": raw[n].get("relay_fetched_at")}
            for n, (_, attr) in SOURCES.items()
        ],
        "days": _summarize_days(hours, spot["id"], weight_kg, style),
        "hours": hours,
    }


def _model_hour(m: dict, spot: dict, wave_height, weight_kg: float, style: str) -> dict:
    """One model's view of an hour, so the page can show any single model."""
    wind, gust, direction = m["wind"], m.get("gust"), m.get("direction")
    if gust is not None:
        gust = max(gust, wind)
    shore = None if direction is None else analysis.shore_relation(direction, spot["sea_bearing"])
    stars, _ = analysis.rate(wind, gust, shore, wave_height)
    return {
        "wind_kn": _r(wind),
        "gust_kn": _r(gust),
        "beaufort": analysis.beaufort(wind),
        "direction_deg": _r(direction, 0),
        "direction": None if direction is None else analysis.compass(direction),
        "shore": shore,
        "sail_m2": analysis.sail_size(wind, weight_kg, style),
        "stars": stars,
    }


def _summarize_days(hours: list[dict], spot_id: str, weight_kg: float = 75,
                    style: str = analysis.DEFAULT_STYLE) -> list[dict]:
    by_date: dict[str, list[dict]] = {}
    for h in hours:
        if h["daylight"]:
            by_date.setdefault(h["time"][:10], []).append(h)

    days = []
    for date, hs in by_date.items():
        # Rating, best window and gear look only at hours still to come
        # (for today); the wind/gust/wave ranges cover the whole day.
        ahead = [h for h in hs if not h.get("past")] or hs
        best = max(h["stars"] for h in ahead)
        window = None
        longest = ahead  # gear is sized for the best window, or the rest of the day if none
        if best > 0:
            # Longest run of consecutive hours with the best rating.
            run, longest = [], []
            for h in ahead:
                run = run + [h] if h["stars"] == best else []
                if len(run) > len(longest):
                    longest = run
            last = datetime.fromisoformat(longest[-1]["time"]) + timedelta(hours=1)
            window = f'{longest[0]["time"][11:16]}–{last.strftime("%H:%M")}'
        winds = [h["wind_kn"] for h in hs]
        gusts = [h["gust_kn"] for h in hs if h["gust_kn"] is not None]
        waves = [h["wave_height_m"] for h in hs if h["wave_height_m"] is not None]
        day = {
            "date": date,
            "best_stars": best,
            "best_window": window,
            "wind_min_kn": min(winds),
            "wind_max_kn": max(winds),
            "gust_max_kn": max(gusts) if gusts else None,
            "main_direction": analysis.compass(analysis.circular_mean(
                [h["direction_deg"] for h in hs]) or 0),
            "wave_max_m": max(waves) if waves else None,
        }
        mood = quips.day_mood(day, hs)
        day["mood"] = mood
        day["mood_emoji"] = quips.EMOJI[mood]
        day["quip"] = quips.quip_for(mood, date, spot_id)
        gear_winds = [h["wind_kn"] for h in longest]
        day["gear"] = analysis.gear(min(gear_winds), max(gear_winds), weight_kg, style)
        days.append(day)
    return days
