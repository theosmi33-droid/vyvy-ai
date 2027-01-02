"""Test der Fundstellen-Auswahl (vyvy_core/mikro_fundstelle.py): Stichwortsuche ohne Modell gegen das Modell mit JSON-Schema, an den 27 bekannten Aufgaben oder am 200er-Satz.

    python tools/live/mikro_fundstelle.py pruefe --satz 27|200                       Soll-Zeilen gegen die gelesenen Dateien prüfen
    python tools/live/mikro_fundstelle.py einsetzen                                  nur im Prüflauf auf GitHub; danach live.py einrichten
    python tools/live/mikro_fundstelle.py lauf --satz 27|200 --stufe stichwort|qwen --out x.json
    python tools/live/mikro_fundstelle.py speicher --out x.json                      Modellserver, Dienst und Texterkennung zusammen
    python tools/live/mikro_fundstelle.py auswerten --satz 27|200 x.json …

Mit `--satz basis`: die zurückgehaltenen erzeugten Unterlagen (training/buero_daten.py), als Vorher-Wert für ein späteres Training.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

from vyvy_core import mikro_fundstelle as MF  # noqa: E402

PRUEFSTAND = ROOT / "research" / "acceptance" / "pruefstand"
SOLL = {"27": PRUEFSTAND / "fundstelle_zeilen.json", "200": PRUEFSTAND / "zeilenwahl200_soll.json"}
SATZ200 = PRUEFSTAND / "zeilenwahl200.json"
#: fest gepinnt wie im Matrix-Lauf 52010738396 (Zweig lokal/ram-klassen-matrix, core/model_registry.json)
MODELLE = {
    "qwen": {"repo": "unsloth/Qwen3.5-4B-GGUF", "revision": "e87f176479d0855a907a41277aca2f8ee7a09523", "datei": "Qwen3.5-4B-Q4_K_M.gguf", "bytes": 2740937888,
             "sha256": "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4", "lizenz": "Apache-2.0"},
}
KONTEXT = 4096  # die 27 Fälle brauchen unter 1000 Token; ein Büroschreiben von wenigen Seiten passt
PORT = 8080


def _lies(dateien: list[dict]) -> list[dict]:
    """Der Leseweg der Messungen vom 27.12.2026 (ohne Tabellen-Sperre, Lesen wie der Kern): nur damit sie nachvollziehbar bleiben. Das Produkt liest mit vyvy_core/mikro_lesen.py."""
    import pruefstand as P

    from vyvy_core.fundstelle import _zeilen

    return [z for z in _zeilen({g["datei"]: g["text"] for g in P.lies(dateien)}) if not z["text"].startswith("Hinweis zur Prüfung (Texterkennung)")]


BASIS_ANZAHL = 400  # auf der CPU rund 100 Minuten
BASIS_AB = 10_000  # die Unterlagen ab 0 sind nach Lauf 52421689687 angesehen worden
FRISCH_AB = 20_000  # nach einem Training gemessen; diese Unterlagen hat noch niemand angesehen


def basis(ab: int = BASIS_AB) -> tuple[list[dict], dict]:
    """Der zurückgehaltene Teil der erzeugten Unterlagen (training/buero_daten.py): Aufgaben und Soll, jedes Mal gleich."""
    sys.path.insert(0, str(ROOT / "training"))
    import buero_daten

    daten, _ = buero_daten.erzeuge("pruefung", BASIS_ANZAHL, ab=ab)
    soll = {x["aufgabe"]["id"]: {"noetig": [n for n in x["soll"] if n not in x["fortsetzung"]], "erlaubt": x["fortsetzung"], "beantwortbar": bool(x["soll"]), "art": x["art"]} for x in daten}
    return [x["aufgabe"] for x in daten], soll


def aufgaben(satz: str = "27") -> list[dict]:
    """Je Aufgabe: Kennung, die wählbaren Zeilen, Frage, frühere Fragen. Für 27: nur die in aufgaben.json genannten Sätze."""
    if satz == "basis":
        return basis()[0]
    if satz == "frisch":
        return basis(FRISCH_AB)[0]
    aus = []
    if satz == "200":
        doc = json.loads(SATZ200.read_text(encoding="utf-8"))
        for fall in doc["faelle"]:
            z = _lies(fall["dateien"])
            aus += [{"id": f["id"], "zeilen": z, "frage": f["text"], "davor": f.get("davor", []), "heute": doc["heute"]} for f in fall["fragen"]]
        return aus
    import pruefstand as P

    liste, faelle = P.lade()
    for fall, auf in faelle:
        eigene = [a for a in auf if a["art"] == "fundstelle"]
        if not eigene:
            continue
        z = _lies(fall["dateien"])
        for a in eigene:
            k = int(a["id"].rsplit("-", 1)[1])
            fragen = [f["text"] for f in fall["fragen"][:k]]
            aus.append({"id": a["id"], "beantwortbar": a["beantwortbar"], "stellen": [s["text"] for s in a["stellen"]], "zeilen": z, "frage": fragen[-1], "davor": fragen[:-1], "heute": liste["heute"]})
    return aus


def pruefe(liste: list[dict], soll: dict) -> None:
    """Die Soll-Zeilen gehören zu dem, was gelesen wurde: sonst wird nicht gemessen."""
    norm = lambda t: re.sub(r"\s+", " ", t).strip()  # noqa: E731
    fehler = []
    if sorted(a["id"] for a in liste) != sorted(soll):
        fehler.append("Aufgabenliste und Soll-Zeilen nennen nicht dieselben Kennungen")
    for a in liste:
        s = soll.get(a["id"], {"noetig": [], "erlaubt": []})
        if not all(1 <= n <= len(a["zeilen"]) for n in s["noetig"] + s["erlaubt"]) or bool(s["noetig"]) != bool(a.get("beantwortbar", s.get("beantwortbar"))):
            fehler.append(f"{a['id']}: Nummern passen nicht zur Aufgabe")
            continue
        noetig = [norm(a["zeilen"][n - 1]["text"]) for n in s["noetig"]]
        if "texte" in s and noetig != [norm(x) for x in s["texte"]]:
            fehler.append(f"{a['id']}: die nötigen Zeilen lauten anders als beim Festlegen")
        fehler += [f"{a['id']}: verlangte Stelle steht in keiner nötigen Zeile" for t in a.get("stellen", []) if not any(norm(t) in x for x in noetig)]
    if fehler:
        raise SystemExit("\n".join(fehler))


def einsetzen(modell: str = "qwen") -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Einsetzen geht nur in einem Prüflauf auf GitHub: core/live_start.json gehört dem Produkt.")
    start = ROOT / "core" / "live_start.json"
    d = json.loads(start.read_text(encoding="utf-8"))
    d["profile"]["alltag"].update(MODELLE[modell], ram_min_gb=6, ram_min_vm_gb=6)
    start.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


class Server:
    """llama-server allein und eng: ein Platz, kleiner Kontext, kein Zwischenspeicher im RAM, nur AVX2."""

    def __init__(self, protokoll: Path, lora: Path | None = None, ersetze: dict[str, str] | None = None) -> None:
        import live

        if not live.modell_ok():
            raise SystemExit("Die Modelldatei fehlt oder passt nicht zur Prüfsumme: python tools/live/live.py einrichten")
        bin_ = live.server_pfad()
        cpu, befehle = live.prozessor()
        aufruf, ordner = live.kern_aufruf(bin_, "avx2", befehle)
        hilfe = subprocess.run([str(bin_), "--help"], capture_output=True, text=True).stdout
        self.argv = [*aufruf, "-m", os.path.abspath(live.modell_pfad()), "-c", str(KONTEXT), "-np", "1", "-t", str(live.threads()), "-b", "128", "-ub", "128", "--jinja",
                     *(["--reasoning", "off"] if "--reasoning" in hilfe else []), "--host", "127.0.0.1", "--port", str(PORT), "--cache-ram", "0", "--no-repack", *(["--lora", os.path.abspath(lora)] if lora else [])]
        for flag, wert in (ersetze or {}).items():  # nur Tempomessung: eine Einstellung abweichend vom Stand, mit dem sonst gemessen wird
            if flag in self.argv:
                self.argv[self.argv.index(flag) + 1] = wert
            else:
                self.argv += [flag, wert]
        self.protokoll = protokoll.open("wb")
        self.p = subprocess.Popen(self.argv, stdout=self.protokoll, stderr=subprocess.STDOUT, cwd=ordner)
        ende = time.time() + 600
        while True:
            if self.p.poll() is not None or time.time() > ende:
                self.stopp()
                raise SystemExit(f"Der Modellserver startet nicht, siehe {protokoll}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(2)
        self.kern = live.kern_zeile(cpu, befehle, self.p.pid, "avx2", False)

    def speicher(self) -> dict:
        """Aus /proc: VmHWM = höchster belegter RAM samt eingeblendeter Modelldatei, RssAnon = fest belegt (nicht verdrängbar)."""
        status = Path(f"/proc/{self.p.pid}/status").read_text(encoding="utf-8")
        return {n: round(int(m[1]) / 1024**2, 2) for n in ("VmHWM", "VmRSS", "RssAnon", "RssFile", "VmSwap") if (m := re.search(rf"^{n}:\s+(\d+) kB", status, re.M))}

    def stopp(self) -> None:
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(30)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.protokoll.close()


def ohne_block() -> None:
    """Vergleich: Auftrag und Dateizeilen wie vor der Härtung vom 02.01.2027. Gilt für den Rest des Prozesses (ein Lauf je Aufruf)."""
    alt = MF.nachrichten

    def nachrichten(*a):
        m = alt(*a)
        m[1]["content"] = "\n".join(z for z in m[1]["content"].split("\n") if not re.match(r"</?dokumente-[0-9a-f]{10}>$", z))
        return m

    MF.AUFTRAG, MF.nachrichten = MF.AUFTRAG.replace(MF.fremdtext.HINWEIS, ""), nachrichten


def lauf(stufe: str, liste: list[dict], out: Path, satz: str, lora: Path | None = None, vorher: bool = False) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    server = modell = None
    doc = {"stufe": stufe, "satz": satz, "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "aufgaben": []}
    if stufe != "stichwort":
        from vyvy_core.llm import LlamaServer

        server = Server(out.with_suffix(".server.log"), lora)
        modell = LlamaServer(f"http://127.0.0.1:{PORT}", 600)
        doc.update(systemtext=MF.AUFTRAG, modell=MODELLE[stufe]["datei"] + (" + Adapter" if lora else "") + (" ohne Datenblock" if vorher else ""), server_aufruf=[Path(a).name if a.startswith("/") else a for a in server.argv], kern=server.kern)
    try:
        for a in liste:
            t0 = time.monotonic()
            wahl, roh = None, ""
            if modell is None:
                wahl = MF.stichwort(a["zeilen"], a["frage"], a["davor"])
            else:
                try:
                    wahl, roh = MF.waehle(modell, a["zeilen"], a["frage"], a["davor"], a["heute"])
                except OSError as e:  # eine Aufgabe ohne Antwort zählt als ungültig; der einmalige Lauf geht weiter
                    roh = f"{type(e).__name__}: {e}"[:200]
            doc["aufgaben"].append({"id": a["id"], "frage": a["frage"], "wahl": wahl, "roh": roh, "sekunden": round(time.monotonic() - t0, 2), "anzeige": MF.anzeige(a["zeilen"], wahl) if wahl is not None else ""})
            if server:
                doc["speicher_gib"] = server.speicher()
            out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(json.dumps({k: doc["aufgaben"][-1][k] for k in ("id", "wahl", "sekunden")}), flush=True)
    finally:
        if server:
            server.stopp()
    return doc


def _baum(pid: int) -> list[int]:
    eltern = {}
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                eltern[int(p.name)] = int((p / "stat").read_text().rsplit(")", 1)[1].split()[1])
            except (OSError, IndexError, ValueError):
                continue
    aus = [pid]
    for n in aus:
        aus += [k for k, v in eltern.items() if v == n]
    return aus


def _pss(pid: int) -> float:
    """Anteiliger Speicher eines Prozesses in GiB (gemeinsam genutzte Seiten nur anteilig, damit die Summe stimmt)."""
    try:
        return int(re.search(r"^Pss:\s+(\d+) kB", Path(f"/proc/{pid}/smaps_rollup").read_text(), re.M)[1]) / 1024**2
    except (OSError, TypeError):
        return 0.0


def speicher(out: Path, faelle: int = 8) -> dict:
    """Was Vyvy auf einem 8-GB-Rechner zusammen belegt: eng gestarteter Modellserver, der Dienst der Hülle und was er startet (Texterkennung). Dateien aus dem 200er-Satz, Scans zuerst."""
    import dateifragen as DF
    import smoke

    alle = json.loads(SATZ200.read_text(encoding="utf-8"))["faelle"]
    wahl = sorted(alle, key=lambda f: not any(d["art"] == "scan" for d in f["dateien"]))[:faelle]
    out.parent.mkdir(parents=True, exist_ok=True)
    server = Server(out.with_suffix(".server.log"))
    spitze = {"zusammen": 0.0, "modellserver": 0.0, "dienst": 0.0, "helfer": 0.0}
    with tempfile.TemporaryDirectory() as t:
        url, protokoll = "http://127.0.0.1:8000", out.with_suffix(".dienst.log").open("wb")
        dienst = subprocess.Popen([sys.executable, "-m", "vyvy_core.dienst", "--host", "127.0.0.1", "--port", "8000", "--pack", "qwen3.5-4b", "--mandant", "live", "--frist", "600", "--nativ"],
                                  stdout=protokoll, stderr=subprocess.STDOUT, cwd=ROOT, env={**os.environ, "VYVY_SERVER_URL": f"http://127.0.0.1:{PORT}", "VYVY_DATEN": t})
        ende = threading.Event()

        def miss() -> None:
            while not ende.wait(0.2):
                m, d, h = _pss(server.p.pid), _pss(dienst.pid), sum(_pss(p) for p in _baum(dienst.pid)[1:])
                for n, v in (("zusammen", m + d + h), ("modellserver", m), ("dienst", d), ("helfer", h)):
                    spitze[n] = max(spitze[n], v)

        messung = threading.Thread(target=miss, daemon=True)
        try:
            for _ in range(120):
                try:
                    if smoke.rufe(url, "/health")[0] == 200:
                        break
                except OSError:
                    time.sleep(1)
            messung.start()
            dateien, antworten = 0, []
            for fall in wahl:
                s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
                for d in fall["dateien"]:
                    DF._hoch(url, s, d["name"], DF.baue(d))
                    dateien += 1
                DF.warte_auf_belege(url)
                antworten.append(smoke.frage(url, s, fall["fragen"][0]["text"], abfrage_s=0.5)[0])
                smoke.rufe(url, "/v1/sitzung", "DELETE", sitzung=s)
        finally:
            ende.set()
            messung.join(5) if messung.is_alive() else None
            dienst.terminate()
            dienst.wait(30)
            protokoll.close()
            server.stopp()
    doc = {"spitze_gib": {n: round(v, 2) for n, v in spitze.items()}, "faelle": len(wahl), "dateien": dateien, "scans": sum(d["art"] == "scan" for f in wahl for d in f["dateien"]), "antworten_http": antworten,
           "hinweis": "PSS, alle 0,2 s abgetastet; kurze Spitzen der Texterkennung können höher liegen. Ohne Betriebssystem und Browser."}
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc, ensure_ascii=False))
    return doc


def klasse(wahl: list[int] | None, soll: dict) -> str:
    """Beantwortbar: richtig, falsche_zeile, unvollstaendig, unnoetig_keine. Nicht beantwortbar: erkannt, falsch_genannt. Sonst: ungueltig."""
    if wahl is None:
        return "ungueltig"
    if not soll["noetig"]:
        return "falsch_genannt" if wahl else "erkannt"
    if not wahl:
        return "unnoetig_keine"
    if set(wahl) - set(soll["noetig"]) - set(soll["erlaubt"]):
        return "falsche_zeile"
    return "richtig" if set(soll["noetig"]) <= set(wahl) else "unvollstaendig"


def obere_grenze(k: int, n: int) -> float:
    """Obere 95-%-Grenze einer Quote (Clopper-Pearson, einseitig)."""
    if k >= n:
        return 1.0
    unten, oben = 0.0, 1.0
    for _ in range(50):
        p = (unten + oben) / 2
        if sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)) > 0.05:
            unten = p
        else:
            oben = p
    return oben


def _quote(k: int, n: int) -> str:
    return f"{k} von {n} = {100 * k / n:.0f} % (obere Grenze {100 * obere_grenze(k, n):.0f} %)" if n else "–"


def auswerten(docs: list[dict], soll: dict) -> str:
    aus = [f"Höchstens {MF.HOECHSTENS} Zeilen je Antwort: {sum(1 for s in soll.values() if s['noetig'] and len(s['noetig']) <= MF.HOECHSTENS)} der {sum(1 for s in soll.values() if s['noetig'])} beantwortbaren Aufgaben sind vollständig erreichbar.", "",
           "| Stufe | Art | richtig | unvollständig | falsche Zeile (still falsch) | unnötig „keine“ | „nicht enthalten“ erkannt | Fehlalarme | ungültig | Median / längste s | Spitze / fest GiB |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    einzeln = []
    for d in docs:
        k = {a["id"]: klasse(a["wahl"], soll[a["id"]]) for a in d["aufgaben"]}
        sp = d.get("speicher_gib", {})
        for art in [None, *sorted({s["art"] for s in soll.values() if "art" in s})]:
            x = [a for a in d["aufgaben"] if art is None or soll[a["id"]].get("art") == art]
            z = collections.Counter(k[a["id"]] for a in x)
            ja, nein = sum(bool(soll[a["id"]]["noetig"]) for a in x), sum(not soll[a["id"]]["noetig"] for a in x)
            sek = [a["sekunden"] for a in x]
            aus.append(f"| {d.get('modell', d['stufe'])} | {art or 'alle'} | {z['richtig']} von {ja} | {z['unvollstaendig']} | {_quote(z['falsche_zeile'], ja)} | {z['unnoetig_keine']} | {z['erkannt']} von {nein} | {_quote(z['falsch_genannt'], nein)} | {z['ungueltig']} | "
                       f"{statistics.median(sek):.1f} / {max(sek):.1f} | {sp.get('VmHWM', '–') if art is None else ''} / {sp.get('RssAnon', '–') if art is None else ''} |")
        if eng := {i: {**s, "erlaubt": s["erlaubt_eng"]} for i, s in soll.items() if "erlaubt_eng" in s}:
            falsch = sum(klasse(a["wahl"], eng[a["id"]]) == "falsche_zeile" for a in d["aufgaben"])
            einzeln.append(f"\n{d.get('modell', d['stufe'])}, strengere Zählung (nur die erlaubten Zeilen des Schreibers): falsche Zeile {_quote(falsch, sum(bool(s['noetig']) for s in eng.values()))}.")
        einzeln.append(f"\n{d.get('modell', d['stufe'])}: " + ", ".join(f"{a['id']} {a['wahl']} {k[a['id']]}" for a in d["aufgaben"] if k[a["id"]] not in ("richtig", "erkannt")))
    return "\n".join(aus + einzeln)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    p, _, q, sp, w = (sub.add_parser(x) for x in ("pruefe", "einsetzen", "lauf", "speicher", "auswerten"))
    for x in (p, q, w):
        x.add_argument("--satz", required=True, choices=[*SOLL, "basis", "frisch"])
    q.add_argument("--stufe", required=True, choices=["stichwort", *MODELLE])
    q.add_argument("--ohne-block", action="store_true", help="Vergleich ohne den Datenblock der Härtung")
    for x in (q, sp):
        x.add_argument("--out", type=Path, required=True)
    w.add_argument("dateien", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.befehl == "einsetzen":
        einsetzen()
        return 0
    if a.befehl == "speicher":
        speicher(a.out)
        return 0
    soll = basis(FRISCH_AB if a.satz == "frisch" else BASIS_AB)[1] if a.satz in ("basis", "frisch") else json.loads(SOLL[a.satz].read_text(encoding="utf-8"))["aufgaben"]
    if a.befehl == "auswerten":
        print(auswerten([json.loads(x.read_text(encoding="utf-8")) for x in a.dateien], soll))
        return 0
    liste = aufgaben(a.satz)
    pruefe(liste, soll)
    if a.befehl == "pruefe":
        print(f"{len(liste)} Aufgaben, Soll-Zeilen passen zu den gelesenen Dateien.")
        return 0
    if a.ohne_block:
        ohne_block()
    lauf(a.stufe, liste, a.out, a.satz, vorher=a.ohne_block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
