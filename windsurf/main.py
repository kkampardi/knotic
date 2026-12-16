"""Web server: JSON API (for the website and the future Android app) + website.

Author: PyCat
"""
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import __author__, __version__, analysis, forecast, live, sources, verify

app = FastAPI(
    title="Knotic API",
    version=__version__,
    contact={"name": __author__, "url": "https://pycat.pythonanywhere.com"},
)


@app.get("/api/spots")
def list_spots():
    return forecast.load_spots()


@app.get("/api/live/{station_id}")
def get_live(station_id: str):
    """Latest live observation from a weather station (e.g. rio)."""
    data = live.get_live(station_id)
    if data is None:
        raise HTTPException(404, "Unknown station")
    return data


@app.get("/api/stats")
def list_stat_stations():
    """Stations whose measurements are compared with the model forecasts."""
    return verify.list_stations()


@app.get("/api/stats/{station_id}")
def get_stats(station_id: str):
    """How close each model's day-before forecast was to the measured wind."""
    try:
        data = verify.get_stats(station_id)
    except sources.SourceError as exc:
        raise HTTPException(502, str(exc)) from exc
    if data is None:
        raise HTTPException(404, "Unknown station")
    return data


@app.get("/api/styles")
def list_styles():
    """Windsurf styles the forecast can size gear for."""
    return [{"id": k, "label": v["label"]} for k, v in analysis.STYLES.items()]


@app.get("/api/forecast/{spot_id}")
def get_forecast(spot_id: str,
                 days: int = Query(3, ge=1, le=7),
                 weight: float = Query(75, ge=30, le=150, description="Surfer weight in kg"),
                 style: Literal["freeride", "slalom", "race", "freestyle", "wave"] = Query(
                     analysis.DEFAULT_STYLE, description="Windsurf style, changes the gear advice")):
    spot = forecast.get_spot(spot_id)
    if spot is None:
        raise HTTPException(404, "Unknown spot")
    try:
        return forecast.build_forecast(spot, days, weight, style)
    except sources.SourceError as exc:
        raise HTTPException(502, str(exc)) from exc


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
