"""Der einmalige Versuch zum Nachdenken: Der Schalter wirkt nur im eigenen Prozess, nur bei freien Antworten, und beide Arme gehen durch den echten Dienst."""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_vyvy_dienst import modell, rufe, sitzung  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "kaggle"), str(ROOT / "tools")]
import denkmodus as DM  # noqa: E402

from vyvy_core.llm import LlamaServer  # noqa: E402


@pytest.mark.parametrize("name", ["A", "B"])
def test_der_arm_laeuft_durch_den_echten_dienst(modell, tmp_path, name):  # noqa: F811
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, str(ROOT / "tools/kaggle/denkmodus.py"), "--dienst", name, "--zaehler", str(tmp_path / "z.jsonl"), "--", "--server-url", modell.url, "--port", str(port), "--pack", "qwen3.5-9b", "--frist", "60", "--daten", str(tmp_path / "d"), "--nativ"],
                         cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        DM.warte(f"http://127.0.0.1:{port}/health", p, 60)
        url = f"http://127.0.0.1:{port}"
        assert rufe(url, "/v1/antwort", "POST", {"frage": "Schreib bitte eine Einladung zum Sommerfest."}, {"X-Vyvy-Sitzung": sitzung(url)})[0] == 200
    finally:
        p.terminate()
        p.wait(timeout=30)
    frei = [b for b in modell.bodies if "response_format" not in b and "grammar" not in b]
    assert frei and all(b["chat_template_kwargs"]["enable_thinking"] is (name == "B") for b in frei)
    assert all((b["max_tokens"] > DM.BUDGET) is (name == "B") for b in frei)
    assert len((tmp_path / "z.jsonl").read_text().splitlines()) == len(modell.bodies)


def test_schritte_mit_fester_form_denken_nicht_nach(monkeypatch, tmp_path):
    gesehen = []
    monkeypatch.setattr(LlamaServer, "complete", lambda self, m, **kw: gesehen.append((dict(self.template_kwargs), kw)) or __import__("vyvy_core.llm", fromlist=["Completion"]).Completion("x", 3))
    DM.denke_nach(100, tmp_path / "z")
    s = LlamaServer()
    s.complete([], schema={"type": "object"}, max_tokens=50)
    s.complete([], grammar="root ::= x", max_tokens=50)
    s.complete([], max_tokens=1)
    s.complete([], max_tokens=50)
    assert [(k["enable_thinking"], kw["max_tokens"]) for k, kw in gesehen] == [(False, 50), (False, 50), (False, 1), (True, 150)] and s.template_kwargs == {"enable_thinking": False}


def test_der_serverbefehl_behaelt_die_pflicht_flags(tmp_path):
    from vyvy_core.slot_broker import flags_missing

    plan = json.loads((ROOT / "research/gpu_messtag_plan.json").read_text(encoding="utf-8"))
    a, b = (DM.server_befehl(plan, "llama-server", tmp_path / "m.gguf", 8080, n) for n in (0, 1500))
    assert not flags_missing(a) and not flags_missing(b)
    assert a[a.index("--reasoning") + 1] == "off" and b[b.index("--reasoning") + 1 : b.index("--reasoning") + 4] == ["on", "--reasoning-budget", "1500"] and "--reasoning-budget" not in a


def test_das_ergebnis_nennt_jede_antwort_mit_ihrem_arm(tmp_path):
    for name in DM.ARME:
        (tmp_path / name).mkdir()
        (tmp_path / name / "schritte.jsonl").write_text(json.dumps({"token": 200, "gedacht": 5 if name == "B" else 0, "ende": "stop"}) + "\n")
        (tmp_path / name / "bueroalltag-60-1.json").write_text(json.dumps([{"id": "r1", "gut": True, "sekunden": 1.0, "status": "answered", "text": "Grüße"}]))
    z = DM.ergebnis(tmp_path).splitlines()
    assert json.loads(z[0])["token_je_antwort"] == 200 and json.loads(z[2])["schritte_mit_nachdenken"] == 1 and z[1].startswith("ANTWORT ") and "Grüße" in z[3]
