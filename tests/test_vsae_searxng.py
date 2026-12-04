"""SearxngProvider against a real local HTTP server that speaks the SearXNG JSON format; the gateway in front of it is the real one."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.search.gateway import Search  # noqa: E402
from vsae.search.searxng import SearchError, SearxngProvider  # noqa: E402

RESULTS = {"results": [
    {"url": "https://www.gesetze-im-internet.de/ustg_1980/__12.html#abs1", "title": "<b>UStG</b> § 12", "content": "Steuersätze\x00 <i>7 %</i>",
     "publishedDate": "2025-01-02T00:00:00", "engines": ["duckduckgo", "brave"]},
    {"url": "javascript:alert(1)", "title": "x", "content": "x"},
    {"url": "file:///etc/passwd", "title": "x", "content": "x"},
    {"url": "https://example.ch/seite", "title": "Beispiel", "content": "Text", "engine": "bing"},
    "not an object",
]}


class Handler(BaseHTTPRequestHandler):
    seen: list[dict] = []
    mode = "ok"

    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        parts = urlsplit(self.path)
        Handler.seen.append({"path": parts.path, "query": parse_qs(parts.query), "headers": dict(self.headers)})
        if Handler.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/elsewhere")
            self.end_headers()
            return
        body = {"ok": json.dumps(RESULTS), "html": "<html>", "huge": json.dumps({"results": [], "pad": "x" * 3_000_000}), "broken": "{not json"}.get(Handler.mode, "")
        self.send_response(500 if Handler.mode == "error" else 200)
        self.send_header("Content-Type", "text/html" if Handler.mode == "html" else "application/json")
        self.end_headers()
        self.wfile.write(body.encode())


@pytest.fixture
def server():
    Handler.seen, Handler.mode = [], "ok"
    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_results_carry_source_date_domain_engines_and_are_cleaned(server):
    res = SearxngProvider(server).search("Umsatzsteuer Satz", country="DE", language="de", limit=8)
    assert [r.url for r in res] == ["https://www.gesetze-im-internet.de/ustg_1980/__12.html", "https://example.ch/seite"]
    first = res[0]
    assert first.title == "UStG § 12" and first.snippet == "Steuersätze 7 %" and first.published == "2025-01-02"
    assert first.domain == "www.gesetze-im-internet.de" and first.engines == ("duckduckgo", "brave") and first.retrieved.endswith("Z")
    assert res[1].country_hint == "CH" and res[1].engines == ("bing",) and res[1].origin == "untrusted_content"


def test_exactly_the_query_language_and_format_are_sent(server):
    SearxngProvider(server).search("Mehrwertsteuer", country="AT", language="de", limit=3)
    sent = Handler.seen[0]
    assert sent["path"] == "/search" and sent["query"]["q"] == ["Mehrwertsteuer"] and sent["query"]["format"] == ["json"] and sent["query"]["language"] == ["de-AT"]
    assert "Cookie" not in sent["headers"] and "Referer" not in sent["headers"] and "Authorization" not in sent["headers"]


def test_the_gateway_stops_a_query_with_an_iban_before_any_request(server):
    search = Search(SearxngProvider(server))
    screening, results = search.run("Überweisung an DE89 3704 0044 0532 0130 00 prüfen")
    assert not screening.allowed and results == [] and Handler.seen == []
    screening, results = search.run("Umsatzsteuer Regelsatz Deutschland")
    assert screening.allowed and results and results[0].url.startswith("https://www.gesetze-im-internet.de")  # the official source is ranked first


@pytest.mark.parametrize("mode,message", [("redirect", "answered 302"), ("error", "answered 500"), ("html", "JSON"), ("huge", "larger"), ("broken", "not valid JSON")])
def test_bad_answers_are_errors_not_results(server, mode, message):
    Handler.mode = mode
    with pytest.raises(SearchError, match=message):
        SearxngProvider(server).search("x", country="DE", language="de", limit=3)


def test_unreachable_instance_is_an_error():
    with pytest.raises(SearchError, match="not reachable"):
        SearxngProvider("http://127.0.0.1:1", timeout=1).search("x", country="DE", language="de", limit=3)


@pytest.mark.parametrize("url", ["ftp://host/", "http://example.com", "https://user:pw@host/", "https://192.168.0.5", "http://192.168.0.5", "not a url"])
def test_unsafe_addresses_are_refused(url):
    with pytest.raises(ValueError):
        SearxngProvider(url)


def test_a_private_office_address_works_only_when_allowed():
    SearxngProvider("http://192.168.0.5:8080", allow_private=True)
    SearxngProvider("https://suche.buero.lan", allow_private=True)
    SearxngProvider("https://search.example.org")
