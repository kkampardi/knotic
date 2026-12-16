"""Knotic as a plain WSGI app — no FastAPI, no threads.

Author: PyCat

Use this on WSGI hosts that disable threads in web apps (PythonAnywhere's
uWSGI does: anything that starts a thread there hangs forever). It serves the
same JSON API and website as windsurf/main.py, minus the /docs page.
Locally you can keep using the FastAPI version (./run.sh).

Standalone:            application = windsurf.wsgi.application
Next to another site:  application = windsurf.wsgi.mount(other_wsgi_app, "/knotic")
    → /knotic/... is served by Knotic, everything else by the other app.
"""
from __future__ import annotations

import json
import mimetypes
import traceback
from pathlib import Path
from urllib.parse import parse_qs

from . import analysis, forecast, live, sources, verify

# No threads on this path: fetch the weather sources one after another.
forecast.PARALLEL_FETCH = False

STATIC_DIR = (Path(__file__).resolve().parent.parent / "static").resolve()
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("text/javascript", ".js")


def _response(start_response, status: str, body: bytes, content_type: str, extra=()):
    headers = [("Content-Type", content_type), ("Content-Length", str(len(body))), *extra]
    start_response(status, headers)
    return [body]


def _json(start_response, data, status: str = "200 OK"):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return _response(start_response, status, body, "application/json; charset=utf-8")


def _error(start_response, status: str, detail: str):
    return _json(start_response, {"detail": detail}, status)


def _query(environ) -> dict[str, str]:
    return {k: v[-1] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}


def _number(params, name, default, cast, low, high):
    """Read a numeric query parameter; raise ValueError with a clear message."""
    raw = params.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ValueError(f"'{name}' must be a number") from None
    if not low <= value <= high:
        raise ValueError(f"'{name}' must be between {low} and {high}")
    return value


def _forecast(environ, start_response, spot_id: str):
    params = _query(environ)
    try:
        days = _number(params, "days", 3, int, 1, 7)
        weight = _number(params, "weight", 75.0, float, 30, 150)
        style = params.get("style") or analysis.DEFAULT_STYLE
        if style not in analysis.STYLES:
            raise ValueError(f"'style' must be one of: {', '.join(analysis.STYLES)}")
    except ValueError as exc:
        return _error(start_response, "422 Unprocessable Entity", str(exc))

    spot = forecast.get_spot(spot_id)
    if spot is None:
        return _error(start_response, "404 Not Found", "Unknown spot")
    try:
        return _json(start_response, forecast.build_forecast(spot, days, weight, style))
    except sources.SourceError as exc:
        return _error(start_response, "502 Bad Gateway", str(exc))


def _static(start_response, path: str):
    relative = path.lstrip("/") or "index.html"
    target = (STATIC_DIR / relative).resolve()
    if target.is_dir():
        target = target / "index.html"
    # Never serve anything outside the static folder (e.g. "../windsurf/x.py").
    if STATIC_DIR not in target.parents or not target.is_file():
        return _response(start_response, "404 Not Found", b"Not found", "text/plain; charset=utf-8")
    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if content_type.startswith("text/") or content_type == "image/svg+xml":
        content_type += "; charset=utf-8"
    cache = [] if target.suffix == ".html" else [("Cache-Control", "public, max-age=3600")]
    return _response(start_response, "200 OK", target.read_bytes(), content_type, cache)


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "") or "/"
    if method not in ("GET", "HEAD"):
        return _error(start_response, "405 Method Not Allowed", "Method not allowed")
    try:
        if path == "/api/spots":
            return _json(start_response, forecast.load_spots())
        if path.startswith("/api/live/"):
            data = live.get_live(path[len("/api/live/"):].strip("/"))
            if data is None:
                return _error(start_response, "404 Not Found", "Unknown station")
            return _json(start_response, data)
        if path == "/api/stats":
            return _json(start_response, verify.list_stations())
        if path.startswith("/api/stats/"):
            try:
                data = verify.get_stats(path[len("/api/stats/"):].strip("/"))
            except sources.SourceError as exc:
                return _error(start_response, "502 Bad Gateway", str(exc))
            if data is None:
                return _error(start_response, "404 Not Found", "Unknown station")
            return _json(start_response, data)
        if path == "/api/styles":
            return _json(start_response, [{"id": k, "label": v["label"]} for k, v in analysis.STYLES.items()])
        if path.startswith("/api/forecast/"):
            return _forecast(environ, start_response, path[len("/api/forecast/"):].strip("/"))
        if path.startswith("/api/"):
            return _error(start_response, "404 Not Found", "Not found")
        return _static(start_response, path)
    except Exception:  # keep the host's worker alive and log the problem
        traceback.print_exc()
        return _error(start_response, "500 Internal Server Error", "Internal error")


def mount(fallback, prefix: str = "/knotic"):
    """WSGI dispatcher: requests under `prefix` go to Knotic, the rest to `fallback`."""
    prefix = "/" + prefix.strip("/")

    def dispatcher(environ, start_response):
        path = environ.get("PATH_INFO", "") or "/"
        if path == prefix:
            # /knotic → /knotic/ so the page's relative links (api/, img/) resolve.
            query = environ.get("QUERY_STRING")
            location = environ.get("SCRIPT_NAME", "") + prefix + "/" + (f"?{query}" if query else "")
            start_response("301 Moved Permanently", [("Location", location), ("Content-Length", "0")])
            return [b""]
        if path.startswith(prefix + "/"):
            environ = dict(environ)
            environ["SCRIPT_NAME"] = environ.get("SCRIPT_NAME", "") + prefix
            environ["PATH_INFO"] = path[len(prefix):]
            return application(environ, start_response)
        return fallback(environ, start_response)

    return dispatcher
