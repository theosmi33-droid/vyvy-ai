import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import needle as nd  # noqa: E402


def test_records_are_alike_but_exactly_checkable():
    recs = nd.records(50)
    assert len(recs) == 50 and recs == nd.records(50)  # deterministic
    text = nd.render(recs)
    assert text.count("Akte ") == 50 and recs[6]["betrag"] in text and len({r["frist"] for r in recs}) > 10


def test_judgement_is_strict_on_amount_and_deadline_text():
    rec = {"betrag": "1.234,56", "frist": "05.03.2027"}
    assert nd.judge("Betrag 1.234,56 Euro, Frist 05.03.2027", rec) == {"betrag": True, "frist": True}
    assert nd.judge("Betrag 1234,56, Frist 5.3.2027", rec) == {"betrag": False, "frist": False}


def test_run_against_a_fake_server_that_answers_from_the_list():
    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/tokenize":
                out = json.dumps({"tokens": list(range(len(body["content"]) // 4))}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)
                return
            user = body["messages"][-1]["content"]
            import re

            m = re.search(r"Akte (\d+)\?$", user)
            text = ""
            if m:
                line = next(ln for ln in user.splitlines() if ln.startswith(f"Akte {m.group(1)}:"))
                text = line
            out = json.dumps({"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": len(user) // 4}, "timings": {}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows = nd.run(f"http://127.0.0.1:{srv.server_port}", [2000], 3)
    srv.shutdown()
    assert rows[0]["recall"] == 1.0 and rows[0]["asked"] == 3 and 0.85 <= rows[0]["prompt_tokens"] / 2000 <= 1.15
