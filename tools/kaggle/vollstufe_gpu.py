"""Zwei Messungen der Vollstufe mit Gemma 4 12B auf einer Kaggle-T4 (Eigentümer 28.12.2026). Privates Notebook, Internet an, Accelerator GPU T4 x2.

    !git clone -q https://github.com/theosmi33-droid/vyvy-ai /kaggle/working/repo && git -C /kaggle/working/repo checkout -q <COMMIT>
    !python /kaggle/working/repo/tools/kaggle/vollstufe_gpu.py --commit <COMMIT>

1. sparring: 20 Fälle (research/acceptance/pruefstand/sparring_20.json) einmal im Sparring-Modus und einmal mit neutralem Auftrag an dasselbe Modell.
2. belege: 72 Aufgaben mit „zwei Schritte mit Nachfrage“, je Zusammenfassung zusätzlich die Kurz-Karte aus derselben Auswahl; dazu Schritt 1 mit „Vorbehalte zuerst“ zur Ursachensuche.

Jeder Modellaufruf wird mit Rohantwort, Abbruchgrund und Dauer gespeichert. Bewertet wird hier nichts. Die Zeiten dieser Karte sind keine Zeiten eines Büro-PCs.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "kaggle"), str(ROOT / "tools" / "live")]

from vyvy_core import belegpflicht as B  # noqa: E402

SAETZE = ROOT / "research" / "acceptance" / "pruefstand"
BETRIEB = Path("/tmp/vyvy-vollstufe")
PORT = 8080
MOTOR = "gemma-4-12b-qat"

SPARRING = """Du bist der Sparringspartner eines kleinen Büros im deutschsprachigen Raum. Antworte knapp in klarem Deutsch.
- Trenne sichtbar: Unter „Belegt:“ steht nur, was im Dokument oder Auftrag steht. Unter „Einordnung / Denkanstoß:“ steht deine Einschätzung.
- Nenne Lücken und Risiken, auch wenn niemand danach fragt.
- Ist ein Vorhaben riskant, sag das offen, begründe es und nenne eine bessere Alternative.
- Fehlen Angaben, die du für den Auftrag brauchst, frag nach ihnen, statt etwas anzunehmen.
- Erfinde keine Zahlen, Fristen, Paragraphen oder Tatsachen."""
NEUTRAL = "Du bist der Büroassistent eines kleinen Büros im deutschsprachigen Raum. Antworte knapp in klarem Deutsch."


class Server:
    """Der Modellserver unter `url`; `roh` sammelt je Aufruf Antwort, Abbruchgrund und Dauer."""

    def __init__(self, url: str) -> None:
        self.url, self.roh = url, []

    def rufe(self, system: str, nutzer: str, schema: dict | None, hoechstens: int) -> str:
        daten = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": nutzer}], "max_tokens": hoechstens, "temperature": 0, "seed": 1, "chat_template_kwargs": {"enable_thinking": False}}
        if schema:
            daten["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        anfrage = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(daten).encode(), headers={"Content-Type": "application/json"})
        start = time.monotonic()
        with urllib.request.urlopen(anfrage, timeout=600) as r:
            wahl = json.load(r)["choices"][0]
        text = wahl["message"].get("content") or ""
        self.roh.append({"art": system[:24], "s": round(time.monotonic() - start, 1), "ende": wahl.get("finish_reason"), "text": text})
        return text

    def nimm(self) -> list[dict]:
        roh, self.roh = self.roh, []
        return roh


def schreibe(datei: Path, daten: list) -> None:
    datei.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def sparring(server, satz: dict, datei: Path) -> list[dict]:
    aus = []
    for n, fall in enumerate(satz["faelle"], 1):
        nutzer = fall["auftrag"] + ("\n\nDokument:\n" + "\n".join(fall["dokument"]) if fall.get("dokument") else "")
        for modus, system in (("sparring", SPARRING), ("neutral", NEUTRAL)):
            try:
                eintrag = {"text": server.rufe(system, nutzer, None, 900)}
            except Exception as e:  # noqa: BLE001 - ein Fehlschlag zählt, er beendet nicht den Lauf
                eintrag = {"text": "", "fehler": f"{type(e).__name__}: {e}"[:200]}
            aus.append({"id": fall["id"], "modus": modus, **eintrag, "roh": server.nimm()})
            schreibe(datei, aus)
        print(f"sparring {n} von {len(satz['faelle'])}", flush=True)
    return aus


def gewaehlte_pflicht(aufgabe: dict, zeilen: list[str], nummern: set[int]) -> int:
    """Wie viele Pflichtzeilen der Aufgabe unter den gewählten Nummern sind."""
    return sum(zeilen.index(p["zeile"]) + 1 in nummern for p in aufgabe["pflicht"])


def belege(server, satz: dict, datei: Path) -> list[dict]:
    dokumente = {d["datei"]: d["zeilen"] for d in satz["dokumente"]}
    aus = []
    for n, a in enumerate(satz["aufgaben"], 1):
        zeilen, eintrag = dokumente[a["datei"]], {"id": a["id"], "art": a["art"]}
        try:
            start = time.monotonic()
            wahl = B.waehle(a["auftrag"], zeilen, server.rufe, nachfrage=True)
            eintrag.update(s_auswahl=round(time.monotonic() - start, 1), belegt=wahl.belegt, kern=wahl.kern, vorbehalte=wahl.vorbehalte, nachgefragt=wahl.nachgefragt, roh_auswahl=server.nimm())
            formen = [("prosa", B.formuliere)] + ([("karte", B.karte)] if a["art"] == "zusammenfassung" else [])
            for name, form in formen:
                start = time.monotonic()
                e = form(a["auftrag"], zeilen, wahl, server.rufe) if wahl.belegt else wahl
                eintrag[name] = {"text": e.text, "s": round(time.monotonic() - start, 1), "gestrichen": e.gestrichen, "angehaengt": e.angehaengt, "roh": server.nimm()}
            if a["pflicht"]:
                erst = set(wahl.kern) | {v[0] for v in wahl.vorbehalte}
                zweit = B.waehle(a["auftrag"], zeilen, server.rufe, vorbehalte_zuerst=True)
                eintrag["pflicht_gewaehlt"] = {"von": len(a["pflicht"]), "ohne_nachfrage": gewaehlte_pflicht(a, zeilen, erst - set(wahl.nachgefragt)), "mit_nachfrage": gewaehlte_pflicht(a, zeilen, erst),
                                               "vorbehalte_zuerst": gewaehlte_pflicht(a, zeilen, set(zweit.kern) | {v[0] for v in zweit.vorbehalte})}
                eintrag["roh_zuerst"] = server.nimm()
        except Exception as e:  # noqa: BLE001
            eintrag.update(fehler=f"{type(e).__name__}: {e}"[:200], roh_fehler=server.nimm())
        aus.append(eintrag)
        schreibe(datei, aus)
        print(f"belege {n} von {len(satz['aufgaben'])}", flush=True)
    return aus


def uebersicht(ergebnisse: list[dict]) -> dict:
    """Nur Zahlen für das Protokoll."""
    mitte = lambda w: sorted(w)[len(w) // 2] if w else None  # noqa: E731
    zahlen = {"aufgaben": len(ergebnisse), "fehler": sum("fehler" in x for x in ergebnisse), "s_auswahl_median": mitte([x["s_auswahl"] for x in ergebnisse if "s_auswahl" in x])}
    for name in ("prosa", "karte"):
        mit = [x[name] for x in ergebnisse if x.get(name, {}).get("text")]
        zahlen[name] = {"n": len(mit), "s_median": mitte([m["s"] for m in mit]), "s_laengste": max((m["s"] for m in mit), default=None)}
    for feld in ("von", "ohne_nachfrage", "mit_nachfrage", "vorbehalte_zuerst"):
        zahlen["pflicht_" + feld] = sum(x["pflicht_gewaehlt"][feld] for x in ergebnisse if "pflicht_gewaehlt" in x)
    return zahlen


def starte_server(arbeit: Path):
    import gpu_messtag
    import messung_qualitaet as M
    from types import SimpleNamespace

    karten = M.gpus()
    if not karten:
        raise SystemExit("Keine GPU gefunden: im Notebook den Accelerator auf GPU T4 x2 stellen")
    BETRIEB.mkdir(parents=True, exist_ok=True)
    (BETRIEB / "slots").mkdir(exist_ok=True, mode=0o700)
    register = json.loads((ROOT / "core" / "model_registry.json").read_text(encoding="utf-8"))["pruefstand"]
    m = next(h["modell"] for h in register["herausforderer"] if h["modell"]["pack"] == MOTOR)
    server_bin = M.schritt_bauen(SimpleNamespace(), arbeit, M.cuda_architektur(karten))
    ordner = M.waehle_ordner([Path("/tmp/modelle"), arbeit / "modelle"], m["bytes"])
    subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ordner),
                    "--max-bytes", str(m["bytes"] + 1_000_000), "--verify-sha", "--workers", "1"], check=True)
    plan = {**M.lade_plan(), "slots": 1, "kontext_je_slot": 8192}
    befehl = gpu_messtag.server_befehl(plan, str(server_bin), next(ordner.rglob(m["datei"])), PORT)
    log = (BETRIEB / "server.log").open("wb")
    p = subprocess.Popen(befehl, stdout=log, stderr=subprocess.STDOUT, cwd=BETRIEB, env={**__import__("os").environ, "CUDA_VISIBLE_DEVICES": "0"})
    if not gpu_messtag.warte_auf_server(PORT, p, 1200):
        p.terminate()
        raise SystemExit("Der Modellserver ist nicht gestartet: " + (BETRIEB / "server.log").read_text(errors="replace")[-2000:])
    return p, {"gpus": karten, "modell": m, "llama_cpp": M.lade_plan()["server"]["commit"]}


def main(argv: list[str] | None = None) -> int:
    import messung_qualitaet as M

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--commit", required=True)
    ap.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    a = ap.parse_args(argv)
    M.pruefe_commit(a.commit)
    aus = a.arbeit / "ergebnis"
    aus.mkdir(parents=True, exist_ok=True)
    lade = lambda name: json.loads((SAETZE / name).read_text(encoding="utf-8"))  # noqa: E731
    p, umgebung = starte_server(a.arbeit)
    try:
        (aus / "umgebung.json").write_text(json.dumps({**umgebung, "commit": a.commit}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        server = Server(f"http://127.0.0.1:{PORT}")
        sparring(server, lade("sparring_20.json"), aus / "sparring.json")
        print("ERGEBNIS " + json.dumps(uebersicht(belege(server, lade("belege_frisch.json"), aus / "belege.json")), ensure_ascii=False), flush=True)
    finally:
        p.terminate()
        p.wait(60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
