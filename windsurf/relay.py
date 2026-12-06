"""Open-Meteo relay: fetch the forecast for every spot and save it as JSON files.

Author: PyCat

Run every hour by the GitHub Action in .github/workflows/relay.yml, which
publishes the files on the repo's "data" branch. Hosts that Open-Meteo
refuses (429 on shared IPs, e.g. PythonAnywhere) read them from there
(see sources.open_meteo_from_relay).

    python -m windsurf.relay OUTPUT_DIR

Spots that fail keep their previous file. Exits with an error only if every
spot failed.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import forecast, sources

RETRY_SECONDS = 5


def run(out_dir: Path) -> int:
    folder = out_dir / "open-meteo"
    folder.mkdir(parents=True, exist_ok=True)
    ok = 0
    spots = forecast.load_spots()
    for spot in spots:
        params = sources.open_meteo_params(spot["lat"], spot["lon"], sources.RELAY_DAYS)
        data = None
        for attempt in (1, 2):  # one retry for short network hiccups
            try:
                data = sources._get_json("https://api.open-meteo.com/v1/forecast", params)
                sources.parse_open_meteo_weather(data)  # make sure it is usable
                break
            except (sources.SourceError, KeyError, TypeError) as exc:
                data = None
                print(f"{spot['id']}: attempt {attempt} failed: {exc}")
                if attempt == 1:
                    time.sleep(RETRY_SECONDS)
        if data is None:
            continue
        saved = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "spot": spot["id"], "data": data}
        (folder / sources.relay_file_name(spot["lat"], spot["lon"])).write_text(
            json.dumps(saved, separators=(",", ":")), encoding="utf-8")
        ok += 1
        print(f"{spot['id']}: ok")
    print(f"{ok}/{len(spots)} spots saved")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1] if len(sys.argv) > 1 else "relay-out")))
