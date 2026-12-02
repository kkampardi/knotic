"""Run Knotic as a WSGI app, optionally under a URL prefix next to another site.

Author: PyCat

Knotic is a FastAPI (ASGI) app; a2wsgi lets it run on WSGI hosts such as a
classic PythonAnywhere web app.

Standalone:            application = windsurf.wsgi.application
Next to another site:  application = windsurf.wsgi.mount(other_wsgi_app, "/knotic")
    → /knotic/... is served by Knotic, everything else by the other app.
"""
from a2wsgi import ASGIMiddleware

from .main import app as asgi_app

application = ASGIMiddleware(asgi_app)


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
