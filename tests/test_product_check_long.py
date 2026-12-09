"""tools/product_check.py, langer Kontext: der Prompt hat die verlangte Länge nach dem Zähler des Servers, die eingefügte Angabe steht in der Mitte, und der Text enthält nichts außer allgemeinem Bürotext."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import product_check as pc  # noqa: E402


class Tokenizer(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        data = json.dumps({"tokens": list(range(int(len(body["content"].split()) * 1.6)))}).encode()  # about 1.6 tokens per word
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def test_the_long_prompt_has_the_requested_length_and_the_fact_in_the_middle():
    srv = HTTPServer(("127.0.0.1", 0), Tokenizer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        for target in (2000, 7500):
            text, n = pc.build_long_prompt(url, target)
            assert 0.85 * target <= n <= target, (target, n)
            assert text.count(pc.NEEDLE) == 1
            pos = text.index(pc.NEEDLE) / len(text)
            assert 0.35 < pos < 0.65, pos
    finally:
        srv.shutdown()


def test_the_planted_fact_is_not_in_the_generic_paragraphs():
    assert not any(pc.NEEDLE in p for p in pc._PARAGRAPHS)
