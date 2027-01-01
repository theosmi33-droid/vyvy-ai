"""Die Messung für den echten 8-GB-PC: 40 Fragen an erfundene Unterlagen, darunter Scans, mit Zeit je Anfrage und Speicherspitze. Erst einzeln je Datei (Kriterium 1.9),
dann, wenn die Ordnersuche eingerichtet ist, dieselben Unterlagen als freigegebener Ordner durch den laufenden Dienst (Stufe 2).

    „Vyvy messen.cmd“  ->  python -m vyvy_core.paketstart --messen

Gelesen wird wie im Produkt (vyvy_core/mikro_lesen.py, freigegeben), gewählt werden wörtliche Zeilen (vyvy_core/mikro_fundstelle.py). Die Unterlagen entstehen hier, eigene Dateien des Rechners werden nicht angefasst.
Gemessen wird der Arbeitsspeicher aller Vyvy-Prozesse zusammen, ohne Browser. Der Bericht nennt Prozessor, Speicher und Windows-Fassung, keine Namen. Ein Messwert ist keine Freigabe und kein Nachweis der Richtigkeit."""
from __future__ import annotations

import argparse
import ctypes
import datetime
import hashlib
import json
import math
import os
import platform
import random
import sys
import tempfile
import threading
import time
import urllib.error
from pathlib import Path

from . import mikro_fundstelle as MF
from . import mikro_lesen as ML
from .llm import LlamaServer

MIB = 1 << 20
GRENZE_MIB, P90_S, MAX_S = 3800, 60.0, 120.0  # Kriterium 1.9
NAMEN = ("Nordlicht Elektro GmbH", "Bäckerei Sonnleitner KG", "Tischlerei Aumüller OG", "Gartenbau Weißhaupt GmbH", "Praxisbedarf Lindner AG", "Reinigung Grünberg GmbH")
ORTE = ("80331 München", "4020 Linz", "8400 Winterthur", "04109 Leipzig", "6020 Innsbruck", "3011 Bern")
FUELLSATZ = "Die Parteien stimmen Änderungen schriftlich ab und bewahren die Unterlagen geordnet auf; Abweichungen werden vor der Ausführung besprochen."


def unterlagen(ordner: Path, saat: int = 2027, eindeutig: bool = False) -> list[dict]:
    """Zehn erfundene Dokumente mit je vier Fragen; `soll` ist der Wert, der in einer gezeigten Zeile stehen muss, `None` heißt: steht nicht darin.

    Mit `eindeutig` nennt jede Frage, welche Unterlage gemeint ist: Liegen alle in einem Ordner, gäbe es sonst je Frage zwei richtige Antworten."""
    z = random.Random(saat)
    betrag = lambda: f"{z.randint(1, 9)}.{z.randint(100, 999)},{z.randint(10, 99)} EUR"  # noqa: E731
    tag = lambda: f"{z.randint(1, 28):02d}.{z.randint(1, 12):02d}.2027"  # noqa: E731
    nummer = lambda k: f"{k}-2027-{z.randint(100, 999)}"  # noqa: E731
    faelle: list[dict] = []

    def fall(name: str, art: str, zeilen: list[str], fragen: list[tuple[str, str | None]], bezug: str | tuple[str, ...] = "") -> None:
        pfad = ordner / name
        {"docx": _docx, "pdf": _pdf, "scan": _scan}[art](pfad, zeilen)
        je = bezug if isinstance(bezug, tuple) else (bezug,) * len(fragen)
        faelle.extend({"datei": pfad, "art": art, "frage": f"{f[:-1]} {b}?" if eindeutig and b else f, "soll": s} for (f, s), b in zip(fragen, je))

    for k, art in enumerate(("pdf", "scan"), 1):
        nr, summe, faellig, firma = nummer("RE"), betrag(), tag(), z.choice(NAMEN)
        fall(f"rechnung_{k}.pdf", art, [firma, z.choice(ORTE), f"Rechnung Nr. {nr}", "Wartung der Anlage im dritten Quartal", f"Gesamtbetrag inkl. Umsatzsteuer: {summe}", f"Zahlbar ohne Abzug bis {faellig}"],
             [("Wie hoch ist der Gesamtbetrag?", summe), ("Bis wann ist zu zahlen?", faellig), ("Wie lautet die Rechnungsnummer?", nr), ("Welcher Skontosatz gilt?", None)],
             (f"laut Rechnung {nr}", f"bei Rechnung {nr}", f"der Rechnung über {summe}", f"für Rechnung {nr}"))
    for k, art in enumerate(("docx", "docx"), 1):
        summe, gilt, frist, nr = betrag(), tag(), z.randint(2, 6), nummer("AN")
        fall(f"angebot_{k}.docx", art, [f"Angebot Nr. {nr}", z.choice(NAMEN), "Lieferung und Montage von zwölf Regalen", f"Angebotssumme netto: {summe}", f"Dieses Angebot gilt bis {gilt}", f"Lieferzeit: {frist} Wochen ab Auftrag"],
             [("Wie hoch ist die Angebotssumme?", summe), ("Wie lange gilt das Angebot?", gilt), ("Wie lang ist die Lieferzeit?", f"{frist} Wochen"), ("Wie hoch ist die Anzahlung?", None)], f"beim Angebot {nr}")
    for k, laenge in enumerate((24, 34), 1):  # Absätze; beide passen in die Obergrenze einer Auswahl (mikro_fundstelle.MAX_ZEICHEN)
        miete, kaution, monate, beginn = betrag(), betrag(), z.randint(3, 9), tag()
        kern = [f"Mietbeginn ist der {beginn}.", f"Die monatliche Miete beträgt {miete}.", f"Die Kaution beträgt {kaution}.", f"Die Kündigungsfrist beträgt {monate} Monate zum Quartalsende."]
        fuell = [f"§ {i}. {FUELLSATZ}" for i in range(1, laenge)]
        for i, satz in enumerate(kern):
            fuell.insert((i + 1) * len(fuell) // 5, satz)
        objekt = ("Lagerhalle Nord", "Büroetage Süd")[k - 1]
        fall(f"mietvertrag_{k}.docx", "docx", ["Mietvertrag über Gewerberäume", *([f"Mietobjekt: {objekt}"] if eindeutig else []), z.choice(ORTE), *fuell],
             [("Welche Kündigungsfrist gilt?", f"{monate} Monate"), ("Wie hoch ist die monatliche Miete?", miete), ("Wann beginnt das Mietverhältnis?", beginn), ("Wer trägt die Kosten der Schneeräumung?", None)],
             f"für das Mietobjekt {objekt}")
    for k, art in enumerate(("scan", "pdf"), 1):
        nr, liefer, menge, firma = nummer("LS"), tag(), z.randint(3, 40), z.choice(NAMEN)
        fall(f"lieferschein_{k}.pdf", art, [f"Lieferschein {nr}", firma, f"Lieferdatum: {liefer}", f"Geliefert: {menge} Kartons Kopierpapier", "Empfang ohne Beanstandung bestätigt", z.choice(ORTE)],
             [("Wann wurde geliefert?", liefer), ("Wie viele Kartons wurden geliefert?", f"{menge} Kartons"), ("Wie lautet die Lieferscheinnummer?", nr), ("Wie hoch ist der Warenwert?", None)],
             (f"laut Lieferschein {nr}", f"laut Lieferschein {nr}", f"für die Lieferung vom {liefer}", f"beim Lieferschein {nr}"))
    for k in (1, 2):
        termin, frist, budget = tag(), tag(), betrag()
        standort = ("Nord", "Süd")[k - 1]
        fall(f"protokoll_{k}.docx", "docx", ["Protokoll Jour fixe", *([f"Standort {standort}"] if eindeutig else []), f"Die Heizung wird am {termin} gewartet.", f"Die Angebote für die Fenster liegen bis {frist} vor.", f"Für den Umbau sind {budget} freigegeben.", *[FUELLSATZ] * 6],
             [("Wann wird die Heizung gewartet?", termin), ("Bis wann liegen die Angebote vor?", frist), ("Welches Budget ist freigegeben?", budget), ("Wer führt beim nächsten Mal das Protokoll?", None)],
             f"am Standort {standort}")
    return faelle


def _docx(pfad: Path, zeilen: list[str]) -> None:
    import docx

    d = docx.Document()
    for z in zeilen:
        d.add_paragraph(z)
    d.save(pfad)


def _pdf(pfad: Path, zeilen: list[str]) -> None:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(pfad), pagesize=(595, 842))
    for i, z in enumerate(zeilen):
        c.drawString(60, 780 - 22 * i, z)
    c.save()


def _scan(pfad: Path, zeilen: list[str]) -> None:
    """Eine Seite als Bild ohne Textschicht: Sie muss durch die Texterkennung."""
    import reportlab
    from PIL import Image, ImageDraw, ImageFont

    schrift = ImageFont.truetype(str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"), 38)
    bild = Image.new("L", (1654, 2339), 255)
    zeichnen = ImageDraw.Draw(bild)
    for i, z in enumerate(zeilen):
        zeichnen.text((140, 200 + 90 * i), z, font=schrift, fill=0)
    bild.save(pfad, "PDF", resolution=200)


# ---------------------------------------------------------------- Speicher
def prozesse() -> dict[int, int]:
    """{Kennung: Elternkennung} aller Prozesse."""
    if os.name != "nt":
        aus = {}
        for p in Path("/proc").glob("[0-9]*"):
            try:
                aus[int(p.name)] = int((p / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
        return aus
    from ctypes import wintypes

    class Eintrag(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Eintrag)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    bild = k.CreateToolhelp32Snapshot(2, 0)
    e = Eintrag(dwSize=ctypes.sizeof(Eintrag))
    aus, weiter = {}, k.Process32FirstW(bild, ctypes.byref(e))
    while weiter:
        aus[e.th32ProcessID] = e.th32ParentProcessID
        weiter = k.Process32NextW(bild, ctypes.byref(e))
    k.CloseHandle(bild)
    return aus


def speicher(pid: int) -> tuple[int, int]:
    """(Arbeitssatz, privat belegt) eines Prozesses in Bytes; (0, 0), wenn er schon weg ist."""
    if os.name != "nt":
        try:
            werte = {z.split(":")[0]: int(z.split()[1]) * 1024 for z in Path(f"/proc/{pid}/status").read_text().splitlines() if z.startswith(("VmRSS:", "RssAnon:"))}
        except (OSError, ValueError, IndexError):
            return 0, 0
        return werte.get("VmRSS", 0), werte.get("RssAnon", 0)
    from ctypes import wintypes

    class Zaehler(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), *[(n, ctypes.c_size_t) for n in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Zaehler), wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    griff = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        return 0, 0
    z = Zaehler(cb=ctypes.sizeof(Zaehler))
    da = k.K32GetProcessMemoryInfo(griff, ctypes.byref(z), z.cb)
    k.CloseHandle(griff)
    return (z.WorkingSetSize, z.PrivateUsage) if da else (0, 0)


def rechner_speicher() -> tuple[int, int]:
    """(eingebaut, gerade verfügbar) in Bytes."""
    if os.name != "nt":
        try:
            werte = {z.split(":")[0]: int(z.split()[1]) * 1024 for z in Path("/proc/meminfo").read_text().splitlines()}
        except (OSError, ValueError, IndexError):
            return 0, 0
        return werte.get("MemTotal", 0), werte.get("MemAvailable", 0)

    class Stand(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32), *[(n, ctypes.c_uint64) for n in (
            "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]]

    s = Stand(dwLength=ctypes.sizeof(Stand))
    ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(s))
    return s.ullTotalPhys, s.ullAvailPhys


def baum(wurzel: int, alle: dict[int, int] | None = None) -> set[int]:
    alle = prozesse() if alle is None else alle
    drin, mehr = {wurzel}, True
    while mehr:
        neu = {p for p, eltern in alle.items() if eltern in drin and p not in drin}
        drin |= neu
        mehr = bool(neu)
    return drin


class Waechter:
    """Fragt den Speicher aller Vyvy-Prozesse alle halbe Sekunde ab und behält die Spitzen."""

    def __init__(self, wurzel: int):
        self.wurzel, self.satz, self.privat, self.frei = wurzel, 0, 0, None
        self._ende = threading.Event()
        self._faden = threading.Thread(target=self._lauf, daemon=True)

    def nimm(self) -> None:
        werte = [speicher(p) for p in baum(self.wurzel)]
        self.satz = max(self.satz, sum(w for w, _ in werte))
        self.privat = max(self.privat, sum(p for _, p in werte))
        _, frei = rechner_speicher()
        self.frei = frei if self.frei is None else min(self.frei, frei)

    def _lauf(self) -> None:
        while not self._ende.wait(0.5):
            self.nimm()

    def __enter__(self):
        self.nimm()
        self._faden.start()
        return self

    def __exit__(self, *_):
        self._ende.set()
        self._faden.join(5)


# ---------------------------------------------------------------- Lauf und Bericht
def prozessor() -> str:
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    return platform.processor() or platform.machine()


def paketkennung() -> str:
    datei = Path(__file__).resolve().parents[2] / "MANIFEST.json"
    return hashlib.sha256(datei.read_bytes()).hexdigest()[:16] if datei.is_file() else "ohne Paket"


def werte(anfragen: list[dict], soll_zahl: int, satz: int, privat: int, frei: int) -> dict:
    zeiten = sorted(a["sekunden"] for a in anfragen)
    gut = [a for a in anfragen if not a["abbruch"]]
    p90 = zeiten[math.ceil(0.9 * len(zeiten)) - 1] if zeiten else 0.0
    d = {"anfragen": soll_zahl, "ohne_abbruch": len(gut), "arbeitssatz_mib": satz // MIB, "privat_mib": privat // MIB, "frei_min_mib": frei // MIB,
         "median_s": round(zeiten[len(zeiten) // 2], 1) if zeiten else 0.0, "p90_s": round(p90, 1), "laengste_s": round(zeiten[-1], 1) if zeiten else 0.0,
         "gezeigt": sum(a["treffer"] for a in gut if a["enthalten"]), "enthalten": sum(a["enthalten"] for a in anfragen),
         "nichts_gezeigt": sum(a["treffer"] for a in gut if not a["enthalten"]), "nicht_enthalten": sum(not a["enthalten"] for a in anfragen)}
    d["kriterium_1_9"] = {"40 ohne Abbruch": len(gut) == soll_zahl == len(anfragen), f"Speicher höchstens {GRENZE_MIB} MiB": d["arbeitssatz_mib"] <= GRENZE_MIB,
                          f"90 % höchstens {P90_S:.0f} s": d["p90_s"] <= P90_S, f"keine über {MAX_S:.0f} s": d["laengste_s"] <= MAX_S}
    return d


def nur_zeilen(text: str) -> str:
    return "\n".join(z for z in text.split("\n") if z.startswith("  "))  # nur die wörtlichen Zeilen, nicht die Hinweise


def bericht(doc: dict) -> str:
    w, r = doc["werte"], doc["rechner"]
    zeilen = [f"Vyvy-Messung vom {doc['datum']}, Paket {doc['paket']}", f"Rechner: {r['prozessor']}, {r['kerne']} Kerne, {r['speicher_mib']} MiB, {r['windows']}",
              "40 Fragen an erfundene Unterlagen, darunter Scans. Kein Nachweis der Richtigkeit und keine Freigabe.", "",
              f"Anfragen ohne Abbruch: {w['ohne_abbruch']} von {w['anfragen']}", f"Speicherspitze aller Vyvy-Prozesse: {w['arbeitssatz_mib']} MiB (privat belegt: {w['privat_mib']} MiB)",
              f"Kleinster freier Arbeitsspeicher des Rechners: {w['frei_min_mib']} MiB", f"Zeit je Anfrage: Median {w['median_s']} s, 90 % unter {w['p90_s']} s, längste {w['laengste_s']} s",
              f"Nötige Zeile gezeigt: {w['gezeigt']} von {w['enthalten']}; bei nicht enthaltenen nichts gezeigt: {w['nichts_gezeigt']} von {w['nicht_enthalten']}", "", "Kriterium 1.9:"]
    zeilen += [f"  {'erfüllt     ' if ok else 'NICHT erfüllt'}  {name}" for name, ok in w["kriterium_1_9"].items()]
    o = doc.get("ordner") or {}
    zeilen += ["", "Ordnersuche (Stufe 2), dieselben Unterlagen als freigegebener Ordner:"]
    if "werte" in o:
        v = o["werte"]
        zeilen += [f"  Eingelesen in {o['einlesen_s']} s. {o['stand']}", f"  Anfragen ohne Abbruch: {v['ohne_abbruch']} von {v['anfragen']}",
                   f"  Speicherspitze samt Einlesen und Suche: {v['arbeitssatz_mib']} MiB (privat belegt: {v['privat_mib']} MiB), höchstens {GRENZE_MIB} MiB: {'ja' if v['arbeitssatz_mib'] <= GRENZE_MIB else 'NEIN'}",
                   f"  Zeit je Anfrage: Median {v['median_s']} s, 90 % unter {v['p90_s']} s, längste {v['laengste_s']} s",
                   f"  Nötige Zeile gezeigt: {v['gezeigt']} von {v['enthalten']}; bei nicht enthaltenen nichts gezeigt: {v['nichts_gezeigt']} von {v['nicht_enthalten']}"]
    else:
        zeilen += [f"  {o.get('fehler') or 'nicht gemessen'}"]
    tabelle = lambda eintraege: ["Nr.  Art    Ergebnis      Sekunden"] + [f"{a['nr']:>3}  {a['art']:<5}  {a['status']:<12}  {a['sekunden']:>7}" for a in eintraege]  # noqa: E731
    zeilen += ["", "Einzeln je Datei", *tabelle(doc["anfragen"])]
    if o.get("anfragen"):
        zeilen += ["", "Ordnersuche", *tabelle(o["anfragen"])]
    return "\n".join(zeilen) + "\n"


def schreibe(doc: dict, ziel: Path) -> None:
    """Nach jeder Anfrage: Auch ein Abbruch mittendrin hinterlässt Zahlen."""
    (ziel / f"messung_{doc['datum']}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    (ziel / f"messung_{doc['datum']}.txt").write_text(bericht(doc), encoding="utf-8-sig")


def messe(modell, ziel: Path, wurzel: int, sage=print, faelle_aus=unterlagen) -> dict:
    ziel.mkdir(parents=True, exist_ok=True)
    stempel = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    heute = datetime.date.today().isoformat()
    doc = {"datum": stempel, "paket": paketkennung(), "anfragen": [],
           "rechner": {"prozessor": prozessor(), "kerne": os.cpu_count(), "speicher_mib": rechner_speicher()[0] // MIB, "windows": platform.platform()}}
    with tempfile.TemporaryDirectory() as t:
        faelle = faelle_aus(Path(t))
        with Waechter(wurzel) as w:
            for nr, f in enumerate(faelle, 1):
                t0 = time.monotonic()
                status, text, abbruch = "fehler", "", True
                try:
                    u = ML.lies([f["datei"]], freigegeben=True)
                    e = MF.antworte(modell, u, f["frage"], [], heute)
                    status, text, abbruch = e.status, e.text, e.status in ("modellfehler", "zeit")
                except Exception as fehler:  # noqa: BLE001  jede Anfrage zählt, auch die gescheiterte
                    status = type(fehler).__name__
                sekunden = round(time.monotonic() - t0, 2)
                gezeigt = nur_zeilen(text)
                treffer = f["soll"] in gezeigt if f["soll"] is not None else status == "keine"
                doc["anfragen"].append({"nr": nr, "art": f["art"], "status": status, "sekunden": sekunden, "abbruch": abbruch, "enthalten": f["soll"] is not None, "treffer": bool(treffer)})
                sage(f"  Anfrage {nr} von {len(faelle)}: {status}, {sekunden} s")
                w.nimm()
                doc["werte"] = werte(doc["anfragen"], len(faelle), w.satz, w.privat, w.frei or 0)
                schreibe(doc, ziel)
    return doc


def sitzung(url: str) -> dict:
    from . import paketstart as PS

    return {"X-Vyvy-Sitzung": PS.rufe(url, "/v1/sitzung", {})["sitzung"]}


def messe_ordner(doc: dict, url: str, ordner: Path, ziel: Path, wurzel: int, sage=print, faelle_aus=unterlagen, frist_s: float = 1800.0) -> None:
    """Die Unterlagen in den eigenen Messordner legen, freigeben, einlesen lassen und über den Dienst fragen; das Ergebnis steht in doc["ordner"]."""
    from . import paketstart as PS

    faelle = faelle_aus(ordner, eindeutig=True)
    kopf = sitzung(url)
    o = doc["ordner"] = {"anfragen": []}
    with Waechter(wurzel) as w:
        t0 = time.monotonic()
        PS.rufe(url, "/v1/ordner/freigabe", {"ordner": ".", "bestaetigt": True}, kopf)
        sage("  Ordner wird eingelesen …")
        o["stand"] = PS.warte_eingelesen(url, kopf, frist_s)["stand"]
        o["einlesen_s"] = round(time.monotonic() - t0)
        for nr, f in enumerate(faelle, 1):
            status, text, abbruch = "fehler", "", True
            while True:
                t0 = time.monotonic()
                try:
                    a = PS.rufe(url, "/v1/ordner", {"frage": f["frage"]}, kopf)
                    status, text, abbruch = a["status"], a["text"], a["status"] in ("modellfehler", "zeit")
                except urllib.error.HTTPError as fehler:
                    if fehler.code == 429:  # Grenze je Sitzung und Minute: warten, ohne die Zeit mitzuzählen
                        time.sleep(json.loads(fehler.read() or b"{}").get("wiederholen_in_s", 3))
                        continue
                    status = f"HTTP {fehler.code}"
                except Exception as fehler:  # noqa: BLE001  jede Anfrage zählt, auch die gescheiterte
                    status = type(fehler).__name__
                break
            sekunden = round(time.monotonic() - t0, 2)
            treffer = f["soll"] in nur_zeilen(text) if f["soll"] is not None else status == "keine"
            o["anfragen"].append({"nr": nr, "art": f["art"], "status": status, "sekunden": sekunden, "abbruch": abbruch, "enthalten": f["soll"] is not None, "treffer": bool(treffer)})
            sage(f"  Ordnerfrage {nr} von {len(faelle)}: {status}, {sekunden} s")
            w.nimm()
            o["werte"] = werte(o["anfragen"], len(faelle), w.satz, w.privat, w.frei or 0)
            del o["werte"]["kriterium_1_9"]  # gilt den einzelnen Dateien
            schreibe(doc, ziel)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="40 Anfragen messen (läuft über vyvy_core.paketstart --messen)")
    ap.add_argument("--server", required=True, help="laufender Modellserver auf diesem Rechner")
    ap.add_argument("--aus", type=Path, required=True)
    ap.add_argument("--wurzel", type=int, default=os.getpid(), help="Prozess, dessen Speicher samt Kindern zählt")
    ap.add_argument("--dienst", help="laufender Dienst mit Ordnersuche auf diesem Rechner")
    ap.add_argument("--ordner", type=Path, help="der eigene Messordner dieses Dienstes")
    a = ap.parse_args(argv)
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace", line_buffering=True)
    from . import paketstart as PS

    if a.dienst:  # Freigabe und Index von einem früheren Lauf zuerst weg: sonst liest der Dienst während der ersten Phase
        PS.rufe(a.dienst, "/v1/ordner/widerruf", {}, sitzung(a.dienst))
    doc = messe(LlamaServer(a.server, MF.FRIST_S), a.aus, a.wurzel)
    if a.dienst:
        try:
            messe_ordner(doc, a.dienst, a.ordner, a.aus, a.wurzel)
        except (PS.Abbruch, OSError) as e:
            doc["ordner"] = {**doc.get("ordner", {}), "fehler": f"Abgebrochen: {e}"}
            doc["ordner"].pop("werte", None)
    schreibe(doc, a.aus)
    print("\n" + bericht(doc).split("\nEinzeln je Datei")[0])
    print(f"Bericht: {a.aus / ('messung_' + doc['datum'] + '.txt')}")
    o = doc.get("ordner", {})
    gut = doc["werte"]["ohne_abbruch"] == doc["werte"]["anfragen"] and (not a.dienst or ("werte" in o and o["werte"]["ohne_abbruch"] == o["werte"]["anfragen"]))
    return 0 if gut else 1


if __name__ == "__main__":
    sys.exit(main())
