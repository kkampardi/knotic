"""The WSGI dispatcher used to run Knotic under /knotic next to another site."""
from wsgiref.util import setup_testing_defaults

from windsurf import wsgi


def _call(app, path, query=""):
    environ = {"PATH_INFO": path, "QUERY_STRING": query, "REQUEST_METHOD": "GET"}
    setup_testing_defaults(environ)
    environ["PATH_INFO"], environ["QUERY_STRING"] = path, query
    result = {}

    def start_response(status, headers, exc_info=None):
        result["status"], result["headers"] = status, dict(headers)

    body = b"".join(app(environ, start_response))
    return result["status"], result["headers"], body


def _other_site(environ, start_response):
    start_response("200 OK", [("Content-Type", "text/plain")])
    return [f"other:{environ['PATH_INFO']}".encode()]


APP = wsgi.mount(_other_site, "/knotic")


def test_other_paths_go_to_the_other_site():
    assert _call(APP, "/")[2] == b"other:/"
    assert _call(APP, "/about/")[2] == b"other:/about/"
    assert _call(APP, "/knotical")[2] == b"other:/knotical"     # only exact prefix


def test_prefix_without_slash_redirects():
    status, headers, _ = _call(APP, "/knotic", "x=1")
    assert status.startswith("301") and headers["Location"] == "/knotic/?x=1"


def test_knotic_page_and_api_under_prefix():
    status, headers, body = _call(APP, "/knotic/")
    assert status.startswith("200") and b"Knotic" in body
    status, _, body = _call(APP, "/knotic/api/styles")
    assert status.startswith("200") and b"freeride" in body
    assert _call(APP, "/knotic/img/icon.svg")[0].startswith("200")
