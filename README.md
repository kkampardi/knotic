# Knotic

Forecasts for windsurfers: wind, gusts, direction relative to the beach,
waves, swell, sea temperature, suggested sail size and a ★ rating.

**Author:** [PyCat](https://pycat.pythonanywhere.com) · © 2026 Knotic

## Getting started

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

Open http://localhost:8010 — API docs: http://localhost:8010/docs

Tests: `.venv/bin/pytest`

## Layout

```
spots.json            the spots (add new ones here)
windsurf/sources.py   weather sources (one function per source)
windsurf/forecast.py  merges the sources, 30-minute cache
windsurf/analysis.py  Beaufort, onshore/offshore, sail size, rating
windsurf/main.py      the server (FastAPI): /api/spots, /api/forecast/{id}
static/               the website
```

The website gets all its data from `/api`. The Android app will use the
same API.

## Spots

Each spot in `spots.json` has a `sea_bearing`: the direction (degrees)
you face when standing on the beach looking at the sea
(0 = North, 90 = East, 180 = South, 270 = West). This is used to work out
whether the wind is onshore or offshore.

⚠️ The Mavri Miti coordinates are approximate.

## Sources

| Source | Data | Licence |
|---|---|---|
| Open-Meteo Forecast | wind + gusts from 6 models (ECMWF, ICON-EU, GFS, ARPEGE, UKMO, ICON-2I) in one request; temperature, rain, sunrise/sunset | CC BY 4.0 |
| Open-Meteo Marine | waves, swell, sea temperature | CC BY 4.0 |
| MET Norway | 7th wind model | CC BY 4.0 |
| meteo.gr | *awaiting permission from the National Observatory of Athens* | — |

The shown wind is the average of all models that cover that hour (ICON-2I
reaches ~3 days, ARPEGE ~4, ICON-EU ~5, the rest 7). "Agreement" is based on
the standard deviation between models: < 2 kn good, < 4 kn fair, otherwise poor.
Models are listed in `OPEN_METEO_MODELS` in `sources.py`.

**Cost:** Open-Meteo is free for non-commercial use (up to 10,000 calls/day,
with attribution). A commercial app (ads, paid) needs an Open-Meteo
subscription. MET Norway is free with attribution.

MET Norway asks every app to identify itself with contact details:
`WINDSURF_CONTACT="(you@example.com)" ./run.sh`

To add a source: write a function in `sources.py` that returns
`{"hours": {"YYYY-MM-DDTHH:00" (UTC): {...}}}` and register it in
`SOURCES` in `forecast.py`.
