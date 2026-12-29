"""Der Wechsel zwischen Einlesen und Antworten unter der Speichergrenze: mikro_stress mit verknüpftem Ordner.

    python tools/live/ordner_stress.py ordner --out DIR --dateien 1500                        Test-Ordner aus erfundenen Dateien
    python tools/live/ordner_stress.py lauf --ordner DIR --modell F.gguf --out aus/o.json     nur in einer begrenzten cgroup (.github/workflows/last-und-browser.yml, Umfang ordner-wechsel)

Vor jeder Anfrage der Reihe kommt eine Frage an den Ordner, während im Hintergrund eingelesen wird; danach bleibt eine Pause, in der weiter eingelesen wird.
Vor dem ersten Lauf festgelegt, bestanden nur, wenn alle gelten:
  1. die zwölf Punkte von mikro_stress;
  2. während keiner Anfrage lebt ein Arbeitsprozess der Ordnersuche;
  3. während die Unterlagen einer Anfrage gelesen und beantwortet werden und während der Auswahl des Modells in einer Ordnerfrage ist kein Embedding-Modell geladen;
  4. keine Ordnerfrage endet in Zeitgrenze oder Fehler;
  5. in jeder Pause wird weiter eingelesen, solange etwas offen ist;
  6. nach dem Lauf ist alles eingelesen.
Richtigkeit wird hier nicht gemessen."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import random
import sqlite3
import statistics
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402
import mikro_stress as S  # noqa: E402
import mikro_stress_belege as G  # noqa: E402
import ordner_einbetter as OE  # noqa: E402

from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402
from vyvy_core.auth import Identity  # noqa: E402

PAUSE_S = 10.0
WER = Identity("u1", "m1", frozenset({"buero"}))
FRAGEN = ("Wie lange ist die Kündigungsfrist im Mietvertrag?", "Wann muss die Rechnung für die Wartung bezahlt werden?", "Wie hoch ist die Kaution für die Lagerhalle?",
          "Wer ist für die Heizung zuständig?", "Bis wann gilt die Offerte für die Reinigung?", "Wie viele Parkplätze gehören zum Büro?",
          "Welche Versicherungssumme gilt bei Wasserschäden?", "Wann beginnt das Leasing des Lieferwagens?")
THEMEN = ("Mietvertrag", "Wartungsvertrag", "Liefervertrag", "Protokoll", "Offerte", "Merkblatt", "Leasingvertrag", "Reinigungsauftrag", "Versicherung", "Hausordnung")
ORTE = ("Lagerhalle Nord", "Büro im zweiten Stock", "Werkstatt am Bahnweg", "Filiale Seefeld", "Archiv im Untergeschoss", "Halle drei", "Empfang", "Serverraum")
SAETZE = ("Die Kündigungsfrist beträgt {m} Monate zum Ende eines Kalenderjahres.", "Die Rechnung ist innert {t} Tagen nach Eingang ohne Abzug zu bezahlen.",
          "Die Kaution beläuft sich auf {b} EUR und wird auf einem Sperrkonto hinterlegt.", "Die Heizung wird jeweils im Herbst durch den Hausdienst geprüft.",
          "Diese Offerte ist bis zum {d} verbindlich.", "Zum Objekt gehören {m} Parkplätze hinter dem Gebäude.",
          "Bei Wasserschäden gilt eine Versicherungssumme von {b} EUR je Ereignis.", "Die Reinigung erfolgt wöchentlich, die Fenster werden zweimal im Jahr gereinigt.",
          "Änderungen und Ergänzungen bedürfen der schriftlichen Form.", "Der Zugang ist nur mit persönlichem Schlüssel gestattet, Verluste sind sofort zu melden.",
          "Die Übergabe erfolgt am {d} um neun Uhr vor Ort.", "Gerichtsstand ist der Sitz der Vermieterschaft.",
          "Das Leasing beginnt am {d} und läuft {t} Monate.", "Störungen werden an Werktagen innert vier Stunden angenommen.")
ABSCHNITTE = ("Gegenstand", "Dauer und Kündigung", "Zahlung", "Haftung", "Unterhalt", "Schlussbestimmungen")


def dokument(r: random.Random, n: int) -> list[str]:
    zeilen = [f"{r.choice(THEMEN)} {r.choice(ORTE)} Nr. {1000 + n}"]
    for k, titel in enumerate(r.sample(ABSCHNITTE, 4), 1):
        zeilen.append(f"§ {k} {titel}")
        zeilen += [r.choice(SAETZE).format(m=r.randint(2, 12), t=r.randint(10, 60), b=f"{r.randint(1, 90)}'{r.randint(100, 999)},00", d=f"{r.randint(1, 28):02d}.{r.randint(1, 12):02d}.2027") for _ in range(r.randint(4, 7))]
    return zeilen


def baue(ziel: Path, dateien: int, samen: int = 11) -> dict:
    """Verträge und Schreiben als PDF und Word, einige Scans, dazu Tabellen, die nicht in den Index dürfen."""
    import dateifragen as DF
    import docx

    ziel.mkdir(parents=True, exist_ok=True)
    r = random.Random(samen)
    zahl = {"pdf": 0, "docx": 0, "scan": 0, "gesperrt": 0}
    zeichen = 0
    for n in range(dateien):
        wurf = r.random()
        if wurf < 0.02:
            f = G.tabellenfall(("gitter", "eng", "word_tabelle", "excel")[n % 4], n, True)
            (ziel / f"ablage_{n:05d}_{f['name']}").write_bytes(f["inhalt"])
            zahl["gesperrt"] += 1
            continue
        zeilen = dokument(r, n)
        zeichen += sum(map(len, zeilen))
        if wurf < 0.20:
            d = docx.Document()
            for z in zeilen:
                d.add_paragraph(z)
            b = io.BytesIO()
            d.save(b)
            (ziel / f"akte_{n:05d}.docx").write_bytes(b.getvalue())
            zahl["docx"] += 1
        else:
            pdf = DF._pdf([zeilen])
            art = "scan" if wurf < 0.24 else "pdf"
            (ziel / f"akte_{n:05d}.pdf").write_bytes(G.scan_aus_pdf(pdf, random.Random(n), schief=0.3) if art == "scan" else pdf)
            zahl[art] += 1
    return {"dateien": dateien, "zeichen": zeichen, **zahl}


# ---------------------------------------------------------------- der Lauf
def prozesse(merkmal: str) -> list[int]:
    aus = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            with contextlib.suppress(OSError):
                if merkmal.encode() in (p / "cmdline").read_bytes():
                    aus.append(int(p.name))
    return aus


class Waechter:
    """Zählt alle 0,2 s die Prozesse der Ordnersuche, solange der Block offen ist."""

    def __init__(self, merkmale: dict[str, str]) -> None:
        self.merkmale, self.hoechst, self.ende = merkmale, dict.fromkeys(merkmale, 0), threading.Event()
        self.faden = threading.Thread(target=self._zaehle, daemon=True)

    def _zaehle(self) -> None:
        while True:
            for n, m in self.merkmale.items():
                self.hoechst[n] = max(self.hoechst[n], len(prozesse(m)))
            if self.ende.wait(0.2):
                return

    def __enter__(self):
        self.faden.start()
        return self.hoechst

    def __exit__(self, *_) -> None:
        self.ende.set()
        self.faden.join()


class OhneEinbetter:
    """Das Sprachmodell, das bei jedem Aufruf nachsieht, ob noch ein Embedding-Modell oder Arbeitsprozess geladen ist."""

    def __init__(self, modell, merkmale: dict[str, str]) -> None:
        self.modell, self.merkmale, self.gesehen, self.aufrufe = modell, merkmale, 0, 0

    def __getattr__(self, name):
        return getattr(self.modell, name)

    def complete(self, *a, **k):
        self.aufrufe += 1
        self.gesehen += sum(len(prozesse(m)) for m in self.merkmale.values())
        return self.modell.complete(*a, **k)


def eingelesen(db: Path) -> int:
    c = sqlite3.connect(db, timeout=60)
    try:
        return c.execute("SELECT count(*) FROM datei").fetchone()[0]
    finally:
        c.close()


def lauf(ordner: Path, modell_datei: Path, out: Path) -> bool:
    from vyvy_core.llm import LlamaServer

    out.parent.mkdir(parents=True, exist_ok=True)
    aufruf, arbeit = OE.server_aufruf()
    einbetter = I.Einbetter.festgelegt(aufruf, modell_datei.resolve(), arbeitsordner=arbeit)
    rag = R.OrdnerRag(out.parent / "index", einbetter, mandant="m1", rollen=frozenset({"buero"}))
    rag.verknuepfe(ordner)
    alle = len(I.ordnerstand(rag.ordner)[0])
    merkmale = {"arbeitsprozess": "vyvy_core.ordner_index", "einbetter": "--pooling"}  # nur das Embedding-Modell startet mit diesem Schalter; der Dateiname stünde auch in diesem Aufruf
    llm = LlamaServer(f"http://127.0.0.1:{W.PORT}", 600)
    anfragen: list[dict] = []

    @contextlib.contextmanager
    def haken(k: int):
        info: dict = {}
        info["lief"] = rag.liest_ein()
        t0 = time.monotonic()
        with rag.antwortet():
            info["halt_s"] = round(time.monotonic() - t0, 2)
            vorher = eingelesen(rag.db)
            waechter = Waechter({"arbeitsprozess": merkmale["arbeitsprozess"]})
            with waechter as arbeiter:
                sprachmodell = OhneEinbetter(llm, merkmale)
                t1 = time.monotonic()
                info["fenster"] = rag.fenster
                e = R.antworte(rag, sprachmodell, WER, FRAGEN[k % len(FRAGEN)], S.HEUTE)
                info.update(ordner_status=e.status, ordner_s=round(time.monotonic() - t1, 2), ordner_gewaehlt=len(e.wahl), geladen_bei_auswahl=sprachmodell.gesehen, auswahlen=sprachmodell.aufrufe)
                with Waechter(merkmale) as waehrend:
                    yield info
            info["arbeitsprozess_waehrend"] = max(arbeiter["arbeitsprozess"], waehrend["arbeitsprozess"])
            info["einbetter_waehrend"] = waehrend["einbetter"]
            info["eingelesen_waehrend"] = eingelesen(rag.db) - vorher
        pause_beginn = eingelesen(rag.db)
        spitze = 0.0
        ende = time.monotonic() + PAUSE_S
        while time.monotonic() < ende:
            p = rag._arbeiter
            if p is not None and p.poll() is None:
                spitze = max(spitze, sum(W._pss(x) for x in (p.pid, *W._baum(p.pid))))  # GiB
            time.sleep(0.5)
        info.update(eingelesen=eingelesen(rag.db), in_der_pause=eingelesen(rag.db) - pause_beginn, offen_vor_pause=alle - pause_beginn, einlesen_pss_gib=round(spitze, 3))
        anfragen.append(info)
        print(json.dumps({"ordner": k + 1, **info}), flush=True)  # auch ein abgebrochener Lauf zeigt, wo die Zeit blieb

    start = time.monotonic()
    rag.indexiere_start()
    time.sleep(PAUSE_S)
    try:
        mikro = S.lauf(out.with_name(out.stem + "-mikro.json"), haken, rag.antwortet)
        fertig = rag.warte(2400)
        ende_s = time.monotonic() - start
        stand = rag.stand(WER)
    finally:
        rag.halt_frist_s = 1
        with rag.antwortet():
            rag._gewollt = False

    halt = sorted(x["halt_s"] for x in anfragen)
    zeiten = sorted(x["ordner_s"] for x in anfragen)
    p90 = lambda w: w[int(0.9 * (len(w) - 1))]  # noqa: E731
    punkte = [
        ("Die zwölf Punkte von mikro_stress", mikro, "siehe Tabelle davor"),
        ("Kein Arbeitsprozess während einer Anfrage", all(x["arbeitsprozess_waehrend"] == 0 and x["eingelesen_waehrend"] == 0 for x in anfragen), f"höchstens {max(x['arbeitsprozess_waehrend'] for x in anfragen)} gleichzeitig"),
        ("Kein Embedding-Modell während Lesen und Auswahl", all(x["einbetter_waehrend"] == 0 and x["geladen_bei_auswahl"] == 0 for x in anfragen), f"{sum(x['auswahlen'] for x in anfragen)} Auswahlen in Ordnerfragen geprüft"),
        ("Ordnerfragen ohne Zeitgrenze und Fehler", all(x["ordner_status"] in ("ok", "keine") for x in anfragen), ", ".join(f"{s} {sum(x['ordner_status'] == s for x in anfragen)}" for s in sorted({x["ordner_status"] for x in anfragen}))),
        ("In jeder Pause wird weiter eingelesen", all(x["in_der_pause"] > 0 for x in anfragen if x["offen_vor_pause"] > 0),
         f"{sum(x['in_der_pause'] > 0 for x in anfragen)} von {sum(x['offen_vor_pause'] > 0 for x in anfragen)} Pausen; Spitze Einlesen {max(x['einlesen_pss_gib'] for x in anfragen)} GiB (PSS)"),
        ("Am Ende ist alles eingelesen", fertig and eingelesen(rag.db) == alle, f"{eingelesen(rag.db)} von {alle} Dateien in {ende_s:.0f} s; {stand.satz()}"),
    ]
    bestanden = all(ok for _, ok, _ in punkte)
    tabelle = "\n".join(["| Wechsel Einlesen/Antworten | Ergebnis | Messwert |", "|---|---|---|", *(f"| {n} | {'bestanden' if ok else 'DURCHGEFALLEN'} | {w} |" for n, ok, w in punkte), "",
                         f"Anhalten vor einer Frage: Median {statistics.median(halt):.2f} s, p90 {p90(halt):.2f} s, längstes {halt[-1]:.2f} s ({sum(x['lief'] for x in anfragen)} von {len(anfragen)} Mal lief das Einlesen).",
                         f"Ordnerfrage samt Suche: Median {statistics.median(zeiten):.1f} s, p90 {p90(zeiten):.1f} s, längste {zeiten[-1]:.1f} s."])
    out.write_text(json.dumps({"bestanden": bestanden, "punkte": punkte, "dateien": alle, "anfragen": anfragen, "pause_s": PAUSE_S}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(tabelle)
    return bestanden


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    o, la = sub.add_parser("ordner"), sub.add_parser("lauf")
    o.add_argument("--out", type=Path, required=True)
    o.add_argument("--dateien", type=int, default=1500)
    la.add_argument("--ordner", type=Path, required=True)
    la.add_argument("--modell", type=Path, required=True)
    la.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.befehl == "ordner":
        print(json.dumps(baue(a.out, a.dateien)))
        return 0
    return 0 if lauf(a.ordner, a.modell, a.out) else 1


if __name__ == "__main__":
    sys.exit(main())
