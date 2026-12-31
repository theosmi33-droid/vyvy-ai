"""Pfadgrenze für Sitzungen und Helfer in diesem Repository (PreToolUse-Hook, eingetragen in .claude/settings.json).

Gesperrt sind Ordner und Dateien, die eine Entwicklungssitzung nie lesen darf (versiegelte und blinde Prüfsätze, fremde Praxisunterlagen), und die Verläufe und Zwischenablagen anderer Sitzungen.
Der gemeinsame Notizordner einer Sitzungsgruppe bleibt nutzbar.

Grenze der Prüfung: Sie liest die Pfade und Befehlszeilen der Werkzeugaufrufe. Sie ist kein Betriebssystem-Schutz: Ein Programm, das einen gesperrten Pfad erst zur Laufzeit zusammensetzt, sieht sie nicht.
Sie wirkt nur dort, wo diese Dateien ausgecheckt sind.

Ende 0: erlaubt. Ende 2: gesperrt (Claude Code bricht den Aufruf ab und zeigt die Meldung)."""
from __future__ import annotations

import json
import re
import sys

_ENDE = r"(?![\w-])"
GESPERRT = (
    ("versiegelter Prüfsatz", re.compile(r"(?i)(?:/[\w.-]*versiegelt|versiegelt[\w.-]*(?:/|\.(?:jsonl?|txt|md|zip|tar|gz)" + _ENDE + "))")),
    ("versiegelter Prüfsatz", re.compile(r"(?i)acceptance/sealed" + _ENDE)),
    ("fremde Praxisunterlagen", re.compile(r"(?i)praxistest-unterlagen" + _ENDE)),
    ("blinde Probe", re.compile(r"(?i)(?<![\w-])probe8" + _ENDE)),
    ("blinde Probe", re.compile(r"(?i)alltagsprobe6\.json")),
    ("blinder Prüfsatz", re.compile(r"(?i)pii_[\w*?]*blind\.json")),
)
_SITZUNGSORTE = re.compile(r"(?:\.claude/projects|/claude-\d+)/[^\s'\"]*")
_KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# je Werkzeug die Felder, die Pfade oder Befehle tragen; der Suchtext von Grep ist Inhalt und kein Pfad
FELDER = {"Bash": ("command",), "Read": ("file_path",), "Edit": ("file_path",), "Write": ("file_path",), "NotebookEdit": ("notebook_path",), "Grep": ("path", "glob"), "Glob": ("path", "pattern")}


def pruefe(werkzeug: str, eingabe: dict, sitzung: str = "") -> str:
    """Leer, wenn der Aufruf erlaubt ist, sonst der Grund der Sperre."""
    for feld in FELDER.get(werkzeug, ()):
        wert = str(eingabe.get(feld) or "")
        for grund, muster in GESPERRT:
            if muster.search(wert):
                return grund
        for ort in _SITZUNGSORTE.findall(wert):
            if any(k != sitzung for k in _KENNUNG.findall(ort)):
                return "Verlauf oder Zwischenablage einer anderen Sitzung"
            if ".claude/projects" in ort and ort.endswith(".jsonl") and sitzung not in ort:
                return "Verlauf einer anderen Sitzung"
    return ""


def main() -> int:
    try:
        d = json.load(sys.stdin)
        grund = pruefe(str(d["tool_name"]), dict(d.get("tool_input") or {}), str(d.get("session_id") or ""))
    except (ValueError, KeyError, TypeError):
        grund = "Aufruf nicht lesbar"
    if not grund:
        return 0
    print(f"Pfadgrenze (tools/pfadgrenze.py): gesperrt, {grund}. Nicht auf anderem Weg lesen; wenn die Aufgabe das braucht, dem Eigentümer sagen.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
