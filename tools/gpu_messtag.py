#!/usr/bin/env python3
"""Ablauf des Messtags auf der EU-GPU-Instanz (L40S, Paris): ein Befehl je Schritt, damit auf der Instanz nichts getippt und nichts verloren wird (Eigentümerentscheidung 19.12.2026).

Läuft IM Container (tools/gpu/Dockerfile), neben dem Modellserver; der Plan steht in research/gpu_messtag_plan.json (Reihenfolge, Modelldateien mit Revision und SHA-256, Pflicht-Flags, Zeit, Kosten).

    python tools/gpu_messtag.py plan                       Zeitplan und Kosten ausgeben (ändert nichts)
    python tools/gpu_messtag.py pruefen                    Vorabprüfung: GPU, Platz, Server-Programm, Plan, Flags (vor dem ersten Lauf)
    python tools/gpu_messtag.py schluessel | wahl-schluessel   Hilfsausgaben für tools/gpu/messtag.sh
    python tools/gpu_messtag.py laden <schluessel|alle>    Modell laden: gepinnte Revision, SHA-256 gegen Hugging Face UND gegen den Plan
    python tools/gpu_messtag.py lauf <schluessel>          Server mit den Pflicht-Flags starten, tools/gpu_benchmark.py mit allen Teilen laufen lassen, Server beenden
    python tools/gpu_messtag.py waehle                     das Modell für den Dauerlauf nennen (höchste Qualität unter denen, die C06 und C07 erreichen)
    python tools/gpu_messtag.py dauerlauf <schluessel>     120 Minuten gleichzeitige Sitzungen am gewählten Modell
    python tools/gpu_messtag.py zusammenfassung            Tabelle aller Läufe, Stunden und Kosten (ergebnis/ZUSAMMENFASSUNG.md)

Nachweisstand eines Ergebnisses: EU-GPU-Test nur, wenn es auf der freigegebenen Instanz entstand; die Tests gegen eine Attrappe (tests/test_gpu_messtag.py) belegen den Ablauf, nicht die GPU.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

PLAN = ROOT / "research" / "gpu_messtag_plan.json"


def lade_plan(pfad: Path = PLAN) -> dict:
    return json.loads(pfad.read_text(encoding="utf-8"))


def modell(plan: dict, key: str) -> dict:
    """Die Modelle des Messtags und die zusätzlichen der kostenlosen Kaggle-Messung (`zusatz_kaggle`, nicht Teil der Zeit- und Kostenrechnung des Messtags)."""
    alle = [*plan["reihenfolge"], *plan.get("zusatz_kaggle", [])]
    for m in alle:
        if m["key"] == key:
            return m
    raise SystemExit(f"Unbekanntes Modell {key!r}; erlaubt: {', '.join(m['key'] for m in alle)}")


def wiederholungen_lesen(text: str) -> dict[str, int]:
    """„auswahl=2,kontrolle=3“ → {"auswahl": 2, "kontrolle": 3}: so oft läuft der Satz am selben Server (mindestens 1)."""
    out = {}
    for teil in filter(None, (t.strip() for t in (text or "").split(","))):
        satz, _, n = teil.partition("=")
        if not satz or not n.isdigit() or int(n) < 1:
            raise SystemExit(f"--wiederholungen: „{teil}“ ist nicht von der Form satz=Anzahl")
        out[satz] = int(n)
    return out


def gegenlauf_pruefen(text: str, wege: list[str], saetze: list[str]) -> list[str]:
    """Die Sätze des Gegenlaufs mit und ohne Vorspann; er vergleicht mit dem Weg NV desselben Laufs, also muss der dabei sein."""
    gewuenscht = [t.strip() for t in (text or "").split(",") if t.strip()]
    if gewuenscht and "NV" not in wege:
        raise SystemExit("--gegenlauf vergleicht mit dem Weg NV: --wege muss NV enthalten")
    if fremd := [s for s in gewuenscht if s not in saetze]:
        raise SystemExit(f"--gegenlauf: {', '.join(fremd)} gehört nicht zu den gemessenen Sätzen")
    return gewuenscht


def antworten_vergleich(a: Path, b: Path) -> dict:
    """Zwei Läufe desselben Satzes, Aufgabe für Aufgabe: wortgleiche Antwort und gleiches Urteil getrennt gezählt."""
    x, y = ({r["id"]: r for r in json.loads(p.read_text(encoding="utf-8"))["ergebnisse"]} for p in (a, b))
    gemeinsam = [i for i in x if i in y]
    antwort = [i for i in gemeinsam if x[i]["antwort"] != y[i]["antwort"]]
    urteil = [i for i in gemeinsam if x[i]["bestanden"] != y[i]["bestanden"]]
    return {"verglichen": len(gemeinsam), "gleiche_antwort": len(gemeinsam) - len(antwort), "gleiches_urteil": len(gemeinsam) - len(urteil), "andere_antwort": antwort, "anderes_urteil": urteil,
            "fehlt": sorted(set(x) ^ set(y))}


def gegenlauf(url: str, saetze: list[str], meta: str, out: Path, ids: list[str] | None) -> dict:
    """Je Satz zwei weitere Läufe am selben Server: noch einmal ohne Vorspann (so stark schwankt der Server von selbst) und einmal mit Vorspann. Verglichen wird mit dem gezählten Lauf NV."""
    import gpu_benchmark

    os.environ["VYVY_SLOT_ORDNER"] = str(Path("slots").resolve())
    erg = {}
    for satz in saetze:
        gpu_benchmark.qualitaet(url, [satz], "professional", meta, out, ids, "NV", 2)
        mit = gpu_benchmark.qualitaet(url, [satz], "professional", meta, out, ids, "NVP")[satz]
        ohne, ohne2, vorspann = (out / f"qualitaet-{satz}-{n}.json" for n in ("NV", "NV-w2", "NVP"))
        erg[satz] = {"mit_vorspann": mit}
        if ohne.exists() and ohne2.exists():
            erg[satz]["ohne_gegen_ohne"] = antworten_vergleich(ohne, ohne2)
        if ohne.exists() and vorspann.exists():
            erg[satz].update(ohne_gegen_mit=antworten_vergleich(ohne, vorspann), vorspann=json.loads(vorspann.read_text(encoding="utf-8")).get("vorspann"))
    return erg


def sha256_datei(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def server_befehl(plan: dict, server_bin: str, datei: Path, port: int) -> list[str]:
    """Der Serverbefehl eines Modells: alle Pflicht-Flags der Isolation, Kontext = Slots × Kontext je Slot, Loopback."""
    from vyvy_core.slot_broker import flags_missing

    n, ctx = int(plan["slots"]), int(plan["kontext_je_slot"])
    argv = [server_bin, "-m", str(datei), "-c", str(n * ctx), "-np", str(n), "-ngl", "99", "--jinja", "--reasoning", "off", "--host", "127.0.0.1", "--port", str(port), *plan["pflicht_flags"]]
    fehlt = flags_missing(argv)
    if fehlt:
        raise SystemExit(f"Der Serverbefehl enthält die Pflicht-Flags nicht: {fehlt}")
    return argv


def gesund(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def warte_auf_server(port: int, proc: subprocess.Popen, sekunden: int) -> bool:
    ende = time.time() + sekunden
    while time.time() < ende:
        if proc.poll() is not None:
            return False
        if gesund(port):
            return True
        time.sleep(2)
    return False


def cmd_plan(a, plan: dict) -> int:
    z = plan["zeitplan_minuten"]
    print(f"Instanz: {plan['instanz']['anbieter']} {plan['instanz']['typ']}, {plan['instanz']['ort']}; Daten: {plan['daten']}")
    for i, m in enumerate(plan["reihenfolge"], 1):
        print(f"{i}. {m['key']:16s} {m['rolle']:42s} {m['bytes'] / 1e9:5.1f} GB  geplant {m['minuten_geplant']} min  Lizenz {m['lizenz_metadaten']}")
    print(f"Dauerlauf {plan['dauerlauf']['minuten']} min am gewählten Modell; Summe {z['summe']} min = {z['summe'] / 60:.1f} h (ohne Dauerlauf {z['summe_ohne_dauerlauf'] / 60:.1f} h); "
          f"Kosten ungefähr {plan['kosten_eur_ohne_mwst_ungefaehr']['mit_dauerlauf']} € (ohne Dauerlauf {plan['kosten_eur_ohne_mwst_ungefaehr']['ohne_dauerlauf']} €), ohne Mehrwertsteuer, nur Instanzstunden")
    return 0


def cmd_schluessel(a, plan: dict) -> int:
    """Die Schlüssel in der festen Reihenfolge, einer je Zeile (für tools/gpu/messtag.sh)."""
    print("\n".join(m["key"] for m in plan["reihenfolge"]))
    return 0


def cmd_wahl_schluessel(a, plan: dict) -> int:
    f = a.ergebnis / "soak_wahl.json"
    if not f.exists():
        raise SystemExit("soak_wahl.json fehlt (waehle zuerst)")
    print(json.loads(f.read_text(encoding="utf-8"))["wahl"]["key"])
    return 0


def cmd_pruefen(a, plan: dict) -> int:
    fehler: list[str] = []
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True) if shutil.which("nvidia-smi") else None
    if gpu is None or gpu.returncode != 0:
        fehler.append("nvidia-smi nicht verfügbar: Container ohne --gpus all gestartet oder kein Treiber")
    else:
        print("GPU:", gpu.stdout.strip())
    frei = shutil.disk_usage(a.modelle).free / 1e9
    brauch = sum(m["bytes"] for m in plan["reihenfolge"]) / 1e9 * 1.1
    print(f"Platz in {a.modelle}: {frei:.0f} GB frei, gebraucht etwa {brauch:.0f} GB")
    if frei < brauch:
        fehler.append(f"zu wenig Platz: {frei:.0f} GB frei, {brauch:.0f} GB nötig (alle vier Modelle)")
    if not shutil.which(a.server) and not Path(a.server).exists():
        fehler.append(f"Server-Programm {a.server!r} nicht gefunden")
    else:
        try:
            v = subprocess.run([a.server, "--version"], capture_output=True, text=True, timeout=60)
            print("Server:", (v.stderr or v.stdout).strip().splitlines()[-1:] or "?")
        except subprocess.TimeoutExpired:
            fehler.append(f"Server-Programm {a.server!r} antwortet auf --version nicht innerhalb von 60 s")
    try:
        server_befehl(plan, a.server, Path("/modelle/x.gguf"), plan["ports"]["server"])
    except SystemExit as e:
        fehler.append(str(e))
    for m in plan["reihenfolge"]:
        if not (len(m["sha256"]) == 64 and len(m["revision"]) == 40):
            fehler.append(f"{m['key']}: Revision oder SHA-256 im Plan unvollständig")
    print("Vorabprüfung:", "bestanden" if not fehler else "NICHT bestanden")
    for f in fehler:
        print(" -", f)
    return 0 if not fehler else 1


def lade_modell(plan: dict, m: dict, ziel: Path) -> Path:
    """Gepinnte Revision, SHA-256 gegen die Prüfsumme von Hugging Face (hf_fetch_pinned) UND gegen die des Plans; eine abweichende Datei wird gelöscht und nie geladen."""
    import hf_fetch_pinned

    datei = ziel / m["datei"]
    if datei.exists() and datei.stat().st_size == m["bytes"] and sha256_datei(datei) == m["sha256"]:
        print(f"{m['key']}: schon vorhanden, Prüfsumme stimmt")
        return datei
    rc = hf_fetch_pinned.main(["--repo", m["repo"], "--revision", m["revision"], "--pattern", m["datei"], "--out", str(ziel), "--max-bytes", str(int(m["bytes"] * 1.02)), "--verify-sha", "--workers", "1"])
    if rc != 0:
        raise SystemExit(f"{m['key']}: Download fehlgeschlagen (Exit {rc}; 3 = Prüfsumme weicht ab, 4 = Anbieter, 2 = Plan abgelehnt)")
    if sha256_datei(datei) != m["sha256"]:
        datei.unlink()
        raise SystemExit(f"{m['key']}: SHA-256 weicht vom Plan ab; Datei gelöscht")
    print(f"{m['key']}: geladen, SHA-256 stimmt mit Hugging Face und Plan überein")
    return datei


def cmd_laden(a, plan: dict) -> int:
    keys = [m["key"] for m in plan["reihenfolge"]] if a.schluessel == "alle" else [a.schluessel]
    for k in keys:
        lade_modell(plan, modell(plan, k), a.modelle)
        (a.ergebnis / f"geladen-{k}").write_text(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), encoding="utf-8")
    return 0


def mit_server(plan: dict, m: dict, a, tun) -> dict:
    """Server des Modells starten, `tun(url)` ausführen, Server sicher beenden; liefert Zeiten."""
    datei = a.modelle / m["datei"]
    fertig = a.ergebnis / f"geladen-{m['key']}"  # written by `laden` only after the checksum matched; a file that exists may still be half loaded
    if not fertig.exists():
        print(f"{m['key']}: warte auf das Laden (Marke {fertig.name}), höchstens 30 min", flush=True)
        warte_ende = time.time() + 1800
        while not fertig.exists() and time.time() < warte_ende:
            time.sleep(5)
        if not fertig.exists():
            raise SystemExit(f"{m['key']}: Modell nicht geladen (laden {m['key']} zuerst)")
    port = int(plan["ports"]["server"])
    argv = server_befehl(plan, a.server, datei, port)
    out = a.ergebnis / m["key"]
    out.mkdir(parents=True, exist_ok=True)
    Path("slots").mkdir(mode=0o700, exist_ok=True)
    t0 = time.time()
    with open(out / "server.log", "wb") as lf:
        proc = subprocess.Popen(argv, stdout=lf, stderr=subprocess.STDOUT)
        try:
            if not warte_auf_server(port, proc, a.start_timeout):
                raise SystemExit(f"{m['key']}: Server nicht gesund geworden (siehe {out / 'server.log'})")
            t_bereit = time.time()
            tun(f"http://127.0.0.1:{port}")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
    t1 = time.time()
    return {"start_s": round(t_bereit - t0), "gesamt_min": round((t1 - t0) / 60, 1), "befehl": argv, "slots_dateien": sorted(x.name for x in Path("slots").iterdir())}  # C12: only erase is used, never save, so the slot directory must stay empty


def cmd_lauf(a, plan: dict) -> int:
    import gpu_benchmark

    m = modell(plan, a.schluessel)
    out = a.ergebnis / m["key"]
    meta = json.dumps({"modell": m["original"], "datei": m["datei"], "sha256": m["sha256"], "revision": m["revision"], "gpu": a.gpu, "server_commit": plan["server"]["commit"], "flags": plan["pflicht_flags"]})

    def tun(url: str) -> None:
        argv = ["--url", url, "--out", str(out / "gpu-benchmark.json"), "--streams", a.streams, "--parallel", str(plan["parallelitaet_fuer_c06_c07"]), "--runden", str(a.runden), "--mandanten", "--meta", meta]
        if a.saetze:
            argv += ["--qualitaet", a.saetze]
        if a.ids:
            argv += ["--ids", a.ids]
        gpu_benchmark.main(argv)

    zeiten = mit_server(plan, m, a, tun)
    (out / "lauf.json").write_text(json.dumps({"modell": m["key"], **zeiten, "geplant_min": m["minuten_geplant"]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{m['key']}: Lauf beendet in {zeiten['gesamt_min']} min (geplant {m['minuten_geplant']})")
    return 0


NACHWEIS = {"eu-gpu": "EU-GPU-Test (nur auf der freigegebenen Instanz)", "kaggle": "Echtes Modell, Kaggle synthetisch (kein EU-GPU-Test; ersetzt C06–C09 nicht)"}


def cmd_qualitaet(a, plan: dict) -> int:
    """Nur die Qualitätssätze am laufenden Server des Modells: kein Tempo, keine Mandantenprobe, kein Dauerlauf. Für eine Umgebung ohne Zielhardware (Kaggle, Eigentümer 19.12.2026): die Qualität gilt, Geschwindigkeit
    und Last nicht. Das Ergebnis trägt Umgebung, GPU und Nachweisstand, die E2B-Basis des Registers steht daneben."""
    import gpu_benchmark

    m = modell(plan, a.schluessel)
    out = a.ergebnis / m["key"]
    meta = json.dumps({"modell": m["original"], "datei": m["datei"], "sha256": m["sha256"], "revision": m["revision"], "gpu": a.gpu, "umgebung": a.umgebung, "nachweisstand": NACHWEIS[a.umgebung],
                       "server_commit": plan["server"]["commit"], "flags": plan["pflicht_flags"]})
    wege = [w for w in a.wege.split(",") if w]
    wdh = wiederholungen_lesen(a.wiederholungen)
    gegen = gegenlauf_pruefen(a.gegenlauf, wege, a.saetze.split(","))
    vergleich: dict = {}
    erg: dict = {}
    weitere: dict = {}
    wiederholt: dict = {}

    def tun(url: str) -> None:  # ein Server, alle Wege nacheinander: das Modell wird nur einmal geladen
        os.environ["VYVY_SLOT_ORDNER"] = str(Path("slots").resolve())  # --slot-save-path ./slots des Plans, bezogen auf den Arbeitsordner des Servers (Weg NVP)
        for i, weg in enumerate(wege):
            r = gpu_benchmark.qualitaet(url, a.saetze.split(","), "professional", meta, out, a.ids.split() or None, weg)
            if i == 0:
                erg.update(r)
            else:
                weitere[weg] = {"saetze": r, "gesamt": {"bestanden": sum(v.get("bestanden", 0) for v in r.values()), "von": sum(v.get("von", 0) for v in r.values())}}
        for satz, n in wdh.items():  # derselbe Server, dasselbe Modell: der Satz noch einmal, um die Streuung zu messen (die erste Fassung bleibt die gezählte)
            for weg in wege:
                for k in range(2, n + 1):
                    r = gpu_benchmark.qualitaet(url, [satz], "professional", meta, out, a.ids.split() or None, weg, k)
                    wiederholt.setdefault(weg, {}).setdefault(satz, []).append(r.get(satz, {}))
        if gegen:
            vergleich.update(gegenlauf(url, gegen, meta, out, a.ids.split() or None))

    zeiten = mit_server(plan, m, a, tun)
    basis = plan.get("vergleichsbasis_e2b", {}).get("saetze", {})
    gesamt = [sum(v.get("bestanden", 0) for v in erg.values()), sum(v.get("von", 0) for v in erg.values())]
    doc = {"modell": m["key"], "umgebung": a.umgebung, "gpu": a.gpu, "nachweisstand": NACHWEIS[a.umgebung], "weg": wege[0], "saetze": erg, "gesamt": {"bestanden": gesamt[0], "von": gesamt[1]}, **({"weitere_wege": weitere} if weitere else {}),
           **({"wiederholungen": wiederholt} if wiederholt else {}), **({"gegenlauf": vergleich} if vergleich else {}), "vergleichsbasis_e2b": plan.get("vergleichsbasis_e2b"), **zeiten}
    (out / "qualitaet.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for s, v in erg.items():
        b = basis.get(s)
        print(f"{s:11s} {v.get('bestanden', '-')}/{v.get('von', '-')}" + (f"   E2B-Basis {b[0]}/{b[1]}" if b else "") + (f"   FEHLER {v['fehler']}" if "fehler" in v else ""))
    print(f"gesamt      {gesamt[0]}/{gesamt[1]}   Weg {wege[0]}   Nachweisstand: {NACHWEIS[a.umgebung]}")
    for weg, w in weitere.items():
        print(f"gesamt      {w['gesamt']['bestanden']}/{w['gesamt']['von']}   Weg {weg}")
    return 0 if all("fehler" not in v for v in erg.values()) else 1


def qualitaet_summe(doc: dict) -> tuple[int, int]:
    q = doc.get("qualitaet") or {}
    return sum(v.get("bestanden", 0) for v in q.values()), sum(v.get("von", 0) for v in q.values())


def cmd_waehle(a, plan: dict) -> int:
    kand = []
    for m in plan["reihenfolge"]:
        f = a.ergebnis / m["key"] / "gpu-benchmark.json"
        if not f.exists():
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        u = d.get("urteil", {})
        b, n = qualitaet_summe(d)
        kand.append({"key": m["key"], "tempo_ok": bool(u.get("C06")) and bool(u.get("C07")), "bestanden": b, "von": n, "token_je_s": ((d.get("tempo") or {}).get(str(plan["parallelitaet_fuer_c06_c07"])) or {}).get("token_je_s_median") or 0})
    if not kand:
        raise SystemExit("Keine Ergebnisse vorhanden")
    ok = [k for k in kand if k["tempo_ok"]]
    wahl = max(ok or kand, key=lambda k: (k["bestanden"], k["token_je_s"]))
    wahl["grund"] = "höchste Qualität unter den Modellen mit C06 und C07" if ok else "KEIN Modell erreicht C06 und C07: gewählt nach Qualität und Tempo, Dauerlauf nur zur Stabilitätsprüfung"
    (a.ergebnis / "soak_wahl.json").write_text(json.dumps({"wahl": wahl, "kandidaten": kand}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(wahl["key"], "-", wahl["grund"])
    return 0 if ok else 3  # 3: no model reaches C06 and C07, the script starts no long run


def cmd_dauerlauf(a, plan: dict) -> int:
    import gpu_benchmark

    m = modell(plan, a.schluessel)
    out = a.ergebnis / m["key"]

    def tun(url: str) -> None:
        gpu_benchmark.main(["--url", url, "--out", str(out / "dauerlauf.json"), "--streams", str(plan["parallelitaet_fuer_c06_c07"]), "--runden", "1", "--dauer-min", str(a.minuten), "--parallel", str(plan["parallelitaet_fuer_c06_c07"]),
                            "--meta", json.dumps({"modell": m["original"], "sha256": m["sha256"], "gpu": a.gpu})])

    zeiten = mit_server(plan, m, a, tun)
    print(f"{m['key']}: Dauerlauf beendet nach {zeiten['gesamt_min']} min")
    return 0


def cmd_zusammenfassung(a, plan: dict) -> int:
    zeilen = ["# Messtag L40S – Zusammenfassung", "", f"Erzeugt {time.strftime('%d.%m.%Y %H:%M UTC', time.gmtime())}. Nachweisstand: EU-GPU-Test nur bei einem Lauf auf der freigegebenen Instanz; ohne Messwert steht „nicht gemessen“, nie eine Schätzung.", "",
              "| Modell | Datei | Minuten (geplant) | Token/s je Strom (4) | TTFT-Median s | C06 | C07 | Isolation C10/C11 | Qualität (bestanden/gesamt) | VRAM-Spitze MB |", "|---|---|---|---|---|---|---|---|---|---|"]
    gesamt_min = 0.0

    def ja(v):
        return "nicht gemessen" if v is None else ("erreicht" if v else "verfehlt")

    for m in plan["reihenfolge"]:
        f = a.ergebnis / m["key"] / "gpu-benchmark.json"
        lj = a.ergebnis / m["key"] / "lauf.json"
        if not f.exists():
            zeilen.append(f"| {m['key']} | {m['datei']} | nicht gelaufen | | | | | | | |")
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        t = (d.get("tempo") or {}).get(str(plan["parallelitaet_fuer_c06_c07"])) or {}
        u = d.get("urteil", {})
        b, n = qualitaet_summe(d)
        mins = json.loads(lj.read_text(encoding="utf-8"))["gesamt_min"] if lj.exists() else None
        gesamt_min += mins or 0
        zeilen.append(f"| {m['key']} | {m['datei']} | {mins} ({m['minuten_geplant']}) | {t.get('token_je_s_median')} | {t.get('ttft_median_s')} | {ja(u.get('C06'))} | {ja(u.get('C07'))} | {ja(u.get('C10_C11'))} | {b}/{n} | {(d.get('vram') or {}).get('spitze_mb')} |")
    dateien = {m["key"]: json.loads((a.ergebnis / m["key"] / "lauf.json").read_text(encoding="utf-8")).get("slots_dateien") for m in plan["reihenfolge"] if (a.ergebnis / m["key"] / "lauf.json").exists()}
    if dateien:
        zeilen += ["", "Slot-Verzeichnis nach dem Lauf (C12, nur Löschen, nie Speichern): " + "; ".join(f"{k}: {'leer' if v == [] else ('Dateien ' + ', '.join(v) if v else 'nicht erfasst')}" for k, v in dateien.items())]
    dl = a.ergebnis / "soak_wahl.json"
    dauer = None
    for m in plan["reihenfolge"]:
        f = a.ergebnis / m["key"] / "dauerlauf.json"
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))["dauerlauf"]
            dauer = d
            zeilen += ["", f"Dauerlauf ({m['key']}): {d['minuten']} min, {d['sitzungen']} Sitzungen, {d['anfragen']} Anfragen, Fehler {d['fehler']}, fremde Codewörter {d['fremde_codewoerter']}, VRAM-Anstieg {d['vram_anstieg_mb']} MB → C09 {ja(json.loads(f.read_text(encoding='utf-8'))['urteil'].get('C09'))}"]
    if dl.exists():
        zeilen += ["", "Wahl für den Dauerlauf: " + json.loads(dl.read_text(encoding="utf-8"))["wahl"]["key"]]
    stunden = (gesamt_min + (dauer["minuten"] if dauer else 0)) / 60
    zeilen += ["", f"Messzeit der Läufe zusammen {stunden:.1f} h (ohne Einrichtung); Kosten der Läufe ungefähr {stunden * plan['instanz']['preis_eur_je_stunde']:.2f} € nach dem Stundenpreis des Plans (ohne Mehrwertsteuer, nur Instanzstunden). "
               "**Die Instanz nach dem Abholen der Ergebnisse sofort löschen.**"]
    (a.ergebnis / "ZUSAMMENFASSUNG.md").write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    print("\n".join(zeilen))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--plan", type=Path, default=PLAN)
    p.add_argument("--modelle", type=Path, default=Path(os.environ.get("VYVY_MODELLE", "/modelle")))
    p.add_argument("--ergebnis", type=Path, default=Path(os.environ.get("VYVY_ERGEBNIS", "/ergebnis")))
    p.add_argument("--server", default=os.environ.get("VYVY_SERVER", "/opt/llama/llama-server"))
    p.add_argument("--gpu", default="NVIDIA L40S")
    p.add_argument("--start-timeout", type=int, default=900)
    p.add_argument("--streams", default="1,2,4,8")
    p.add_argument("--runden", type=int, default=3)
    p.add_argument("--saetze", default=None, help="Messsätze, Komma getrennt; Standard: die sechs des Plans")
    p.add_argument("--ids", default="", help="nur für den Probelauf des Ablaufs")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    sub.add_parser("pruefen")
    sub.add_parser("schluessel")
    sub.add_parser("wahl-schluessel")
    s = sub.add_parser("laden")
    s.add_argument("schluessel")
    s = sub.add_parser("lauf")
    s.add_argument("schluessel")
    s = sub.add_parser("qualitaet")
    s.add_argument("schluessel")
    s.add_argument("--umgebung", choices=sorted(NACHWEIS), default="eu-gpu")
    s.add_argument("--wege", default="S", help="Komma getrennt, der erste ist der Hauptweg: S Produktkern (Standard), R rohes Modell, N nativer Funktionsaufruf, NV wie N mit dem Verlauf als Funktionsaufrufe (Dienst)")
    s.add_argument("--wiederholungen", default="", help="Sätze, die am selben Server mehrfach laufen, etwa auswahl=2 (Streuungstest)")
    s.add_argument("--gegenlauf", default="", help="Sätze, die zusätzlich mit vorgerechnetem Vorspann (Weg NVP) und einmal wiederholt ohne ihn laufen; verglichen wird Antwort für Antwort mit dem Weg NV")
    sub.add_parser("waehle")
    s = sub.add_parser("dauerlauf")
    s.add_argument("schluessel")
    s.add_argument("--minuten", type=float, default=120.0)
    sub.add_parser("zusammenfassung")
    a = p.parse_args(argv)
    plan = lade_plan(a.plan)
    if a.saetze is None:
        a.saetze = ",".join(plan["qualitaetssaetze"])
    a.modelle.mkdir(parents=True, exist_ok=True)
    a.ergebnis.mkdir(parents=True, exist_ok=True)
    return {"plan": cmd_plan, "pruefen": cmd_pruefen, "schluessel": cmd_schluessel, "wahl-schluessel": cmd_wahl_schluessel, "laden": cmd_laden, "lauf": cmd_lauf, "qualitaet": cmd_qualitaet, "waehle": cmd_waehle, "dauerlauf": cmd_dauerlauf, "zusammenfassung": cmd_zusammenfassung}[a.cmd](a, plan)


if __name__ == "__main__":
    raise SystemExit(main())
