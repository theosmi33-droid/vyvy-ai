#!/usr/bin/env python3
"""Prüft, dass in den Vorspann-Dateien nur Text des Programms steht und nie etwas aus einem Gespräch.

    python tools/service/vorspann_pruefen.py <Ordner> [--server-url http://127.0.0.1:8080] [--pack qwen3.5-9b]

Der Ordner ist der für die Kopien auf der Platte (VYVY_VORSPANN_ORDNER, im Container /cache) oder der Slot-Ordner des Modellservers. Eine Suche nach einem Kennwort genügt dort nicht: Die Datei enthält den Text als
Token-Nummern. Deshalb liest dieses Programm die Nummern, lässt sie vom laufenden Modellserver in Text zurückverwandeln und vergleicht Zeichen für Zeichen mit dem, was der Dienst ohne jede Angabe zur Person senden
würde: Systemtext eines Tages, Werkzeugliste, „Hallo“. Mehr als das eine Token, das beim Vorrechnen entsteht, darf nicht dabeistehen. Die Zahlen hinter den Token (der Rechenzustand) sind aus ihnen gerechnet und
werden nicht gedeutet; dass die Datei seit dem Schreiben unverändert ist, zeigt der Beleg (SHA-256).

Kein Slot wird angefasst, und die Ausgabe nennt nie Inhalte. Exit 0: alles in Ordnung, 1: mindestens eine Datei beanstandet, 2: keine Datei gefunden (kein Nachweis).
Aufbau der Datei nach llama.cpp (Stand core/live_start.json): „ggsq“, Version, Anzahl, Token; darin seit Version 1 der Verpackung: -1, Version, Anzahl, Token, Zahl der Bilder."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import struct
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from vyvy_core import dienst as D  # noqa: E402
from vyvy_core import model_pack, vorspann  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402

NAME = re.compile(r"vorspann-([0-9a-f]{16})-([0-9a-f]{16})(-[0-9a-f]{16})?\.(?:bin|platte)")
KOPF = 0x67677371
VERSUCHE, PAUSE_S = 6, 5.0  # so lange darf der Dienst an einer Kopie noch schreiben (Vorrechnen für die nächsten Tage läuft nebenher)


class Beanstandet(Exception):
    pass


class Unfertig(Beanstandet):
    """Könnte eine Kopie sein, die der Dienst gerade schreibt: noch einmal nachsehen."""


def token(pfad: Path) -> list[int]:
    with pfad.open("rb") as f:
        kopf = f.read(12)
        if len(kopf) < 12 or (z := struct.unpack("<III", kopf))[0] != KOPF or z[2] * 4 > pfad.stat().st_size - 12:
            raise Beanstandet("kein Zustand des Modellservers")
        roh = list(struct.unpack(f"<{z[2]}i", f.read(4 * z[2])))
    if not roh or roh[0] != -1:
        return roh
    if len(roh) < 4 or roh[1] != 1 or len(roh) < 4 + roh[2]:
        raise Beanstandet("unbekannte Verpackung der Token")
    if len(roh) != 4 + roh[2] or roh[3 + roh[2]] != 0:
        raise Beanstandet("enthält ein Bild oder einen Ton")
    return roh[3:-1]


def frage_server(url: str, pfad: str, doc: dict) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url + pfad, data=json.dumps(doc).encode(), headers={"Content-Type": "application/json"}), timeout=60) as r:
        return json.loads(r.read())


def anfang(url: str, pack: str, nativ: bool, daten: Path):
    """`f(tag)`: was der Dienst an diesem Tag ohne Angaben zur Person sendet (Dienst._neutraler_anfang), ohne dass ein Slot belegt wird."""
    dienst = D.Dienst(LlamaServer.for_pack(model_pack.load()[pack], url, timeout=60), daten, nativ=nativ, vorrechnen=False)
    dienst.beendet.set()
    return dienst._neutraler_anfang


def pruefe(pfad: Path, url: str, neutral, kwargs: dict) -> str:
    """Ein Satz über die geprüfte Datei; Beanstandet mit dem Grund, nie mit Inhalten."""
    if pfad.name.endswith(".teil"):
        raise Unfertig("unfertige Kopie")
    m = NAME.fullmatch(pfad.name)
    if m is None:
        raise Beanstandet("der Name gehört nicht zu einem Vorspann")
    if m[3]:
        try:
            beleg = json.loads(pfad.with_suffix(".json").read_text(encoding="utf-8"))
            with pfad.open("rb") as f:
                if (beleg["bytes"], beleg["sha256"]) != (pfad.stat().st_size, hashlib.file_digest(f, "sha256").hexdigest()):
                    raise Beanstandet("der Beleg passt nicht zur Datei")
        except (OSError, ValueError, KeyError):
            raise Unfertig("der Beleg fehlt oder ist unlesbar") from None
    ids = token(pfad)
    heute = D.heute()
    treffer = [(tag, system, verzeichnis) for tag in (heute + dt.timedelta(days=n) for n in range(-1, 5)) for system, verzeichnis in neutral(tag) if vorspann._hash(system) == m[1]]
    if not treffer:
        raise Beanstandet("der Systemtext gehört zu keinem der Tage von gestern bis in vier Tagen")
    tag, system, verzeichnis = treffer[0]
    text = frage_server(url, "/detokenize", {"tokens": ids})["content"]
    tools = [t for t in verzeichnis if f'"name": "{t["function"]["name"]}"' in text]
    if vorspann._hash(tools) != m[2]:
        raise Beanstandet("die Werkzeugliste weicht vom Namen der Datei ab")
    soll = frage_server(url, "/apply-template", {"messages": [{"role": "system", "content": system}, vorspann.NEUTRALE_FRAGE], **({"tools": tools} if tools else {}), "chat_template_kwargs": kwargs})["prompt"]
    if text != soll and frage_server(url, "/detokenize", {"tokens": ids[:-1]})["content"] != soll:
        raise Beanstandet("der Text weicht vom Programmtext ab")
    return f"nur Programmtext, {len(ids)} Token, für den {tag:%d.%m.%Y}, Werkzeuge: {', '.join(t['function']['name'] for t in tools) or 'keine'}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ordner", type=Path)
    ap.add_argument("--server-url", default="http://127.0.0.1:8080", help="der laufende Modellserver auf diesem Rechner")
    ap.add_argument("--pack", default="qwen3.5-9b", help="Name des Modellpakets (core/model_packs.json); beide Qwen-Pakete haben dieselbe Vorlage")
    ap.add_argument("--json-schritt", action="store_true", help="der Dienst läuft mit VYVY_NATIV=0")
    a = ap.parse_args(argv)
    def bestand() -> list[Path]:
        return sorted(p for p in a.ordner.iterdir() if ".json" not in p.name and p.is_file())

    dateien = bestand()
    if not dateien:
        print(f"In {a.ordner} liegt keine Datei: kein Nachweis.")
        return 2
    with tempfile.TemporaryDirectory() as leer:
        neutral = anfang(a.server_url, a.pack, not a.json_schritt, Path(leer))
        kwargs, gut, offen = dict(model_pack.load()[a.pack].template_kwargs), {}, {}
        for versuch in range(VERSUCHE):
            offen = {}
            for p in (dateien := bestand()):
                if p not in gut:
                    try:
                        gut[p] = pruefe(p, a.server_url, neutral, kwargs)
                    except Beanstandet as e:
                        offen[p] = e
                    except FileNotFoundError:  # inzwischen umbenannt oder abgelöst: der nächste Blick zeigt, was daraus wurde
                        offen[p] = Unfertig("verschwand beim Lesen")
            if not any(isinstance(e, Unfertig) for e in offen.values()) or versuch == VERSUCHE - 1:
                break
            time.sleep(PAUSE_S)
        for p in dateien:
            print(f"{p.name}: {gut[p]}" if p in gut else f"{p.name}: BEANSTANDET, {offen[p]}")
        schlecht = len(offen)
    print(f"{len(dateien)} {'Datei' if len(dateien) == 1 else 'Dateien'} geprüft, {schlecht} beanstandet")
    return 1 if schlecht else 0


if __name__ == "__main__":
    raise SystemExit(main())
