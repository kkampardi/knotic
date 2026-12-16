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

`notes` is shown under the spot picker, coloured by `note_level`:
`info` (green, "Good to know") for plain tips, `warning` (orange, "Heads up")
for tricky spots, `danger` (red, "Caution") for dangerous ones.

Current spots: Drepano, Patras Beach (Plaz), Mavri Miti, Loutsa Nisakia,
Anavyssos and Xylokastro (coordinates from Windguru's spot pages).

## Gear advice

Styles: Freeride, Slalom (fin), Race / Foil, Freestyle, Wave. Slalom also
suggests a fin length, and its sail curve is calibrated on a real rider
(58 kg on a 6.4 m² cam sail at ~9 kn). The hourly table can show any single
weather model instead of the average (model chips above the table).

## Open-Meteo relay (for PythonAnywhere)

Open-Meteo's free API limits requests per IP address. On shared hosting such
as PythonAnywhere many users share the same IPs, so Open-Meteo often answers
`429 Too Many Requests`. To work around it, a GitHub Action
(`.github/workflows/relay.yml`, every hour at :17) runs `python -m windsurf.relay`,
which fetches the 7-day multi-model forecast for every spot and publishes it on
the `data` branch (one force-pushed commit). When Open-Meteo refuses a request,
the app reads that copy from `raw.githubusercontent.com` (on PythonAnywhere's
free-account allowlist), if it is less than 6 hours old, and the page shows
"Open-Meteo data from HH:MM (hourly copy)". Set `KNOTIC_RELAY_URL=""` to switch
it off. It also runs on every push that changes `spots.json` or the relay, so new
spots get data at once (or run it by hand: Actions → Open-Meteo relay → Run workflow).

## Forecast accuracy page (`stats.html`)

Compares, hour by hour, the wind each model forecast the day before
(Open-Meteo Previous Runs API) with the wind measured at Araxos airport
(METAR LGRX, Iowa Environmental Mesonet archive), for the last 7 and 30 days:
typical error, bias (too windy / too light), share within ±3 kn, error in
windy hours and direction error. `python -m windsurf.verify OUT_DIR` computes
it; the relay workflow runs it every hour and publishes `stats/araxos.json`
on the `data` branch, which `/api/stats/<station>` reads
(`KNOTIC_STATS_URL` to point elsewhere). Rio bridge is listed but needs the
meteo.gr station data (waiting for permission).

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

## Deploy on PythonAnywhere next to an existing site (`/knotic`)

Knotic can live under `https://pycat.pythonanywhere.com/knotic/` inside the
existing (Django/Wagtail) web app. The two projects stay in separate git repos;
they only meet in PythonAnywhere's WSGI config file.

```
/home/pycat/pycat/    ← portfolio repo (unchanged)
/home/pycat/knotic/   ← this repo
```

1. In a Bash console:
   ```bash
   cd ~ && git clone <knotic-repo-url> knotic
   workon <your-portfolio-virtualenv>        # the venv the web app already uses
   pip install -r ~/knotic/requirements.txt
   ```
2. **Web** tab → open the WSGI configuration file
   (`/var/www/pycat_pythonanywhere_com_wsgi.py`). Keep everything that sets up
   Django, and replace the last `application = ...` line with:
   ```python
   sys.path.insert(0, "/home/pycat/knotic")
   from windsurf.wsgi import mount
   application = mount(get_wsgi_application(), "/knotic")
   ```
   (`mount` sends `/knotic/...` to Knotic and everything else to Django.)
3. Click **Reload** on the Web tab and open `https://pycat.pythonanywhere.com/knotic/`.

Updating later: `cd ~/knotic && git pull`, then **Reload**.
Errors show up in the web app's error log (link on the Web tab).

**No threads on PythonAnywhere.** Its web apps run uWSGI with threads
disabled, so anything that starts a thread hangs the whole site (including
the other app). `windsurf/wsgi.py` is therefore a plain WSGI app — no FastAPI,
no a2wsgi — and fetches the weather sources one after another. The tests
include a guard that fails if a request through it starts a thread.

Knotic serves its own files (page, images, font) — no static-file mapping is
needed. Free accounts can only reach allowlisted sites; Open-Meteo and
MET Norway are on the list.
