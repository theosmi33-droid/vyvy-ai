"""Messung der Schwärzung an erfundenen Unterlagen (tools/live/pii_daten.py) mit dem Arbeitsprozess tools/live/pii_arbeiter.py. Ausgegeben und gespeichert werden nur Summen.

    pii_bench.py laden   <kandidat> --ziel DIR               Modell am festen Stand holen und prüfen (nur im Prüflauf; Liste: tools/live/pii_modelle.json)
    pii_bench.py lauf    <kandidat> --ziel DIR --out X.json  messen: Funde, Textverlust, Speicherspitze, Dauer, Freigabe beim Ende und beim Abbruch
    pii_bench.py neben   <kandidat> --ziel DIR --out X.json [--einbetter F.gguf]  Spitze neben dem echten Modellserver und Dienst (nach „live.py einrichten“, in einer Speichergrenze)
    pii_bench.py vergleich --ziel DIR --gegen DIR2           Anteil gleicher Funde zweier GLiNER-Dateien
    pii_bench.py abgleich <kandidat> --ziel DIR              eigene GLiNER-Ansteuerung gegen die Bibliothek „gliner“ (braucht torch)
    pii_bench.py pakete                                      Lizenzangaben und mitgelieferte Bibliotheken der installierten Pakete
    pii_bench.py gesamt  --aus DIR                           eine Tabelle über alle Ergebnisse"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import pii_arbeiter as A  # noqa: E402
import pii_daten as D  # noqa: E402
import pii_kennungen as K  # noqa: E402

MODELLE = HIER / "pii_modelle.json"
GESCHUETZTE_KLASSEN = ("lohn", "personal", "medizin")
MiB = 1024 * 1024


def modell(kandidat: str) -> dict:
    return json.loads(MODELLE.read_text(encoding="utf-8"))[kandidat]


# ---------------------------------------------------------------- Holen
def _hole(url: str, ziel: Path, summe: str | None) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as r, ziel.open("wb") as f:
        while block := r.read(4 * MiB):
            h.update(block)
            f.write(block)
    if summe and h.hexdigest() != summe:
        ziel.unlink()
        raise SystemExit(f"Prüfsumme passt nicht: {ziel.name}")


def laden(kandidat: str, ziel: Path) -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Modelle werden nur im Prüflauf auf GitHub geholt.")
    m = modell(kandidat)
    if m.get("art") == "spacy":
        rad = ziel / m["url"].rsplit("/", 1)[1]
        _hole(m["url"], rad, m["sha256"])
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-deps", str(rad)], check=True)
        return
    for name, summe in m["dateien"].items():
        _hole(f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{name}", ziel / name, summe)


# ---------------------------------------------------------------- Werten
def obere_grenze(k: int, n: int) -> float:
    """Obere 95-%-Grenze einer Quote (Clopper-Pearson, einseitig), in Logarithmen gerechnet."""
    if not n or k >= n:
        return 1.0

    def hoechstens_k(p: float) -> float:
        return sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p)) for i in range(k + 1))

    unten, oben = 0.0, 1.0
    for _ in range(40):
        p = (unten + oben) / 2
        if hoechstens_k(p) > 0.05:
            unten = p
        else:
            oben = p
    return oben


def masken(doc: dict, spannen: list[list], gesperrt: bool = False) -> list[bytearray]:
    """Je Zeile: welche Zeichen nicht mehr gezeigt werden."""
    m = [bytearray([gesperrt]) * len(z) for z in doc["zeilen"]]
    for z, a, e, *_ in spannen:
        m[z][a:e] = b"\x01" * (e - a)
    return m


def zaehle(docs: list[dict], je_doc: list[list[bytearray]]) -> dict:
    """Summen: stehengebliebene Angaben je Art, Dokumente mit Rest, beschädigter Geschäftstext und verlorene Zeichen je Dokumentart."""
    erg = {"geheim": {}, "dokumente": [0, 0], "bleibt": {}, "zeichen": {}}
    for doc, m in zip(docs, je_doc):
        zeilen, rest = doc["zeilen"], False
        geheim_lage = [bytearray(len(z)) for z in zeilen]
        for s in doc["geheim"]:
            a, e, z = s["start"], s["ende"], s["zeile"]
            geheim_lage[z][a:e] = b"\x01" * (e - a)
            zeichen = [i for i in range(a, e) if zeilen[z][i].isalnum()]
            offen = sum(not m[z][i] for i in zeichen)
            x = erg["geheim"].setdefault(s["art"], [0, 0, 0])  # gesamt, nicht vollständig geschwärzt, ganz stehengeblieben
            x[0] += 1
            x[1] += offen > 0
            x[2] += offen == len(zeichen)
            rest |= offen > 0
        if doc["geheim"]:
            erg["dokumente"][0] += 1
            erg["dokumente"][1] += rest
        x = erg["bleibt"].setdefault(doc["art"], [0, 0])
        for s in doc["bleibt"]:
            x[0] += 1
            x[1] += any(m[s["zeile"]][i] for i in range(s["start"], s["ende"]) if zeilen[s["zeile"]][i].isalnum())
        y = erg["zeichen"].setdefault(doc["art"], [0, 0])
        for z, text in enumerate(zeilen):
            for i, c in enumerate(text):
                if c.isalnum() and not geheim_lage[z][i]:
                    y[0] += 1
                    y[1] += m[z][i]
    return erg


def mit_kennungen(docs: list[dict], spannen: list[list[list]], iban: bool) -> list[list[list]]:
    """Die Funde und dazu die Kennungen mit bestandener Prüfziffer (tools/live/pii_kennungen.py), mit oder ohne IBAN."""
    return [sp + [[nr, a, e, art, 1.0] for nr, z in enumerate(d["zeilen"]) for a, e, art in K.finde(z) if iban or art != "konto"] for d, sp in zip(docs, spannen)]


def varianten(docs: list[dict], spannen: list[list[list]], schwelle: float) -> dict:
    """Dieselben Funde in mehreren Bauweisen gewertet."""
    roh = [[x for x in sp if x[4] >= schwelle] for sp in spannen]
    namen = [r + A.wiederholungen(d["zeilen"], r) for d, r in zip(docs, roh)]
    nummern, alles = mit_kennungen(docs, namen, False), mit_kennungen(docs, namen, True)
    werte = lambda je, sperrt=lambda d: False: zaehle(docs, [masken(d, x, sperrt(d)) for d, x in zip(docs, je)])  # noqa: E731
    return {"A nur Modell": werte(roh), "A Modell + Namen im ganzen Dokument": werte(namen), "A + Prüfziffer Steuer- und Versicherungsnummern": werte(nummern), "A + Prüfziffer auch IBAN": werte(alles),
            "B Obergrenze (Klasse fehlerfrei) + A mit Prüfziffer": werte(alles, lambda d: d["klasse"] in GESCHUETZTE_KLASSEN)}


def freigabeliste(docs: list[dict]) -> dict:
    """C bei fehlerfreier Einordnung, ohne Modell: Frei ist nur ein Dokument ohne jede Angabe zu einer Person."""
    return zaehle(docs, [masken(d, [], bool(d["geheim"])) for d in docs])


def kennzahlen(z: dict) -> dict:
    n = sum(x[0] for x in z["geheim"].values())
    k = sum(x[1] for x in z["geheim"].values())
    ganz = sum(x[2] for x in z["geheim"].values())

    def verlust(*arten: str) -> float:
        gesamt = sum(v[0] for a, v in z["zeichen"].items() if not arten or a in arten)
        return sum(v[1] for a, v in z["zeichen"].items() if not arten or a in arten) / gesamt if gesamt else 0.0

    def beschaedigt(*arten: str) -> float:
        gesamt = sum(v[0] for a, v in z["bleibt"].items() if not arten or a in arten)
        return sum(v[1] for a, v in z["bleibt"].items() if not arten or a in arten) / gesamt if gesamt else 0.0

    dm, dr = z["dokumente"]
    return {"angaben": n, "offen": k, "ganz_offen": ganz, "offen_quote": k / n if n else 0.0, "offen_grenze": obere_grenze(k, n), "dok_quote": dr / dm if dm else 0.0, "dok_grenze": obere_grenze(dr, dm),
            "verlust_rechnung": verlust("rechnung"), "verlust_fliesstext": verlust("fliesstext"), "verlust": verlust(), "posten_rechnung": beschaedigt("rechnung")}


def _p(x: float) -> str:
    return f"{100 * x:.1f} %"


def tabelle(erg: dict) -> str:
    z = ["| Bauweise | Angaben nicht vollständig geschwärzt (obere 95-%-Grenze) | ganz stehen | Dokumente mit Rest (Grenze) | Textverlust Rechnung | Fließtext | alle | Rechnungsposten beschädigt |",
         "|---|---|---|---|---|---|---|---|"]
    for name, v in erg.items():
        k = kennzahlen(v)
        z.append(f"| {name} | {k['offen']} von {k['angaben']} = {_p(k['offen_quote'])} ({_p(k['offen_grenze'])}) | {k['ganz_offen']} | {_p(k['dok_quote'])} ({_p(k['dok_grenze'])}) | {_p(k['verlust_rechnung'])} | "
                 f"{_p(k['verlust_fliesstext'])} | {_p(k['verlust'])} | {_p(k['posten_rechnung'])} |")
    return "\n".join(z)


def je_art(z: dict) -> str:
    return ", ".join(f"{a} {k}/{n}" for a, (n, k, _) in sorted(z["geheim"].items()))


# ---------------------------------------------------------------- Messen
def _cgroup() -> Path | None:
    try:
        rel = next(z for z in Path("/proc/self/cgroup").read_text().splitlines() if z.startswith("0::"))[3:]
        p = Path("/sys/fs/cgroup") / rel.lstrip("/")
        return p if (p / "memory.current").is_file() else None
    except (OSError, StopIteration):
        return None


def speicher() -> dict:
    """Stand der Speichergruppe in MiB, soweit es eine gibt."""
    p = _cgroup()
    if p is None:
        return {}
    stat = dict(z.split() for z in (p / "memory.stat").read_text().splitlines())
    aus = {"belegt": int((p / "memory.current").read_text()) // MiB, "anonym": int(stat["anon"]) // MiB,
           "oom_kill": int(next(z.split()[1] for z in (p / "memory.events").read_text().splitlines() if z.startswith("oom_kill ")))}
    if (p / "memory.peak").is_file():
        aus["spitze"] = int((p / "memory.peak").read_text()) // MiB
    return aus


def arbeite(auftrag: dict, abbrechen: bool = False, bei_start=None) -> dict:
    """Ein Lauf des Arbeitsprozesses. `abbrechen`: nach dem ersten Dokument hart beenden, wie wenn eine Frage kommt."""
    with tempfile.TemporaryFile() as fehler:
        t = time.monotonic()
        p = subprocess.Popen([os.environ.get("PII_PYTHON") or sys.executable, str(HIER / "pii_arbeiter.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=fehler)
        p.stdin.write(json.dumps(auftrag).encode())
        p.stdin.close()
        if bei_start:
            bei_start(p.pid)
        aus = {"spannen": [], "zeiten": []}
        for zeile in p.stdout:
            x = json.loads(zeile)
            if "bereit_s" in x:
                aus["laden_s"], aus["start_bis_bereit_s"] = x["bereit_s"], time.monotonic() - t
            elif "dokument" in x:
                aus["spannen"].append(x["spannen"])
                aus["zeiten"].append(x["s"])
                if abbrechen:
                    break
            else:
                aus["vmhwm_mib"] = x["vmhwm_kb"] // 1024 if x["vmhwm_kb"] else None
                break
        ende = time.monotonic()
        if abbrechen:
            p.kill()
        p.wait()
        aus["freigabe_ms"] = 1000 * (time.monotonic() - ende)
        p.stdout.close()
        if not abbrechen and (p.returncode or len(aus["spannen"]) != len(auftrag["dokumente"])):
            fehler.seek(0)
            raise SystemExit("Der Arbeitsprozess ist gescheitert: " + fehler.read().decode(errors="replace").strip()[-600:])
    return aus


def _auftrag(kandidat: str, ziel: Path, docs: list[dict]) -> dict:
    m = modell(kandidat)
    return {"art": m["art"], "ordner": str(ziel), "modell": m.get("modell", ""), "dokumente": [d["zeilen"] for d in docs], "threads": os.cpu_count()}


_MARKE = re.compile(r"\{\{(\w+)\|([^{}]*)\}\}")


def blind_laden(datei: Path) -> list[dict]:
    """Der ohne Kenntnis des Verfahrens geschriebene Satz: Angaben stehen als {{art|Text}} in der Zeile. „*“ bei Konto und Kennnummer füllt der Erfinder, damit keine Nummer im Repo steht."""
    aus = []
    for i, d in enumerate(json.loads(datei.read_text(encoding="utf-8"))):
        e = D.Erfinder(random.Random(f"blind-{i}"), d["land"])
        blatt = D.Blatt(d["art"], GESCHUETZTE_KLASSEN[0] if d["geschuetzt"] else "kaufmaennisch", d["land"])
        for zeile in d["zeilen"]:
            teile, ende = [], 0
            for m in _MARKE.finditer(zeile):
                art, wert = m.groups()
                if wert == "*":
                    wert = e.iban() if art == "konto" else e.steuernummer() if i % 2 else e.versicherung()
                teile += [zeile[ende:m.start()], D.G(art, wert)]
                ende = m.end()
            blatt.z(*teile, zeile[ende:])
        aus.append(blatt.d)
    return aus


def lauf(kandidat: str, ziel: Path, je: int, out: Path, blind: Path | None = None) -> dict:
    m = modell(kandidat)
    docs = D.satz(je)
    auftrag = _auftrag(kandidat, ziel, docs)
    vorher = speicher()
    a = arbeite(auftrag)
    nachher = speicher()
    abbruch = arbeite(auftrag, abbrechen=True)
    zeichen = sum(len(z) for d in docs for z in d["zeilen"])
    zeiten = sorted(a["zeiten"])
    datei = ziel / m.get("modell", "")
    erg = {"kandidat": kandidat, "lizenz": m["lizenz"], "herkunft": m["herkunft"], "dateien_mib": (datei.stat().st_size if m.get("modell") and datei.is_file() else m.get("bytes", 0)) // MiB, "rechner": _rechner(),
           "dokumente": len(docs), "zeichen": zeichen, "laden_s": round(a["laden_s"], 2), "start_bis_bereit_s": round(a["start_bis_bereit_s"], 2),
           "s_je_dokument_median": round(statistics.median(zeiten), 3), "s_je_dokument_p90": round(zeiten[int(0.9 * (len(zeiten) - 1))], 3), "s_je_1000_zeichen": round(1000 * sum(zeiten) / zeichen, 3),
           "arbeiter_vmhwm_mib": a.get("vmhwm_mib"), "gruppe_vorher": vorher, "gruppe_nachher": nachher, "freigabe_ende_ms": round(a["freigabe_ms"]), "freigabe_abbruch_ms": round(abbruch["freigabe_ms"]),
           "werte": {**varianten(docs, a["spannen"], 0.3 if m["art"] == "gliner" else 0.0), "C Freigabeliste, fehlerfrei eingeordnet (ohne Modell)": freigabeliste(docs)}}
    if blind:  # nur werten, nichts daran einstellen
        bl = blind_laden(blind)
        b = arbeite(_auftrag(kandidat, ziel, bl))
        erg["blind"] = {**varianten(bl, b["spannen"], 0.3 if m["art"] == "gliner" else 0.0), "C Freigabeliste, fehlerfrei eingeordnet (ohne Modell)": freigabeliste(bl)}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(bericht(erg))
    return erg


# ---------------------------------------------------------------- Neben dem Modellserver
class Messfuehler:
    """Alle 0,2 s: anteiliger Speicher (PSS) aller Prozesse dieses Laufs und der fest belegte Speicher der Gruppe; behalten wird die Spitze."""

    def __init__(self, baum, pss) -> None:
        self.baum, self.pss, self.spitze = baum, pss, {"pss_zusammen_mib": 0, "anonym_mib": 0}
        self.ende = threading.Event()
        self.faden = threading.Thread(target=self._miss, daemon=True)

    def _miss(self) -> None:
        while not self.ende.wait(0.2):
            summe = round(1024 * sum(self.pss(p) for p in self.baum(os.getpid())))
            self.spitze["pss_zusammen_mib"] = max(self.spitze["pss_zusammen_mib"], summe)
            self.spitze["anonym_mib"] = max(self.spitze["anonym_mib"], speicher().get("anonym", 0))

    def __enter__(self):
        self.faden.start()
        return self

    def __exit__(self, *_) -> None:
        self.ende.set()
        self.faden.join()


def neben(kandidat: str, ziel: Path, je: int, out: Path, einbetter: Path | None) -> dict:
    """Modellserver (4B) und Dienst laufen wie im Büro, dazu liest der Arbeitsprozess ein. Gemessen in der Speichergrenze, in der dieser Aufruf steht."""
    sys.path.insert(0, str(HIER.parents[1]))
    import mikro_fundstelle as W

    out.parent.mkdir(parents=True, exist_ok=True)
    auftrag = _auftrag(kandidat, ziel, D.satz(je))
    absatz = "Die Verwaltung prüft die eingegangenen Rechnungen, vergleicht die Beträge mit den Bestellungen und legt die Frist für die Zahlung fest. "

    def frage(nummer: int) -> float | None:
        body = json.dumps({"messages": [{"role": "user", "content": f"Anfrage {nummer}. " + absatz * 40 + "Fasse das in drei Sätzen zusammen."}], "max_tokens": 80, "temperature": 0, "cache_prompt": False,
                           "chat_template_kwargs": {"enable_thinking": False}}).encode()
        t = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{W.PORT}/v1/chat/completions", data=body, headers={"Content-Type": "application/json"}), timeout=900) as r:
                json.load(r)
        except (OSError, ValueError):
            return None  # der Modellserver antwortet nicht mehr: auch das ist ein Ergebnis
        return round(time.monotonic() - t, 1)

    server = W.Server(out.with_suffix(".server.log"))
    dienst = None
    try:
        with tempfile.TemporaryDirectory() as t, out.with_suffix(".dienst.log").open("wb") as protokoll:
            (Path(t) / "daten").mkdir()
            dienst = subprocess.Popen([sys.executable, "-m", "vyvy_core.dienst", "--host", "127.0.0.1", "--port", "8000", "--pack", "qwen3.5-4b", "--mandant", "live", "--frist", "600", "--nativ"],
                                      stdout=protokoll, stderr=subprocess.STDOUT, cwd=HIER.parents[1], env={**os.environ, "VYVY_SERVER_URL": f"http://127.0.0.1:{W.PORT}", "VYVY_DATEN": str(Path(t) / "daten")})
            for _ in range(120):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3):
                        break
                except OSError:
                    time.sleep(1)
            erg = {"kandidat": kandidat, "rechner": _rechner(), "modellserver": "Qwen3.5-4B Q4_K_M", "grenze": "3800 MiB ohne Auslagerung", "antwort_vorher_s": [frage(1), frage(2)], "lagen": {}}
            for lage in ("Server + Dienst + Arbeitsprozess", "dazu der Einbetter der Ordnersuche"):
                if lage.startswith("dazu") and einbetter is None:
                    continue
                vor = speicher().get("oom_kill", 0)
                m = Messfuehler(W._baum, W._pss)
                try:
                    with _einbetter(einbetter if lage.startswith("dazu") else None) as ein, m:
                        if ein:
                            for d in auftrag["dokumente"][:40]:
                                ein("\n".join(d)[:1800])
                        x = arbeite(auftrag)
                    ergebnis = {"arbeiter_vmhwm_mib": x.get("vmhwm_mib"), "dokumente_fertig": len(x["spannen"]), "s_je_dokument_median": round(statistics.median(x["zeiten"]), 3)}
                except (SystemExit, Exception) as e:  # zu wenig Speicher zeigt sich als Abbruch eines Prozesses
                    ergebnis = {"gescheitert": type(e).__name__}
                erg["lagen"][lage] = {**ergebnis, **m.spitze, "oom_kill": speicher().get("oom_kill", 0) - vor, "antwort_danach_s": frage(3 + len(erg["lagen"])), "dienst_laeuft": dienst.poll() is None}
                out.write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")  # jede Lage sofort sichern
            with contextlib.suppress(OSError):
                erg["server_gib"] = server.speicher()
            erg["gruppe"] = speicher()
    finally:
        if dienst:
            dienst.terminate()
        server.stopp()
    out.write_text(json.dumps(erg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("\n".join([f"### {kandidat}: neben Modellserver und Dienst", "", "```json", json.dumps(erg, ensure_ascii=False, indent=1), "```"]))
    return erg


@contextlib.contextmanager
def _einbetter(datei: Path | None):
    if datei is None:
        yield None
        return
    import ordner_einbetter

    from vyvy_core import ordner_index as I

    aufruf, arbeit = ordner_einbetter.server_aufruf()
    with I.Einbetter.festgelegt(aufruf, datei, arbeitsordner=arbeit, threads=os.cpu_count()).server() as ein:
        yield ein


def _rechner() -> str:
    try:
        cpu = next(z.split(":", 1)[1].strip() for z in Path("/proc/cpuinfo").read_text().splitlines() if z.startswith("model name"))
    except (OSError, StopIteration):
        cpu = "unbekannt"
    return f"{cpu}, {os.cpu_count()} Threads"


def bericht(e: dict) -> str:
    kopf = {k: v for k, v in e.items() if k not in ("werte", "blind")}
    arten = "\n".join(f"- {name}: {je_art(v)}" for name, v in e["werte"].items() if name in ("A Modell + Namen im ganzen Dokument", "A + Prüfziffer auch IBAN"))
    text = "\n".join([f"### {e['kandidat']}", "", "```json", json.dumps(kopf, ensure_ascii=False, indent=1), "```", "", tabelle(e["werte"]), "", "Nicht vollständig geschwärzt je Art:", arten])
    if "blind" in e:
        text += "\n\n#### Blinder Satz (ohne Kenntnis des Verfahrens geschrieben)\n\n" + tabelle(e["blind"]) + "\n\nNicht vollständig geschwärzt je Art:\n" + "\n".join(
            f"- {name}: {je_art(v)}" for name, v in e["blind"].items() if name in ("A Modell + Namen im ganzen Dokument", "A + Prüfziffer auch IBAN"))
    return text


def gesamt(aus: Path) -> str:
    alle = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(aus.rglob("*.json"))]
    docs = [d for d in alle if "kandidat" in d and "lagen" not in d]
    z = ["| Modell | Datei MiB | Spitze Arbeitsprozess MiB | Spitze Gruppe allein MiB | Laden s | s je Dokument (Median, p90) | Freigabe Ende / Abbruch ms |", "|---|---|---|---|---|---|---|"]
    for d in docs:
        z.append(f"| {d['kandidat']} | {d['dateien_mib']} | {d['arbeiter_vmhwm_mib']} | {d['gruppe_nachher'].get('spitze', '–')} | {d['laden_s']} | {d['s_je_dokument_median']}, {d['s_je_dokument_p90']} | "
                 f"{d['freigabe_ende_ms']} / {d['freigabe_abbruch_ms']} |")
    z += ["", "| Modell | Lage neben dem Modellserver | Spitze PSS aller Prozesse MiB | fest belegt MiB | Arbeitsprozess MiB | fertig | oom_kill | Antwort vorher / danach s |", "|---|---|---|---|---|---|---|---|"]
    for d in (d for d in alle if "lagen" in d):
        for lage, x in d["lagen"].items():
            z.append(f"| {d['kandidat']} | {lage} | {x.get('pss_zusammen_mib')} | {x.get('anonym_mib')} | {x.get('arbeiter_vmhwm_mib', 'gescheitert')} | {x.get('dokumente_fertig', 0)} | {x.get('oom_kill')} | "
                     f"{d['antwort_vorher_s'][-1]} / {x.get('antwort_danach_s')} |")
    werte = {f"{d['kandidat']}: {name}": v for d in docs for name, v in d["werte"].items() if not name.startswith("C ")}
    if docs:
        werte["C Freigabeliste, fehlerfrei eingeordnet (ohne Modell)"] = docs[0]["werte"]["C Freigabeliste, fehlerfrei eingeordnet (ohne Modell)"]
    return "\n".join(z) + "\n\n" + tabelle(werte)


# ---------------------------------------------------------------- Abgleich und Pakete
def abgleich(kandidat: str, ziel: Path, faelle: int = 40) -> str:
    """Stimmt die eigene Ansteuerung mit der Bibliothek überein? Ausgegeben wird nur der Anteil gleicher Funde."""
    from gliner import GLiNER

    m = modell(kandidat)
    bib = GLiNER.from_pretrained(str(ziel), load_onnx_model=True, onnx_model_file=m["modell"])
    eigen = A.Gliner(ziel, m["modell"], os.cpu_count() or 2)
    gemeinsam = alle = 0
    for d in D.satz(faelle // len(D.BAUARTEN)):
        for text, _ in A.bloecke(d["zeilen"], eigen.max_worte):
            a = {(s, e, art) for s, e, art, w in eigen.finde(text) if w > 0.3}
            b = {(x["start"], x["end"], A.GLINER_KLASSEN[x["label"]]) for x in bib.predict_entities(text, eigen.klassen, threshold=0.3)}
            gemeinsam += len(a & b)
            alle += len(a | b)
    return f"Abgleich mit der Bibliothek ({kandidat}): {gemeinsam} von {alle} Funden gleich."


def vergleich(ziel: Path, gegen: Path, gegen_modell: str, modell_datei: str) -> str:
    """Zwei GLiNER-Dateien an denselben Dokumenten: Anteil gleicher Funde ab Schwelle 0,3."""
    docs = [d["zeilen"] for d in D.satz(4)]
    a, b = (arbeite({"art": "gliner", "ordner": str(o), "modell": m, "dokumente": docs, "threads": os.cpu_count()})["spannen"] for o, m in ((ziel, modell_datei), (gegen, gegen_modell)))
    mengen = [{(i, *s[:4]) for i, sp in enumerate(x) for s in sp if s[4] >= 0.3} for x in (a, b)]
    return f"Gleiche Funde: {len(mengen[0] & mengen[1])} von {len(mengen[0] | mengen[1])}."


def pakete() -> str:
    from importlib import metadata

    z = ["| Paket | Version | Lizenzangabe | mitgelieferte Bibliotheken |", "|---|---|---|---|"]
    for d in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        md = d.metadata
        lizenz = md.get("License-Expression") or "; ".join(c.split(" :: ")[-1] for c in md.get_all("Classifier", []) if c.startswith("License ::")) or (md.get("License") or "?").split("\n")[0][:60]
        libs = sorted({Path(str(f)).name.split("-")[0].split(".so")[0] for f in d.files or [] if ".libs/" in str(f)})
        z.append(f"| {md['Name']} | {d.version} | {lizenz} | {', '.join(libs)} |")
    return "\n".join(z)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("was", choices=("laden", "lauf", "neben", "vergleich", "abgleich", "pakete", "gesamt"))
    ap.add_argument("kandidat", nargs="?")
    ap.add_argument("--ziel", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--aus", type=Path)
    ap.add_argument("--je", type=int, default=20, help="Dokumente je Bauart")
    ap.add_argument("--gegen", type=Path)
    ap.add_argument("--einbetter", type=Path)
    ap.add_argument("--blind", type=Path)
    a = ap.parse_args(argv)
    if a.was == "laden":
        laden(a.kandidat, a.ziel)
    elif a.was == "lauf":
        lauf(a.kandidat, a.ziel, a.je, a.out, a.blind)
    elif a.was == "neben":
        neben(a.kandidat, a.ziel, a.je, a.out, a.einbetter)
    elif a.was == "vergleich":
        print(vergleich(a.ziel, a.gegen, modell("gliner-multi")["modell"], modell(a.kandidat)["modell"]))
    elif a.was == "abgleich":
        print(abgleich(a.kandidat, a.ziel))
    elif a.was == "pakete":
        print(pakete())
    else:
        print(gesamt(a.aus))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
