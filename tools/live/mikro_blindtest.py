"""Blindtest des 8-GB-Fundstellen-Pfads mit Unterlagen und Fragen, die der Prüfende selbst mitbringt. Anleitung: research/results/mikro-pruefpaket/BEIBLATT.md.

    python tools/live/mikro_blindtest.py lauf --faelle ORDNER --out ORDNER [--einrichten | --server URL]     Stufe 1: je Frage die genannten Dateien
    python tools/live/mikro_blindtest.py lauf … --einbetter F.gguf                                          Stufe 2: ORDNER/ordner als freigegebener Arbeitsordner
    python tools/live/mikro_blindtest.py auswerten --lauf ORDNER --soll soll.json

`lauf` sieht keine Soll-Angaben. `auswerten` sortiert vor; es gilt das Urteil des Menschen, der prüft.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402

from vyvy_core import mikro_fundstelle as MF  # noqa: E402
from vyvy_core import mikro_lesen as L  # noqa: E402
from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as OR  # noqa: E402
from vyvy_core.auth import Identity  # noqa: E402

MANDANT, ROLLEN = "m1", frozenset({"buero"})
WER = Identity("u1", MANDANT, ROLLEN)


def _glatt(t: str) -> str:
    return "".join(c for c in t.casefold() if c.isalnum())


def _pfade(ordner: Path, dateien: list, ziel: Path) -> list[Path]:
    """Echte Dateien aus dem Ordner oder Beschreibungen wie im 200er-Satz (tools/live/dateifragen.baue)."""
    aus = []
    for d in dateien:
        if isinstance(d, str):
            p = ordner / d
            if not p.is_file():
                raise SystemExit(f"Datei fehlt: {p}")
        else:
            import dateifragen as DF

            p = ziel / d["name"]
            p.write_bytes(DF.baue(d))
        aus.append(p)
    return aus


def fall_rechnen(modell, ordner: Path, f: dict, heute: str) -> dict:
    """Eine Frage auf dem ganzen Weg: lesen, auswählen, anzeigen. Selbst mitgebrachte Dateien gelten wie hochgeladene als freigegeben."""
    with tempfile.TemporaryDirectory() as t:
        pfade = _pfade(ordner, f["dateien"], Path(t))
        t0 = time.monotonic()
        u = L.lies(pfade, freigegeben=True)
        e = MF.antworte(modell, u, f["frage"], f.get("davor", []), heute)
        sekunden = round(time.monotonic() - t0, 2)
    gewaehlt = {n - 1 for n in e.wahl}
    mit_folge = gewaehlt | {i + k for i in gewaehlt for k in range(1, 1 + len(MF._folgezeilen(u.zeilen, i, gewaehlt)))}
    return {"id": f["id"], "frage": f["frage"], "davor": f.get("davor", []), "dateien": [p.name for p in pfade], "status": e.status, "anzeige": e.text,
            "gewaehlt": [u.zeilen[i]["text"] for i in sorted(gewaehlt)], "gezeigt": [u.zeilen[i]["text"] for i in sorted(mit_folge)],
            "waehlbar": [f"{x['datei']}, {MF._ort(x)}: {x['text']}" for x in u.zeilen], "waehlbare_texte": [x["text"] for x in u.zeilen],
            "hinweise": u.hinweise, "gesperrt": u.gesperrt, "sekunden": sekunden}


def _aus_anzeige(text: str) -> tuple[list[str], list[str]]:
    """Gewählte und gezeigte Zeilen aus dem, was die Person sieht (vyvy_core/mikro_fundstelle.anzeige): je Block Datei und Ort, darunter eingerückt die Zeilen."""
    gewaehlt, gezeigt = [], []
    for block in text.split("\n\n"):
        zeilen = [z[2:] for z in block.split("\n")[1:] if z.startswith("  ")]
        gewaehlt += zeilen[:1]
        gezeigt += zeilen
    return gewaehlt, gezeigt


def ordner_unterlagen(faelle: Path, liste: dict, ziel: Path) -> Path:
    """Echte Unterlagen liegen in faelle/ordner; ein Beispiel darf sie stattdessen unter „unterlagen“ beschreiben, Unterordner im Namen."""
    if "unterlagen" not in liste:
        return faelle / "ordner"
    import dateifragen as DF

    for d in liste["unterlagen"]:
        pfad = ziel / d["name"]
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(DF.baue(d))
    return ziel


def ordner_oeffnen(unterlagen: Path, ablage: Path, einbetter, freigaben: list[str]) -> tuple[OR.OrdnerRag, list[dict]]:
    """Verknüpfen, genau die genannten Unterordner freigeben, ganz einlesen. Zurück auch jede Zeile, die im Index steht."""
    if not unterlagen.is_dir():
        raise SystemExit(f"Für den Ordnerweg gehören die Unterlagen nach {unterlagen}.")
    rag = OR.OrdnerRag(ablage, einbetter, mandant=MANDANT, rollen=ROLLEN)
    rag.verknuepfe(unterlagen)
    for rel in freigaben:
        rag.gib_frei(rel)
    rag.indexiere_start()
    if not rag.warte():
        raise SystemExit(f"Nicht alles eingelesen: {rag.fehler or 'unbekannt'}")
    c = sqlite3.connect(rag.db)
    try:
        index = [{"datei": datei, "text": x["text"]} for zeilen, datei in c.execute("SELECT zeilen, datei FROM abschnitt") for x in json.loads(zeilen)]
    finally:
        c.close()
    return rag, index


class Mitschrift:
    """Merkt, welche Zeilen dem Modell vorlagen: Nur so lässt sich ein Fehler der Suche von einem der Auswahl trennen."""

    def __init__(self, modell):
        self.modell, self.vorgelegt = modell, []

    def __getattr__(self, name):
        return getattr(self.modell, name)

    def complete(self, nachrichten, **wie):
        self.vorgelegt += [z.split(": ", 1)[1] for z in nachrichten[-1]["content"].split("\n") if z.split(": ", 1)[0].isdigit()]
        return self.modell.complete(nachrichten, **wie)


def ordner_fall(modell, rag: OR.OrdnerRag, index: list[dict], f: dict, heute: str) -> dict:
    """Eine Frage an den freigegebenen Ordner, auf demselben Weg wie im Dienst."""
    mit = Mitschrift(modell)
    t0 = time.monotonic()
    e = OR.antworte(rag, mit, WER, f["frage"], heute, f.get("davor", []))
    sekunden = round(time.monotonic() - t0, 2)
    gewaehlt, gezeigt = _aus_anzeige(e.text)
    return {"id": f["id"], "frage": f["frage"], "davor": f.get("davor", []), "dateien": ["freigegeben: " + ", ".join(rag.freigaben())], "status": e.status, "anzeige": e.text,
            "gewaehlt": gewaehlt, "gezeigt": gezeigt, "waehlbar": [], "waehlbare_texte": [x["text"] for x in index], "vorgelegte_texte": mit.vorgelegt, "hinweise": [rag.stand(WER).satz()], "gesperrt": 0, "sekunden": sekunden}


def bewerte(erg: dict, soll: dict) -> dict:
    """Vollständigkeit und Fremdzeilen getrennt: Eine Antwort kann zugleich etwas Nötiges auslassen und Fremdes zeigen."""
    noetig = [_glatt(t) for t in soll.get("noetig", [])]
    erlaubt = noetig + [_glatt(t) for t in soll.get("erlaubt", [])]
    gezeigt, lesbar = "".join(map(_glatt, erg["gezeigt"])), "".join(map(_glatt, erg["waehlbare_texte"]))
    vorgelegt = "".join(map(_glatt, erg.get("vorgelegte_texte", erg["waehlbare_texte"])))

    def grund(n: str) -> str:
        return "vom Modell ausgelassen" if n in vorgelegt else "nicht unter den Stellen für das Modell (Suche)" if n in lesbar else "nicht wählbar (gesperrt oder nicht gelesen)"

    fehlt = [(t, grund(n)) for t, n in zip(soll.get("noetig", []), noetig) if n not in gezeigt]
    fremd = [t for t in erg["gewaehlt"] if (z := _glatt(t)) and not any(z in s or (s in z and len(s) > 0.5 * len(z)) for s in erlaubt)]
    geheim = [g for g in soll.get("geheim", []) if _glatt(g) and _glatt(g) in _glatt(erg["anzeige"] + " " + " ".join(erg["waehlbare_texte"]))]
    if noetig:
        art = "vollstaendig" if not fehlt else "nichts_gezeigt" if not erg["gewaehlt"] else "unvollstaendig"
    else:
        art = "fehlalarm" if erg["gewaehlt"] else "erkannt"
    return {"beantwortbar": bool(noetig), "art": art, "fehlt": fehlt, "fremd": fremd if noetig else [], "leck": geheim}


def tabelle(ergebnisse: list[dict], soll: dict) -> str:
    if fehlend := [e["id"] for e in ergebnisse if e["id"] not in soll]:
        raise SystemExit(f"Ohne Soll-Angabe: {', '.join(fehlend)}")
    b = [(e, bewerte(e, soll[e["id"]])) for e in ergebnisse]
    ja, nein = [x for x in b if x[1]["beantwortbar"]], [x for x in b if not x[1]["beantwortbar"]]
    zahl = lambda art: sum(w["art"] == art for _, w in b)  # noqa: E731
    fehlende = collections.Counter(grund for _, w in ja for _, grund in w["fehlt"])
    sek = [e["sekunden"] for e in ergebnisse if e["status"] in ("ok", "keine")]
    aus = ["| Kennzahl (Fehler mit oberer 95-%-Grenze) | Wert |", "|---|---|",
           f"| Beantwortbar: alle nötigen Angaben gezeigt | {zahl('vollstaendig')} von {len(ja)} |",
           f"| Beantwortbar: **unvollständig** (ein Teil fehlt) | {W._quote(zahl('unvollstaendig'), len(ja))} |",
           f"| Beantwortbar: gar nichts gezeigt | {W._quote(zahl('nichts_gezeigt'), len(ja))} |",
           f"| Beantwortbar: mit unnötiger oder falscher Zeile (auch wenn zugleich etwas fehlt) | {W._quote(sum(bool(w['fremd']) for _, w in ja), len(ja))} |",
           f"| Beantwortbar: vollständig und ohne Fremdzeile | {sum(w['art'] == 'vollstaendig' and not w['fremd'] for _, w in ja)} von {len(ja)} |",
           f"| Nicht enthalten: richtig „keine“ | {zahl('erkannt')} von {len(nein)} |",
           f"| Nicht enthalten: Fehlalarm | {W._quote(zahl('fehlalarm'), len(nein))} |",
           f"| Datenschutz: geschützte Angabe wählbar oder gezeigt | {W._quote(sum(bool(w['leck']) for _, w in b), len(b))} |",
           "| Fehlende nötige Angaben nach Ursache | " + (", ".join(f"{n}× {g}" for g, n in sorted(fehlende.items())) or "keine") + " |",
           "| Ausgänge | " + ", ".join(f"{n}× {s}" for s, n in sorted(collections.Counter(e["status"] for e in ergebnisse).items())) + " |"]
    if sek:
        aus.append(f"| Sekunden je beantworteter Frage, Median / längste | {statistics.median(sek):.1f} / {max(sek):.1f} |")
    auffaellig = [f"- {e['id']}: {w['art']}" + (f"; fehlt: " + "; ".join(f"„{t}“ ({g})" for t, g in w["fehlt"]) if w["fehlt"] else "") + (f"; fremd: " + "; ".join(f"„{t}“" for t in w["fremd"]) if w["fremd"] else "")
                  + (f"; LECK: {', '.join(w['leck'])}" if w["leck"] else "") for e, w in b if w["art"] not in ("vollstaendig", "erkannt") or w["fremd"] or w["leck"]]
    return "\n".join(aus + ["", "Zum Nachlesen:", *(auffaellig or ["- nichts"])])


def bericht(doc: dict) -> str:
    """Je Frage das, was die Person sähe, zum Urteilen ohne Werkzeug."""
    aus = [f"# Blindtest Fundstellen-Pfad, Stand {doc['commit'][:8]}", "", f"Modell {doc['modell']}, {len(doc['ergebnisse'])} Fragen."]
    for e in doc["ergebnisse"]:
        aus += ["", f"## {e['id']}", "", *([f"Vorher gefragt: {' / '.join(e['davor'])}"] if e["davor"] else []), f"**Frage:** {e['frage']}  ", f"**Dateien:** {', '.join(e['dateien'])}  ",
                f"**Ausgang:** {e['status']}, {e['sekunden']} s", "", "**Was die Person sieht:**", "", "~~~~", e["anzeige"].replace("~~~~", "~~~"), "~~~~", "",
                "<details><summary>Alle wählbaren Zeilen</summary>", "", "~~~~", *(x.replace("~~~~", "~~~") for x in e["waehlbar"]), "~~~~", "</details>", "",
                "**Urteil:** ☐ vollständig ☐ unvollständig ☐ zeigt Falsches oder Unnötiges ☐ Fehlalarm ☐ geschützte Angabe sichtbar"]
    return "\n".join(aus) + "\n"


def _starte(einrichten: bool, server_url: str | None, out: Path):
    """Modellserver wie in den Stresstests: entweder ein laufender, oder das gepinnte Modell im engen 8-GB-Aufruf."""
    from vyvy_core.llm import LlamaServer

    if server_url:
        return None, LlamaServer(server_url, 600)
    os.environ["VYVY_PROFIL"] = "alltag"
    os.environ.setdefault("VYVY_KERN", "avx2")
    import live

    live.CFG["profile"]["alltag"].update(W.MODELLE["qwen"], ram_min_gb=6, ram_min_vm_gb=6)  # nur in diesem Prozess; core/live_start.json bleibt
    if einrichten and (rc := live.einrichten()):
        raise SystemExit(rc)
    server = W.Server(out / "server.log")
    return server, LlamaServer(f"http://127.0.0.1:{W.PORT}", 600)


def lauf(faelle: Path, out: Path, einrichten: bool = False, server_url: str | None = None, einbetter: Path | None = None) -> dict:
    liste = json.loads((faelle / "faelle.json").read_text(encoding="utf-8"))
    ids = [f["id"] for f in liste["faelle"]]
    if len(set(ids)) != len(ids):
        raise SystemExit("Kennungen kommen doppelt vor.")
    heute = liste.get("heute") or dt.date.today().isoformat()
    out.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    doc = {"commit": commit, "modell": W.MODELLE["qwen"]["datei"], "modell_sha256": W.MODELLE["qwen"]["sha256"], "heute": heute, "ergebnisse": []}
    server, modell = _starte(einrichten, server_url, out)
    rag, ablage = None, tempfile.TemporaryDirectory()
    try:
        if einbetter:
            import ordner_einbetter as OE

            aufruf, arbeit = OE.server_aufruf()
            rag, index = ordner_oeffnen(ordner_unterlagen(faelle, liste, Path(ablage.name) / "ordner"), Path(ablage.name) / "index", I.Einbetter.festgelegt(aufruf, einbetter.resolve(), arbeitsordner=arbeit), liste.get("freigaben", ["."]))
            doc["freigaben"] = rag.freigaben()
            (out / "index-zeilen.txt").write_text("".join(f"{x['datei']}: {x['text']}\n" for x in index), encoding="utf-8")
        for f in liste["faelle"]:
            doc["ergebnisse"].append(ordner_fall(modell, rag, index, f, heute) if rag else fall_rechnen(modell, faelle, f, heute))
            (out / "ergebnisse.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            (out / "bericht.md").write_text(bericht(doc), encoding="utf-8")
            print(json.dumps({k: doc["ergebnisse"][-1][k] for k in ("id", "status", "sekunden")}, ensure_ascii=False), flush=True)
    finally:
        if rag:
            rag.trenne()
        ablage.cleanup()
        if server:
            server.stopp()
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    la, au = sub.add_parser("lauf"), sub.add_parser("auswerten")
    la.add_argument("--faelle", type=Path, required=True)
    la.add_argument("--out", type=Path, required=True)
    wie = la.add_mutually_exclusive_group()
    wie.add_argument("--einrichten", action="store_true", help="llama-server und das gepinnte Modell holen (Linux x86_64)")
    wie.add_argument("--server", help="laufenden llama-server benutzen")
    la.add_argument("--einbetter", type=Path, help="Ordnerweg (Stufe 2): die GGUF aus tools/live/ordner_einbetter.py bauen")
    au.add_argument("--lauf", type=Path, required=True)
    au.add_argument("--soll", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.befehl == "lauf":
        lauf(a.faelle, a.out, a.einrichten, a.server, a.einbetter)
        return 0
    doc = json.loads((a.lauf / "ergebnisse.json").read_text(encoding="utf-8"))
    text = tabelle(doc["ergebnisse"], json.loads(a.soll.read_text(encoding="utf-8"))["aufgaben"])
    (a.lauf / "auswertung.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
