"""Die Pfadgrenze für Sitzungen und Helfer (tools/pfadgrenze.py, .claude/settings.json). Die gesperrten Namen stehen hier nur als Text; keine dieser Dateien wird geöffnet."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parents[1]
SKRIPT = WURZEL / "tools" / "pfadgrenze.py"
EIGEN = "11111111-2222-3333-4444-555555555555"
FREMD = "99999999-8888-7777-6666-555555555555"


def _lauf(werkzeug, eingabe):
    roh = json.dumps({"session_id": EIGEN, "tool_name": werkzeug, "tool_input": eingabe})
    return subprocess.run([sys.executable, "-I", str(SKRIPT)], input=roh, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("werkzeug, eingabe", [
    ("Read", {"file_path": "/x/praxistest-unterlagen/brief.pdf"}),
    ("Read", {"file_path": "/x/research/acceptance/dateifragen/versiegelt.json"}),
    ("Read", {"file_path": "/x/research/acceptance/sealed/satz.json"}),
    ("Bash", {"command": "ls ~/ablage/versiegelt-t4"}),
    ("Bash", {"command": "cat probe8/aufgabe.txt"}),
    ("Bash", {"command": "cp tests/daten/alltagsprobe6.json /tmp/"}),
    ("Bash", {"command": "head tests/daten/pii_einordnung_blind.json"}),
    ("Grep", {"pattern": "x", "path": "/x/praxistest-unterlagen"}),
    ("Glob", {"pattern": "**/probe8/*"}),
    ("Read", {"file_path": f"/home/x/.claude/projects/-p/{FREMD}.jsonl"}),
    ("Bash", {"command": f"cat /private/tmp/claude-501/-p/{FREMD}/scratchpad/notiz.txt"}),
])
def test_gesperrt(werkzeug, eingabe):
    r = _lauf(werkzeug, eingabe)
    assert r.returncode == 2, eingabe
    assert "Pfadgrenze" in r.stderr


@pytest.mark.parametrize("werkzeug, eingabe", [
    ("Read", {"file_path": "/x/research/DECISIONS.md"}),
    ("Bash", {"command": "grep -n versiegelt research/DECISIONS.md"}),
    ("Grep", {"pattern": "praxistest-unterlagen", "path": "/x/tools"}),
    ("Bash", {"command": "python -m pytest tests/test_freigabe.py"}),
    ("Read", {"file_path": f"/home/x/.claude/projects/-p/{EIGEN}/tool-results/a.txt"}),
    ("Read", {"file_path": "/home/x/Library/Application Support/Claude/side-session-notes/local_abc/notiz.md"}),
    ("Bash", {"command": "git log --oneline -3"}),
])
def test_erlaubt(werkzeug, eingabe):
    assert _lauf(werkzeug, eingabe).returncode == 0, eingabe


def test_unlesbarer_aufruf_ist_gesperrt():
    r = subprocess.run([sys.executable, "-I", str(SKRIPT)], input="kein json", capture_output=True, text=True, timeout=30)
    assert r.returncode == 2


def test_hook_und_sperrregeln_sind_eingetragen():
    s = json.loads((WURZEL / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hook = s["hooks"]["PreToolUse"][0]
    for werkzeug in ("Bash", "Read", "Grep", "Glob", "Edit", "Write"):
        assert werkzeug in hook["matcher"].split("|")
    assert "tools/pfadgrenze.py" in hook["hooks"][0]["command"]
    regeln = " ".join(s["permissions"]["deny"])
    for name in ("praxistest-unterlagen", "versiegelt", "acceptance/sealed", "probe8", "alltagsprobe6.json", "pii_"):
        assert name in regeln
    assert set(s["permissions"]) == {"deny"}, "diese Datei sperrt nur, sie erlaubt nichts"
