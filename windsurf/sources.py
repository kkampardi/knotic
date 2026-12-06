"""Weather data sources.

Author: PyCat

Every source returns hourly data keyed by UTC hour ("YYYY-MM-DDTHH:00"),
so sources with different time zones line up. To add a source (e.g.
meteo.gr once permission is granted), write a function with the same
shape and register it in forecast.py.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import requests

TIMEOUT = 15
MS_TO_KN = 1.943844
# MET Norway asks apps to identify themselves; set WINDSURF_CONTACT to
# your site or e-mail to follow their terms of service.
USER_AGENT = "knotic/0.1 " + os.environ.get("WINDSURF_CONTACT", "(personal project)")


class SourceError(Exception):
    pass


def _get_json(url: str, params: dict) -> dict:
    try:
        resp = requests.get(url, params=params, timeout=TIMEOUT,
                            headers={"User-Agent": USER_AGENT})
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise SourceError(str(exc)) from exc


def _columns_to_rows(block: dict) -> dict[str, dict]:
    """Open-Meteo returns columns ({time: [...], x: [...]}); turn into rows."""
    times = block["time"]
    return {t: {k: v[i] for k, v in block.items() if k != "time"}
            for i, t in enumerate(times)}


# Weather models requested from Open-Meteo (API name -> label shown to users).
# All come back in a single request. Order = display order.
OPEN_METEO_MODELS = {
    "ecmwf_ifs025": "ECMWF",
    "icon_eu": "ICON-EU",
    "gfs_seamless": "GFS",
    "meteofrance_arpege_europe": "ARPEGE",
    "ukmo_global_deterministic_10km": "UKMO",
    "italia_meteo_arpae_icon_2i": "ICON-2I",
}
_EXTRA_FIELDS = ("temperature_2m", "precipitation", "cloud_cover")


# When Open-Meteo refuses us (429: shared hosting IPs such as PythonAnywhere's
# use up the free limit), read the copy that the GitHub Action in
# .github/workflows/relay.yml fetches every hour (see windsurf/relay.py).
# Set KNOTIC_RELAY_URL to "" to switch the relay off.
RELAY_URL = os.environ.get(
    "KNOTIC_RELAY_URL", "https://raw.githubusercontent.com/kkampardi/knotic/data/open-meteo")
RELAY_MAX_AGE_HOURS = 6
RELAY_DAYS = 7  # the relay always fetches the longest forecast


def open_meteo_params(lat: float, lon: float, days: int) -> dict:
    return {
        "latitude": lat, "longitude": lon,
        "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m," + ",".join(_EXTRA_FIELDS),
        "daily": "sunrise,sunset",
        "models": ",".join(OPEN_METEO_MODELS),
        "wind_speed_unit": "kn",
        "timezone": "GMT",
        "forecast_days": days,
    }


def relay_file_name(lat: float, lon: float) -> str:
    return f"{lat:.4f}_{lon:.4f}.json"


def open_meteo_from_relay(lat: float, lon: float) -> dict:
    """The relay's copy of the Open-Meteo answer, if it is recent enough."""
    if not RELAY_URL:
        raise SourceError("relay switched off")
    saved = _get_json(f"{RELAY_URL}/{relay_file_name(lat, lon)}", {})
    try:
        fetched = datetime.fromisoformat(saved["fetched_at"])
        data = saved["data"]
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceError("relay file not recognised") from exc
    age_h = (datetime.now(timezone.utc) - fetched).total_seconds() / 3600
    if age_h > RELAY_MAX_AGE_HOURS:
        raise SourceError(f"relay copy is {age_h:.0f} h old")
    return {**parse_open_meteo_weather(data), "relay_fetched_at": fetched.isoformat()}


def open_meteo_weather(lat: float, lon: float, days: int) -> dict:
    """Wind from several models; temperature/rain/cloud from the first model that has them.

    Every hour has {"models": {label: {"wind", "gust", "direction"}}, ...extras}.
    Models that do not reach that far ahead are simply missing for that hour.
    Falls back to the GitHub relay when Open-Meteo refuses or fails.
    """
    try:
        data = _get_json("https://api.open-meteo.com/v1/forecast", open_meteo_params(lat, lon, days))
    except SourceError as live_error:
        try:
            return open_meteo_from_relay(lat, lon)
        except SourceError as relay_error:
            raise SourceError(f"{live_error} (relay: {relay_error})") from live_error
    return parse_open_meteo_weather(data)


def parse_open_meteo_weather(data: dict) -> dict:
    """Turn an Open-Meteo multi-model answer into hours keyed by UTC hour."""
    hourly = data["hourly"]

    def column(field: str, model: str) -> list:
        # With several models Open-Meteo suffixes every field: wind_speed_10m_icon_eu
        return hourly.get(f"{field}_{model}") or hourly.get(field) or []

    hours = {}
    for i, t in enumerate(hourly["time"]):
        models = {}
        for api_name, label in OPEN_METEO_MODELS.items():
            wind = _at(column("wind_speed_10m", api_name), i)
            if wind is not None:
                models[label] = {
                    "wind": wind,
                    "gust": _at(column("wind_gusts_10m", api_name), i),
                    "direction": _at(column("wind_direction_10m", api_name), i),
                }
        row = {"models": models}
        for field in _EXTRA_FIELDS:
            row[field] = next((v for m in OPEN_METEO_MODELS
                               if (v := _at(column(field, m), i)) is not None), None)
        hours[t] = row

    # Sunrise/sunset are the same for every model; take the first column found.
    daily_src = data.get("daily", {})
    daily = {}
    for field in ("sunrise", "sunset"):
        col = next((v for k, v in daily_src.items() if k.startswith(field)), [])
        for i, value in enumerate(col):
            daily.setdefault(i, {})[field] = value
    return {"hours": hours, "daily": daily}


def _at(values: list, i: int):
    return values[i] if i < len(values) else None


def open_meteo_marine(lat: float, lon: float, days: int) -> dict:
    data = _get_json("https://marine-api.open-meteo.com/v1/marine", {
        "latitude": lat, "longitude": lon,
        "hourly": "wave_height,wave_period,wave_direction,"
                  "swell_wave_height,swell_wave_period,sea_surface_temperature",
        "timezone": "GMT",
        "forecast_days": days,
    })
    return {"hours": _columns_to_rows(data["hourly"])}


def met_no(lat: float, lon: float, days: int) -> dict:
    data = _get_json("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                     {"lat": round(lat, 4), "lon": round(lon, 4)})
    hours = {}
    for step in data["properties"]["timeseries"]:
        t = datetime.fromisoformat(step["time"].replace("Z", "+00:00")).astimezone(timezone.utc)
        d = step["data"]["instant"]["details"]
        speed = d.get("wind_speed")
        if speed is None:
            continue
        hours[t.strftime("%Y-%m-%dT%H:00")] = {"models": {"MET Norway": {
            "wind": speed * MS_TO_KN,
            "gust": None,  # not available in the compact product
            "direction": d.get("wind_from_direction"),
        }}}
    return {"hours": hours}
