"""tools/live/igpu_messen.py: Serverzeile wie im Betrieb, Ablauf gegen einen Ersatzserver, Prüfsumme des Programms."""

from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools" / "live")]
import igpu_messen as I  # noqa: E402
import live  # noqa: E402

ERSATZ = """#!{python}
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
if "--list-devices" in sys.argv:
    print("Available devices:")
    print("  Vulkan0: Intel(R) Iris(R) Xe Graphics (8000 MiB, 7000 MiB free)" if {grafik} else "  (none)")
    sys.exit(0)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def ja(self, doc):
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(doc).encode())
    def do_GET(self): self.ja({{}})
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.ja({{"choices": [{{"message": {{"content": "ja"}}, "finish_reason": "stop"}}], "timings": {{"prompt_n": 10, "prompt_ms": 1000.0, "predicted_n": 4, "predicted_ms": 2000.0}}}})
HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""


def test_serverzeile_wie_im_betrieb(monkeypatch):
    for name in ("VYVY_REPACK", "VYVY_VORGRIFF", "VYVY_LADEN"):
        monkeypatch.delenv(name, raising=False)
    betrieb = live.server_befehl("s", "m", True, 4)
    mess = I.befehl("s", "m", 4, betrieb[betrieb.index("--slot-save-path") + 1], [])
    mess[mess.index("--port") + 1] = betrieb[betrieb.index("--port") + 1]
    assert mess == betrieb


@pytest.mark.skipif(sys.platform == "win32", reason="Ersatzserver als Skript mit Shebang")
@pytest.mark.parametrize("grafik", [True, False])
def test_ablauf_mit_und_ohne_grafikgeraet(tmp_path, monkeypatch, grafik):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(I, "PORT", s.getsockname()[1])
    server = tmp_path / "llama-server"
    server.write_text(ERSATZ.format(python=sys.executable, grafik=grafik), encoding="utf-8")
    server.chmod(0o755)
    text = I.messen(str(server), "m.gguf", tmp_path / "aus", 2, openvino=str(server) if grafik else None)
    erwartet = list(I.STUFEN) if grafik else ["prozessor"]
    assert sorted(p.stem for p in (tmp_path / "aus").glob("*.json")) == sorted(erwartet)
    assert ("Iris" in text) is grafik and ("Keine Grafik" in text) is not grafik
    assert len(json.loads((tmp_path / "aus" / "prozessor.json").read_text(encoding="utf-8"))["anfragen"]) == 6


def test_falsches_archiv_wird_nicht_entpackt(tmp_path):
    archiv = tmp_path / "a.zip"
    archiv.write_bytes(b"kein zip")
    with pytest.raises(SystemExit):
        I.programm_holen({"datei": "a.zip", "url": "", "bytes": 8, "sha256": "0" * 64}, tmp_path)
    assert not archiv.exists()
