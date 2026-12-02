"""Web server: JSON API (for the website and the future Android app) + website.

Author: PyCat
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import __author__, __version__, forecast, sources

app = FastAPI(
    title="Knotic API",
    version=__version__,
    contact={"name": __author__, "url": "https://pycat.pythonanywhere.com"},
)


@app.get("/api/spots")
def list_spots():
    return forecast.load_spots()


@app.get("/api/forecast/{spot_id}")
def get_forecast(spot_id: str,
                 days: int = Query(3, ge=1, le=7),
                 weight: float = Query(75, ge=30, le=150, description="Surfer weight in kg")):
    spot = forecast.get_spot(spot_id)
    if spot is None:
        raise HTTPException(404, "Unknown spot")
    try:
        return forecast.build_forecast(spot, days, weight)
    except sources.SourceError as exc:
        raise HTTPException(502, str(exc)) from exc


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
