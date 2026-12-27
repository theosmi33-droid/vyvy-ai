"""Schnelltest der Fundstellen-Auswahl (vyvy_core/mikro_fundstelle.py) an den 27 Fundstellen-Aufgaben des Prüfstands: Stichwortsuche ohne Modell gegen ein Modell mit JSON-Schema.

    python tools/live/mikro_fundstelle.py pruefe                                     Soll-Zeilen gegen die gelesenen Dateien prüfen
    python tools/live/mikro_fundstelle.py einsetzen --modell gemma|qwen              nur im Prüflauf auf GitHub; danach live.py einrichten
    python tools/live/mikro_fundstelle.py lauf --stufe stichwort|gemma|qwen --out x.json
    python tools/live/mikro_fundstelle.py auswerten aus/*.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

from vyvy_core import mikro_fundstelle as MF  # noqa: E402

SOLL = ROOT / "research" / "acceptance" / "pruefstand" / "fundstelle_zeilen.json"
#: fest gepinnt wie im Matrix-Lauf 52010738396 (Zweig lokal/ram-klassen-matrix, core/model_registry.json)
MODELLE = {
    "gemma": {"repo": "google/gemma-4-E2B-it-qat-q4_0-gguf", "revision": "675cff42a74c774d6cb76f76d8eacb49b48c9b93", "datei": "gemma-4-E2B_q4_0-it.gguf", "bytes": 3349516256,
              "sha256": "fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634", "lizenz": "Apache-2.0"},
    "qwen": {"repo": "unsloth/Qwen3.5-4B-GGUF", "revision": "e87f176479d0855a907a41277aca2f8ee7a09523", "datei": "Qwen3.5-4B-Q4_K_M.gguf", "bytes": 2740937888,
             "sha256": "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4", "lizenz": "Apache-2.0"},
}
KONTEXT = 4096  # die 27 Fälle brauchen unter 1000 Token; ein Büroschreiben von wenigen Seiten passt
PORT = 8080


def aufgaben() -> list[dict]:
    """Je Fundstellen-Aufgabe: Kennung, die wählbaren Zeilen, Frage, frühere Fragen. Liest nur die in aufgaben.json genannten Sätze."""
    import pruefstand as P

    satz, faelle = P.lade()
    aus = []
    for fall, auf in faelle:
        eigene = [a for a in auf if a["art"] == "fundstelle"]
        if not eigene:
            continue
        z = MF.zeilen({g["datei"]: g["text"] for g in P.lies(fall["dateien"])})
        for a in eigene:
            k = int(a["id"].rsplit("-", 1)[1])
            fragen = [f["text"] for f in fall["fragen"][:k]]
            aus.append({"id": a["id"], "beantwortbar": a["beantwortbar"], "stellen": [s["text"] for s in a["stellen"]], "zeilen": z, "frage": fragen[-1], "davor": fragen[:-1], "heute": satz["heute"]})
    return aus


def pruefe(liste: list[dict], soll: dict) -> None:
    """Die Soll-Zeilen gehören zu dem, was gelesen wurde: sonst wird nicht gemessen."""
    norm = lambda t: re.sub(r"\s+", " ", t).strip()  # noqa: E731
    fehler = []
    if sorted(a["id"] for a in liste) != sorted(soll):
        fehler.append("Aufgabenliste und Soll-Zeilen nennen nicht dieselben Kennungen")
    for a in liste:
        s = soll.get(a["id"], {"noetig": [], "erlaubt": []})
        if bool(s["noetig"]) != bool(a["beantwortbar"]) or not all(1 <= n <= len(a["zeilen"]) for n in s["noetig"] + s["erlaubt"]):
            fehler.append(f"{a['id']}: Nummern passen nicht zur Aufgabe")
            continue
        noetig = [norm(a["zeilen"][n - 1]["text"]) for n in s["noetig"]]
        fehler += [f"{a['id']}: verlangte Stelle steht in keiner nötigen Zeile" for t in a["stellen"] if not any(norm(t) in x for x in noetig)]
    if fehler:
        raise SystemExit("\n".join(fehler))


def einsetzen(modell: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Einsetzen geht nur in einem Prüflauf auf GitHub: core/live_start.json gehört dem Produkt.")
    start = ROOT / "core" / "live_start.json"
    d = json.loads(start.read_text(encoding="utf-8"))
    d["profile"]["alltag"].update(MODELLE[modell], ram_min_gb=6, ram_min_vm_gb=6)
    start.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


class Server:
    """llama-server allein und eng: ein Platz, kleiner Kontext, kein Zwischenspeicher im RAM, nur AVX2."""

    def __init__(self, protokoll: Path) -> None:
        import live

        if not live.modell_ok():
            raise SystemExit("Die Modelldatei fehlt oder passt nicht zur Prüfsumme: python tools/live/live.py einrichten")
        bin_ = live.server_pfad()
        cpu, befehle = live.prozessor()
        aufruf, ordner = live.kern_aufruf(bin_, "avx2", befehle)
        hilfe = subprocess.run([str(bin_), "--help"], capture_output=True, text=True).stdout
        self.argv = [*aufruf, "-m", os.path.abspath(live.modell_pfad()), "-c", str(KONTEXT), "-np", "1", "-t", str(live.threads()), "-b", "128", "-ub", "128", "--jinja",
                     *(["--reasoning", "off"] if "--reasoning" in hilfe else []), "--host", "127.0.0.1", "--port", str(PORT), "--cache-ram", "0", "--no-repack"]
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


def lauf(stufe: str, liste: list[dict], out: Path) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    server = modell = None
    doc = {"stufe": stufe, "commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(), "aufgaben": []}
    if stufe != "stichwort":
        from vyvy_core.llm import LlamaServer

        server = Server(out.with_suffix(".server.log"))
        modell = LlamaServer(f"http://127.0.0.1:{PORT}", 600)
        doc.update(modell=MODELLE[stufe]["datei"], server_aufruf=[Path(a).name if a.startswith("/") else a for a in server.argv], kern=server.kern)
    try:
        for a in liste:
            t0 = time.monotonic()
            if modell is None:
                wahl, roh = MF.stichwort(a["zeilen"], a["frage"], a["davor"]), ""
            else:
                wahl, roh = MF.waehle(modell, a["zeilen"], a["frage"], a["davor"], a["heute"])
            doc["aufgaben"].append({"id": a["id"], "frage": a["frage"], "wahl": wahl, "roh": roh, "sekunden": round(time.monotonic() - t0, 2), "anzeige": MF.anzeige(a["zeilen"], wahl) if wahl is not None else ""})
            print(json.dumps({k: doc["aufgaben"][-1][k] for k in ("id", "wahl", "sekunden")}), flush=True)
        if server:
            doc["speicher_gib"] = server.speicher()
    finally:
        if server:
            server.stopp()
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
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


def auswerten(docs: list[dict], soll: dict) -> str:
    moeglich = sum(1 for s in soll.values() if s["noetig"] and len(s["noetig"]) <= MF.HOECHSTENS)
    ja = sum(1 for s in soll.values() if s["noetig"])
    nein = len(soll) - ja
    aus = [f"Höchstens {MF.HOECHSTENS} Zeilen je Antwort: {moeglich} der {ja} beantwortbaren Aufgaben sind vollständig erreichbar.", "",
           f"| Stufe | richtig (von {ja}) | unvollständig | mit falscher Zeile (still falsch) | unnötig „keine“ | „keine“ erkannt (von {nein}) | fälschlich Zeile genannt | ungültig | Median s | Spitze GiB | fest belegt GiB |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    einzeln = []
    for d in docs:
        k = {a["id"]: klasse(a["wahl"], soll[a["id"]]) for a in d["aufgaben"]}
        z = lambda n: sum(v == n for v in k.values())  # noqa: E731
        sp = d.get("speicher_gib", {})
        aus.append(f"| {d.get('modell', d['stufe'])} | {z('richtig')} | {z('unvollstaendig')} | {z('falsche_zeile')} | {z('unnoetig_keine')} | {z('erkannt')} | {z('falsch_genannt')} | {z('ungueltig')} | "
                   f"{statistics.median(a['sekunden'] for a in d['aufgaben']):.1f} | {sp.get('VmHWM', '–')} | {sp.get('RssAnon', '–')} |")
        einzeln.append(f"\n{d.get('modell', d['stufe'])}: " + ", ".join(f"{a['id']} {a['wahl']} {k[a['id']]}" for a in d["aufgaben"] if k[a["id"]] not in ("richtig", "erkannt")))
    return "\n".join(aus + einzeln)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    sub.add_parser("pruefe")
    sub.add_parser("einsetzen").add_argument("--modell", required=True, choices=MODELLE)
    q = sub.add_parser("lauf")
    q.add_argument("--stufe", required=True, choices=["stichwort", *MODELLE])
    q.add_argument("--out", type=Path, required=True)
    sub.add_parser("auswerten").add_argument("dateien", type=Path, nargs="+")
    a = ap.parse_args(argv)
    if a.befehl == "einsetzen":
        einsetzen(a.modell)
        return 0
    soll = json.loads(SOLL.read_text(encoding="utf-8"))["aufgaben"]
    if a.befehl == "auswerten":
        print(auswerten([json.loads(p.read_text(encoding="utf-8")) for p in a.dateien], soll))
        return 0
    liste = aufgaben()
    pruefe(liste, soll)
    if a.befehl == "pruefe":
        print(f"{len(liste)} Aufgaben, Soll-Zeilen passen zu den gelesenen Dateien.")
        return 0
    lauf(a.stufe, liste, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
