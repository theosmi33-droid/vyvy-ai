"""serve_and_run.py mit zweitem Server (Router-Modell): beide starten, beide gesund, Speicher beider wird gemeldet, beide werden beendet."""

import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import serve_and_run as sr  # noqa: E402
from tests.ersatzprogramm import nur_eigene_person  # noqa: E402

FAKE = textwrap.dedent("""
    import http.server, sys
    port = int(sys.argv[sys.argv.index("--port") + 1])
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def log_message(self, *a): pass
    http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
""")


def test_two_servers_start_are_healthy_and_end(tmp_path, capsys):
    script = tmp_path / "fake.py"
    script.write_text(FAKE, encoding="utf-8")
    probe = tmp_path / "probe.py"
    probe.write_text("import sys, urllib.request\nfor p in sys.argv[1:]:\n    urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=3)\n", encoding="utf-8")
    rc = sr.main(["--server", sys.executable, "--port", "18941", "--route-port", "18942", "--route-args", script.as_posix(), "--log", str(tmp_path / "s.log"), "--wait", "20", "--", str(script), "--", sys.executable, str(probe), "18941", "18942"])
    assert rc == 0
    assert "writing" in capsys.readouterr().out
    assert not sr.healthy(18941, 1) and not sr.healthy(18942, 1)  # both are gone


def test_the_directory_of_the_slot_save_path_is_created_because_the_runtime_refuses_to_start_without_it(tmp_path, monkeypatch):
    import os

    monkeypatch.chdir(tmp_path)
    script = tmp_path / "fake.py"
    script.write_text(FAKE, encoding="utf-8")
    rc = sr.main(["--server", sys.executable, "--port", "18951", "--log", str(tmp_path / "s.log"), "--wait", "20", "--", str(script), "--slot-save-path", "slots", "--", sys.executable, "-c", "pass"])
    assert rc == 0 and os.path.isdir(tmp_path / "slots") and nur_eigene_person(tmp_path / "slots")
