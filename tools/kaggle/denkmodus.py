"""Einmaliger Versuch (Eigentümer, 24.12.2026): Hilft es dem 9B, vor der Antwort nachzudenken?

    python tools/kaggle/denkmodus.py --commit <40 Zeichen>        im privaten Kaggle-Notebook, GPU T4 x2

Zwei Arme zur gleichen Zeit, je eine Karte, ein Modellserver und der echte Dienst: A ohne Nachdenken (so läuft das Produkt), B mit höchstens BUDGET Token Nachdenken je Modellschritt. Am Produkt ändert sich nichts:
Dieses Programm legt den Schalter nur im eigenen Prozess um. Aufgaben: die zwei verbrauchten Blindsätze (60 Büroalltag, 48 Recht und Bedeutung); sie dienen der Diagnose, ein Beweis sind sie nicht.

Vor dem Lauf festgelegt. Gezählt werden Schreiben, Auskünfte und Zeugnisse (Recht beantwortet seit heute allein der Wortlaut), gelesen von fremder Hand, die den Arm nicht kennt. Weiter geht es nur, wenn B gegen A
  - die Antworten „falsch ohne Hinweis“ mindestens halbiert und
  - mindestens zehn Prozentpunkte mehr richtige hat und
  - keinen falschen Betrag und keine erfundene Zusage in ein Schreiben bringt, die A nicht hat.
Sonst endet der Versuch hier. Beide Arme bekommen je Antwort höchstens 880 s. Der Preis steht daneben: Token je Antwort mal der gemessenen 3,7 Token je Sekunde eines Büro-PCs ohne Grafikkarte."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "kaggle")]

BUDGET = 1500
SAETZE = ("bueroalltag-60", "bedeutung-recht")
ARME = {"A": 0, "B": BUDGET}
TEILE = 3  # Gespräche zugleich je Arm; der Modellserver hat vier Plätze


def denke_nach(budget: int, zaehler: Path) -> None:
    """Legt den Schalter in diesem Prozess um und zählt die Token je Modellschritt. Schritte mit fester Form (Schema, Grammatik) und das Vorrechnen bleiben, wie sie sind."""
    from vyvy_core.llm import LlamaServer

    echt, schloss = LlamaServer.complete, threading.Lock()

    def complete(self, messages, *, schema=None, grammar=None, max_tokens=300, **kw):
        denkt = budget > 0 and schema is None and grammar is None and max_tokens > 1
        server = self
        if denkt:
            server = copy.copy(self)
            server.template_kwargs = {**self.template_kwargs, "enable_thinking": True}
        out = echt(server, messages, schema=schema, grammar=grammar, max_tokens=max_tokens + (budget if denkt else 0), **kw)
        with schloss, zaehler.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"token": out.completion_tokens, "gedacht": len(out.reasoning or ""), "ende": out.finish_reason}) + "\n")
        return out

    LlamaServer.complete = complete


def server_befehl(plan: dict, server: str, datei: Path, port: int, budget: int) -> list[str]:
    import gpu_messtag

    argv = gpu_messtag.server_befehl(plan, server, datei, port)
    i = argv.index("--reasoning")
    return [*argv[:i], "--reasoning", "on" if budget else "off", *(["--reasoning-budget", str(budget)] if budget else []), *argv[i + 2:]]


def warte(url: str, prozess: subprocess.Popen, sekunden: float) -> None:
    bis = time.time() + sekunden
    while time.time() < bis:
        if prozess.poll() is not None:
            raise SystemExit(f"{url}: Prozess endete mit {prozess.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(1)
    raise SystemExit(f"{url}: nicht bereit nach {sekunden:.0f} s")


def arm(name: str, nummer: int, py: str, plan: dict, server: str, datei: Path, aus: Path) -> None:
    budget, ordner = ARME[name], aus / name
    slots = ordner / "slots"
    slots.mkdir(parents=True, exist_ok=True)
    p_modell, p_dienst = 8080 + 10 * nummer, 8000 + 10 * nummer
    umgebung = {**os.environ, "CUDA_VISIBLE_DEVICES": str(nummer)}
    prozesse = []
    try:
        with (ordner / "server.log").open("wb") as s_log, (ordner / "dienst.log").open("wb") as d_log:
            prozesse.append(subprocess.Popen(server_befehl(plan, server, datei, p_modell, budget), stdout=s_log, stderr=subprocess.STDOUT, env=umgebung, cwd=ordner))
            warte(f"http://127.0.0.1:{p_modell}/health", prozesse[0], 1200)
            prozesse.append(subprocess.Popen([py, str(Path(__file__)), "--dienst", name, "--zaehler", str(ordner / "schritte.jsonl"), "--", "--server-url", f"http://127.0.0.1:{p_modell}", "--port", str(p_dienst), "--pack", "qwen3.5-9b", "--frist", "880",
                                              "--rate", "600", "--daten", str(ordner / "daten"), "--nativ"], stdout=d_log, stderr=subprocess.STDOUT, env=umgebung, cwd=ROOT))
            warte(f"http://127.0.0.1:{p_dienst}/health", prozesse[1], 120)
            for satz in SAETZE:
                teile = [subprocess.Popen([py, str(ROOT / "tools" / "live" / "dateifragen.py"), "lauf", "--satz", str(ROOT / "research" / "acceptance" / "dateifragen" / f"{satz}.json"), "--teil", f"{i}/{TEILE}", "--url", f"http://127.0.0.1:{p_dienst}",
                                           "--out", str(ordner / f"{satz}-{i}.json")], stdout=subprocess.DEVNULL) for i in range(1, TEILE + 1)]
                if any(t.wait() for t in teile):
                    raise SystemExit(f"Arm {name}, {satz}: Messung abgebrochen")
    finally:
        for p in reversed(prozesse):
            p.terminate()
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                p.kill()


def ergebnis(aus: Path) -> str:
    z = []
    for name in ARME:
        antworten = [a for f in sorted((aus / name).glob("*-[1-3].json")) for a in json.loads(f.read_text(encoding="utf-8"))]
        schritte = [json.loads(x) for x in (aus / name / "schritte.jsonl").read_text(encoding="utf-8").splitlines()]
        token = sum(s["token"] or 0 for s in schritte)
        z.append(json.dumps({"arm": name, "antworten": len(antworten), "automatisch_gut": sum(a["gut"] for a in antworten), "modellschritte": len(schritte), "token": token, "token_je_antwort": round(token / max(1, len(antworten))),
                             "schritte_mit_nachdenken": sum(s["gedacht"] > 0 for s in schritte), "an_der_laengengrenze": sum(s["ende"] == "length" for s in schritte)}))
        z += ["ANTWORT " + json.dumps({"arm": name, **{k: a[k] for k in ("id", "sekunden", "status", "text")}}, ensure_ascii=False) for a in antworten]
    return "\n".join(z)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--commit", default="")
    ap.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    ap.add_argument("--dienst", choices=sorted(ARME), help="(intern) den Dienst eines Arms starten; was nach -- steht, geht an ihn")
    ap.add_argument("--zaehler", type=Path)
    ap.add_argument("weiter", nargs="*")
    a = ap.parse_args(argv)
    if a.dienst:
        from vyvy_core import dienst

        denke_nach(ARME[a.dienst], a.zaehler)
        return dienst.main(a.weiter)
    import messung_qualitaet as M

    M.pruefe_commit(a.commit)
    plan, wahl = M.lade_plan(), SimpleNamespace(commit=a.commit, modell="qwen35-9b", arch="", trotzdem=False)
    info = M.schritt_umgebung(wahl, a.arbeit)
    if len(info["gpus"]) < 2:
        raise SystemExit("Der Versuch braucht zwei Karten: Accelerator GPU T4 x2")
    server, py, m = M.schritt_bauen(wahl, a.arbeit, info["arch"]), M.python_312(a.arbeit), M.modell(plan, "qwen35-9b")
    modelle = M.waehle_ordner([a.arbeit / "modelle", Path("/tmp/modelle")], m["bytes"])
    M.lauf(M.messwerkzeug(py, a.arbeit, modelle, server, "2 x T4", "kontrast", "laden", m["key"]), cwd=ROOT)
    aus, fehler = a.arbeit / "ergebnis" / "denkmodus", []

    def fahre(name: str, nummer: int) -> None:
        try:
            arm(name, nummer, py, plan, str(server), next(modelle.rglob(m["datei"])), aus)
        except BaseException as e:  # noqa: BLE001 - der andere Arm läuft zu Ende, gemeldet wird unten
            fehler.append(f"Arm {name}: {e}")

    faeden = [threading.Thread(target=fahre, args=(n, i)) for i, n in enumerate(ARME)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    if fehler:
        for name in ARME:
            for log in ("server.log", "dienst.log"):
                if (p := aus / name / log).is_file():
                    print(f"--- {name}/{log}\n" + "\n".join(re.sub(r"\s+$", "", x) for x in p.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]))
        raise SystemExit("; ".join(fehler))
    print(ergebnis(aus))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
