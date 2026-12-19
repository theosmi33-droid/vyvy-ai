"""Messung von Tempo und Speicher auf dem eigenen Windows-Rechner (persönliche Beta, Entwicklungsversion): „Vyvy messen.bat“.

Startet den Modellserver über denselben Produktstartweg wie `windows_start` (Prüfsumme der Modelldatei, Ressourcenprüfung, Job-Objekt), stellt danach feste, erfundene Aufgaben ohne persönliche Daten und
schreibt das Ergebnis als Datei auf diesen Rechner. Nichts wird hochgeladen oder gesendet; die Datei gehört dem Menschen, der sie liest.

Gemessen wird, was die Zielgrößen des Profils betrifft: Zeit zum Laden, Verarbeiten des Kontexts (Token je Sekunde), Erzeugen (Token je Sekunde, jeweils Median über Wiederholungen), Gesamtdauer je Anfrage
und die Spitze des Speichers aller Prozesse des Job-Objekts. Die Auswertung nennt die Zielgrößen (30 Token je Sekunde, 4.000 MB) und sagt „erreicht“ oder „nicht erreicht“ ohne Schönfärberei.

    python -m vyvy_core.windows_messung [--app-dir ORDNER] [--data-dir ORDNER] [--wiederholungen N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import statistics as st
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import hardware, product
from .runtime_launcher import StartRefused, load_profile
from .windows_start import (
    TITEL,
    Abbruch,
    Einzelinstanz,
    hochfahren,
    modell_bereitstellen,
    offline_waechter,
    profil_id,
    server_pruefen,
    titel_setzen,
    versionszeile,
    zustand_schreiben,
)

ZIEL_TOKEN_JE_SEKUNDE = 30.0
ZIEL_SPEICHER_MB = 4000

ABSATZ = (
    "Die Rechnung Nr. 2026-0417 der Muster Bürobedarf GmbH über 1.250,00 Euro netto liegt seit dem 03.12.2026 vor. Der Betrag soll laut Vereinbarung innerhalb von 14 Tagen überwiesen werden. "
    "Die Buchhaltung bittet um Prüfung, ob die Lieferung vollständig war und ob der vereinbarte Rabatt von zwei Prozent berücksichtigt wurde. "
)
KURZ = "Antworte mit einem kurzen deutschen Satz: Wie heißt die Hauptstadt von Frankreich?"
LANG_FRAGE = "Fasse den Text oben in einem Satz zusammen und nenne den Rechnungsbetrag."
ERZEUGEN = "Schreibe eine freundliche, professionelle Angebotsmail an Frau Brandt über drei Positionen zu je 125 Euro netto, dazu 19 Prozent Umsatzsteuer. Nenne den Gesamtbetrag brutto."


def _post(url: str, nachrichten: list[dict], max_tokens: int) -> dict:
    """Eine Chat-Anfrage an den eigenen Server ohne Zwischenspeicher des Prompts: Antwort, die Zeitangaben des Servers und die gemessene Dauer."""
    body = json.dumps({"messages": nachrichten, "max_tokens": max_tokens, "temperature": 0, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": False}}).encode()
    req = urllib.request.Request(url + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=600) as r:  # noqa: S310  (nur 127.0.0.1)
        antwort = json.loads(r.read())
    dauer = time.monotonic() - t0
    timings = antwort.get("timings") or {}
    usage = antwort.get("usage") or {}
    return {
        "dauer_s": round(dauer, 2),
        "prompt_token": timings.get("prompt_n") or usage.get("prompt_tokens"),
        "erzeugte_token": timings.get("predicted_n") or usage.get("completion_tokens"),
        "prompt_token_je_s": timings.get("prompt_per_second"),
        "erzeugen_token_je_s": timings.get("predicted_per_second"),
        "text": str((antwort.get("choices") or [{}])[0].get("message", {}).get("content") or "")[:160],
    }


def _median(werte: list) -> float | None:
    w = [float(x) for x in werte if x is not None]
    return round(st.median(w), 2) if w else None


def messfolge(url: str, wiederholungen: int = 3, schreibe=print) -> dict:
    """Die drei festen Aufgaben, je `wiederholungen` Mal: kurz (Antwortzeit), lang (Kontext verarbeiten), erzeugen (Decode)."""
    lang = [{"role": "user", "content": ABSATZ * 24 + "\n\n" + LANG_FRAGE}]
    aufgaben = {
        "kurz": ([{"role": "user", "content": KURZ}], 48),
        "lang": (lang, 96),
        "erzeugen": ([{"role": "user", "content": ERZEUGEN}], 256),
    }
    out: dict = {}
    for name, (nachrichten, max_t) in aufgaben.items():
        laeufe = []
        for i in range(wiederholungen):
            schreibe(f"  {name}: Durchgang {i + 1} von {wiederholungen} …")
            laeufe.append(_post(url, nachrichten, max_t))
        out[name] = {
            "durchgaenge": laeufe,
            "dauer_s_median": _median([x["dauer_s"] for x in laeufe]),
            "prompt_token": laeufe[0]["prompt_token"],
            "prompt_token_je_s_median": _median([x["prompt_token_je_s"] for x in laeufe]),
            "erzeugen_token_je_s_median": _median([x["erzeugen_token_je_s"] for x in laeufe]),
            "erzeugen_token_je_s_min": min((x["erzeugen_token_je_s"] for x in laeufe if x["erzeugen_token_je_s"] is not None), default=None),
        }
    return out


def grafikkarten() -> list[str]:
    """Namen der Grafikadapter, nur zur Beschreibung des Rechners (unter Windows über PowerShell); leer, wenn nichts lesbar ist."""
    if platform.system() != "Windows":
        return []
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"], capture_output=True, text=True, timeout=20)
        return [x.strip() for x in r.stdout.splitlines() if x.strip()]
    except (OSError, subprocess.SubprocessError):
        return []


def rechner() -> dict:
    h = hardware.detect_host()
    return {"cpu": h.cpu_model, "kerne_physisch": h.physical_cores, "kerne_logisch": h.logical_cores, "ram_gb": round(h.ram_bytes / 1e9, 1) if h.ram_bytes else None,
            "befehlssaetze": list(h.flags), "grafik": grafikkarten() or ([h.gpu] if h.gpu else []), "system": h.os, "python": platform.python_version()}


def bewertung(messung: dict, spitze_mb: float | None, ladezeit_s: float | None) -> dict:
    """Ziel gegen Messung, ohne Rundung zum Guten: ein fehlender Messwert heißt „nicht gemessen“."""
    decode = (messung.get("erzeugen") or {}).get("erzeugen_token_je_s_median")
    return {
        "tempo": {"ziel_token_je_s": ZIEL_TOKEN_JE_SEKUNDE, "gemessen_token_je_s": decode, "erreicht": None if decode is None else decode >= ZIEL_TOKEN_JE_SEKUNDE},
        "speicher": {"ziel_mb": ZIEL_SPEICHER_MB, "gemessene_spitze_mb": spitze_mb, "erreicht": None if spitze_mb is None else spitze_mb <= ZIEL_SPEICHER_MB},
        "ladezeit_s": ladezeit_s,
        "hinweis": "Ein einzelner Rechner mit eigenem Hintergrundbetrieb: Richtwert für diesen Rechner, kein Nachweis für die Zielhardware der Freigabe und keine Freigabe.",
    }


def lesbar(befund: dict) -> str:
    r, b, m = befund["rechner"], befund["bewertung"], befund["messung"]
    ja = {True: "erreicht", False: "NICHT erreicht", None: "nicht gemessen"}
    z = [
        "VYVY – Messung auf diesem Rechner",
        f"Rechner: {r['cpu']}, {r['kerne_physisch'] or '?'} Kerne ({r['kerne_logisch']} logisch), {r['ram_gb'] or '?'} GB Arbeitsspeicher, Grafik: {', '.join(r['grafik']) or 'unbekannt'}",
        f"Modell geladen in {b['ladezeit_s']} s",
        f"Kontext verarbeiten (etwa {m['lang']['prompt_token']} Token): {m['lang']['prompt_token_je_s_median']} Token/s",
        f"Erzeugen: {m['erzeugen']['erzeugen_token_je_s_median']} Token/s im Median (schlechtester Durchgang {m['erzeugen']['erzeugen_token_je_s_min']}); Ziel {b['tempo']['ziel_token_je_s']:.0f}: {ja[b['tempo']['erreicht']]}",
        f"Antwortzeit kurze Frage: {m['kurz']['dauer_s_median']} s; Angebotsmail (256 Token): {m['erzeugen']['dauer_s_median']} s",
        f"Spitze des Speichers aller Modellprozesse: {b['speicher']['gemessene_spitze_mb']} MB; Ziel höchstens {b['speicher']['ziel_mb']} MB: {ja[b['speicher']['erreicht']]}",
        b["hinweis"],
    ]
    return "\n".join(z)


def messen(profil: dict, server: Path, modell: Path, data: Path, wiederholungen: int = 3, schreibe=print, warte_s: float = 600.0, runtime_kwargs: dict | None = None) -> dict:
    """Server hochfahren, Messfolge, Server beenden. `befund["ok"]` heißt nur: die Messung ist gelaufen, nicht, dass ein Ziel erreicht ist."""
    befund: dict = {"zeit": dt.datetime.now().isoformat(timespec="seconds"), "profil": profil.get("id") or profil_id(), "rechner": rechner(), "ok": False, "meldung": ""}
    t0 = time.monotonic()
    lauf = hochfahren(profil, server, modell, data, schreibe, runtime_kwargs=runtime_kwargs)
    if isinstance(lauf, int):
        befund["meldung"] = "Start abgelehnt (siehe Ausgabe)"
        return befund
    try:
        if not lauf.bereit(warte_s):
            befund["meldung"] = "Das Modell wurde nicht rechtzeitig bereit"
            return befund
        ladezeit = round(time.monotonic() - t0, 1)
        zustand_schreiben(data, profil, lauf.rt.url)
        schreibe("Modell ist geladen. Messung läuft (einige Minuten) …")
        messung = messfolge(lauf.rt.url, wiederholungen, schreibe)
        job = getattr(lauf.rt, "_job", None)
        spitze = job.peak_mb() if job is not None and hasattr(job, "peak_mb") else None
        befund.update(messung=messung, bewertung=bewertung(messung, spitze, ladezeit), ok=True)
    except (OSError, ValueError, KeyError) as e:
        befund["meldung"] = f"Messung abgebrochen: {type(e).__name__}: {str(e)[:160]}"
    finally:
        befund["server_beendet"] = lauf.beenden()
    return befund


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="VYVY: Tempo und Speicher auf diesem Rechner messen")
    ap.add_argument("--app-dir", type=Path, default=Path(__file__).resolve().parent.parent.parent)
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--wiederholungen", type=int, default=3)
    a = ap.parse_args(argv)
    data = a.data_dir or product.default_data_dir()
    titel_setzen(TITEL + " – Messung")
    print(versionszeile(a.app_dir))
    try:
        profil = load_profile(profil_id())
        with Einzelinstanz(data):
            server = server_pruefen(a.app_dir)
            modell = modell_bereitstellen(data / "modelle", profil)
            offline_waechter()
            befund = messen(profil, server, modell, data, max(1, a.wiederholungen))
    except Abbruch as e:
        print(f"\n{e}")
        return 1
    except StartRefused as e:
        print(f"\nVYVY startet nicht: {e}")
        return 2
    if not befund["ok"]:
        print(f"\nDie Messung ist nicht gelaufen: {befund['meldung']}")
        return 3
    ordner = data / "messung"
    ordner.mkdir(parents=True, exist_ok=True)
    stempel = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    (ordner / f"messung-{stempel}.json").write_text(json.dumps(befund, ensure_ascii=False, indent=1), encoding="utf-8")
    text = lesbar(befund)
    (ordner / f"messung-{stempel}.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text + f"\n\nGespeichert in {ordner} (nichts wurde gesendet).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
