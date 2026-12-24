"""Qualitätsmessung eines größeren Modells auf einer kostenlosen Kaggle-GPU (Eigentümerentscheidung 19.12.2026): von Hand gestartet, rein synthetisch, privat, nur die fachliche Qualität.

Nachweisstand des Ergebnisses: „Echtes Modell, Kaggle synthetisch“. Das ist KEIN EU-GPU-Test und ersetzt C06–C09 nicht; Tempo, Last und Dauer einer T4 oder P100 sagen nichts über die Zielinstanz.

Aufruf im Kaggle-Notebook (Linux mit CUDA, Internet an, GPU an; Docker läuft dort nicht) aus dem Checkout des geprüften Commits, nach `tools/kaggle/messung_qualitaet.ipynb`:

    python tools/kaggle/messung_qualitaet.py --commit <40 Zeichen> [--modell qwen35-9b] [--saetze paare,gespraech,...] [--schritt alles|umgebung|bauen|laden|messen|bericht]

Ablauf: Umgebung prüfen (GPU, CUDA-Compiler, Platz, Python), Server bauen (fester llama.cpp-Stand aus `research/gpu_messtag_plan.json`, CUDA-Architektur der vorhandenen GPU), Modell laden (feste Revision, SHA-256
gegen Hugging Face UND Plan), Qualitätssätze messen (`tools/gpu_messtag.py qualitaet`), Bericht schreiben. Jeder Schritt ist wiederholbar und überspringt, was schon da ist. Es werden keine Geheimnisse gelesen oder gebraucht:
die Modelle und das Repository sind öffentlich. Nur synthetische Daten des Repositories; kein Partner-, kein Kundendokument, nichts aus `buero-v1`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PLAN = ROOT / "research" / "gpu_messtag_plan.json"
NACHWEIS = "Echtes Modell, Kaggle synthetisch (kein EU-GPU-Test; ersetzt C06–C09 nicht)"
# Dieselben festen Bibliotheken wie im Messtag-Abbild (tools/gpu/Dockerfile); ein Test hält beide gleich.
BIBLIOTHEKEN = ("pypdf==6.21.4", "pillow==11.3.0", "Babel==2.19.0", "Pint==0.26.2", "python-docx==1.2.0", "openpyxl==3.1.5", "reportlab==4.4.4", "simpleeval==1.0.8", "holidays==0.111", "drafthorse==2025.2.0", "lxml==6.2.1", "python-dateutil==2.9.0.post0", "pydantic==2.12.3")
UV = "uv==0.14.0"
# Rechenfähigkeit nach Namen, falls nvidia-smi sie nicht nennt (Kaggle: T4 und P100).
ARCH_NACH_NAME = (("p100", "60"), ("t4", "75"), ("v100", "70"), ("a100", "80"), ("l4", "89"), ("l40", "89"), ("a10", "86"))


def gpus() -> list[dict]:
    """Die GPUs der Sitzung: Name, Speicher in MiB, Rechenfähigkeit (falls bekannt)."""
    if not shutil.which("nvidia-smi"):
        return []
    r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,compute_cap", "--format=csv,noheader,nounits"], capture_output=True, text=True)
    if r.returncode != 0:  # ältere Treiber kennen compute_cap nicht
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True)
    out = []
    for zeile in r.stdout.strip().splitlines():
        teile = [x.strip() for x in zeile.split(",")]
        if len(teile) >= 2 and teile[1].isdigit():
            out.append({"name": teile[0], "mib": int(teile[1]), "cap": teile[2] if len(teile) > 2 else ""})
    return out


def cuda_architektur(karten: list[dict]) -> str:
    """Die eine CUDA-Architektur für den Bau ("75" für eine T4). Gemischte Karten: Abbruch, es wird nichts geraten."""
    archs = set()
    for k in karten:
        cap = k.get("cap", "")
        if re.fullmatch(r"\d\.\d", cap):
            archs.add(cap.replace(".", ""))
        else:
            hit = next((a for n, a in ARCH_NACH_NAME if n in k["name"].lower()), None)
            if hit is None:
                raise SystemExit(f"Rechenfähigkeit der GPU {k['name']!r} unbekannt: CUDA-Architektur von Hand angeben (--arch)")
            archs.add(hit)
    if len(archs) != 1:
        raise SystemExit(f"Gemischte GPUs {sorted(archs)}: eine Architektur je Bau; Sitzung mit gleichen Karten wählen")
    return next(iter(archs))


def passt_in_grafikspeicher(datei_bytes: int, karten: list[dict]) -> tuple[bool, str]:
    """Grobe Schätzung [E], nicht gemessen: Gewichte plus rund 12 % und 2,5 GiB für Kontext (4 Plätze zu 8192) und Rechenpuffer. Sie entscheidet nur, ob ein Start sinnvoll ist."""
    brauch = datei_bytes * 1.12 / 2**20 + 2560
    haben = sum(k["mib"] for k in karten)
    return brauch <= haben * 0.95, f"geschätzter Bedarf {brauch / 1024:.1f} GiB, vorhanden {haben / 1024:.1f} GiB auf {len(karten)} GPU(s) (Schätzung, nicht gemessen)"


def waehle_ordner(kandidaten: list[Path], bytes_: int) -> Path:
    """Der erste Ordner mit genug freiem Platz für die Datei (Kaggle: /kaggle/working hat 20 GB, /tmp mehr)."""
    for k in kandidaten:
        k.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(k).free >= bytes_ * 1.1 + 2e9:
            return k
    raise SystemExit(f"Kein Ordner mit {bytes_ / 1e9 * 1.1 + 2:.0f} GB frei unter {[str(k) for k in kandidaten]}")


def lade_plan() -> dict:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def modell(plan: dict, key: str) -> dict:
    alle = [*plan["reihenfolge"], *plan.get("zusatz_kaggle", [])]
    for m in alle:
        if m["key"] == key:
            return m
    raise SystemExit(f"Modell {key!r} steht nicht im Plan: {[m['key'] for m in alle]}")


def serie_lesen(text: str, vorgabe_saetze: str, vorgabe_modell: str) -> list[dict]:
    """„modell=satz,satz|satz=2;modell2=satz“ → je Modell die Sätze und die Wiederholungen („|satz=n,…“). Leer: das eine Modell der Kommandozeile mit den Sätzen des Plans.
    Mehrere Modelle laufen nacheinander mit EINEM Serverbau; die Modelldatei eines fertigen Modells wird gelöscht, damit der Platz für das nächste reicht."""
    if not (text or "").strip():
        return [{"modell": vorgabe_modell, "saetze": vorgabe_saetze, "wiederholungen": ""}]
    out = []
    for teil in filter(None, (t.strip() for t in text.split(";"))):
        key, _, rest = teil.partition("=")
        saetze, _, wdh = rest.partition("|")
        if not key.strip() or not saetze.strip():
            raise SystemExit(f"--serie: „{teil}“ ist nicht von der Form modell=satz,satz[|satz=n]")
        out.append({"modell": key.strip(), "saetze": saetze.strip(), "wiederholungen": wdh.strip()})
    return out


def lauf(argv: list[str], **kw) -> None:
    print("$", " ".join(argv), flush=True)
    r = subprocess.run(argv, **kw)
    if r.returncode != 0:
        raise SystemExit(f"Befehl fehlgeschlagen (Exit {r.returncode}): {' '.join(argv[:4])} …")


def pruefe_commit(commit: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise SystemExit("--commit muss 40 Hex-Zeichen haben (der vom Auftraggeber genannte Stand)")
    kopf = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if kopf != commit:
        raise SystemExit(f"Der Checkout steht auf {kopf[:12] or 'unbekannt'}, nicht auf {commit[:12]}: im Notebook den Commit holen und ausschecken (Zelle 2)")


def schritt_umgebung(a, arbeit: Path) -> dict:
    karten = gpus()
    if not karten:
        raise SystemExit("Keine GPU gefunden (nvidia-smi): im Notebook rechts „Accelerator“ auf GPU T4 x2 oder P100 stellen")
    arch = a.arch or cuda_architektur(karten)
    plan = lade_plan()
    m = modell(plan, a.modell)
    passt, text = passt_in_grafikspeicher(m["bytes"], karten)
    info = {"gpus": karten, "arch": arch, "python": sys.version.split()[0], "nvcc": bool(shutil.which("nvcc")), "frei_gb": {str(p): round(shutil.disk_usage(p).free / 1e9) for p in (arbeit, Path("/tmp"))},
            "modell": m["key"], "passt": passt, "speicher": text}
    print(json.dumps(info, ensure_ascii=False, indent=1))
    if not info["nvcc"]:
        raise SystemExit("Kein CUDA-Compiler (nvcc) im Notebook: dieses Abbild kann den Server nicht bauen; ein anderes GPU-Abbild wählen")
    if not passt and not a.trotzdem:
        raise SystemExit(f"{m['key']} passt voraussichtlich nicht: {text}. Mit --trotzdem trotzdem versuchen oder ein kleineres Modell (oder zwei GPUs) wählen")
    (arbeit / "ergebnis").mkdir(parents=True, exist_ok=True)
    (arbeit / "ergebnis" / "umgebung.json").write_text(json.dumps({**info, "commit": a.commit}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return info


def python_312(arbeit: Path, zusatz: tuple[str, ...] = ()) -> str:
    """Ein Python 3.12 mit den festen Bibliotheken (Pint 0.26.2 gibt es nicht für ältere Versionen); gibt es 3.12 schon, wird es benutzt, sonst holt uv ein festes."""
    if sys.version_info >= (3, 12):
        lauf([sys.executable, "-m", "pip", "install", "--quiet", *BIBLIOTHEKEN, *zusatz])
        return sys.executable
    venv = arbeit / "venv"
    py = venv / "bin" / "python"
    if not py.exists():
        lauf([sys.executable, "-m", "pip", "install", "--quiet", UV])
        lauf([sys.executable, "-m", "uv", "venv", "--python", "3.12", str(venv)])
    lauf([sys.executable, "-m", "uv", "pip", "install", "--quiet", "--python", str(py), *BIBLIOTHEKEN, *zusatz])
    return str(py)


def cuda_treiber_bibliothek() -> str:
    """Pfad der CUDA-Treiberbibliothek für das Linken (Stub des Toolkits, sonst der echte Treiber). Leer, wenn keine zu finden ist.
    Befund Kaggle 20.12.2026 (Version 2): CMake fand `CUDA::cuda_driver` nicht, weil im Abbild kein libcuda.so-Stub im Toolkit liegt."""
    wurzeln = [os.environ.get("CUDA_HOME", ""), "/usr/local/cuda", *sorted(str(p) for p in Path("/usr/local").glob("cuda-*"))]
    for w in filter(None, wurzeln):
        for stub in (Path(w) / "lib64" / "stubs" / "libcuda.so", Path(w) / "targets" / "x86_64-linux" / "lib" / "stubs" / "libcuda.so"):
            if stub.exists():
                return str(stub)
    r = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True)
    for zeile in r.stdout.splitlines():
        if "libcuda.so.1" in zeile and "x86-64" in zeile and "=>" in zeile:
            return zeile.split("=>")[1].strip()
    return ""


def cmake_cuda_argumente(treiber: str) -> list[str]:
    """Mit gefundener Treiberbibliothek wird sie dem Bau genannt; ohne sie läuft der Bau ohne virtuelle Speicherverwaltung (GGML_CUDA_NO_VMM), die den Treiber beim Linken braucht."""
    return [f"-DCUDA_cuda_driver_LIBRARY={treiber}"] if treiber else ["-DGGML_CUDA_NO_VMM=ON"]


def schritt_bauen(a, arbeit: Path, arch: str) -> Path:
    plan = lade_plan()
    commit = plan["server"]["commit"]
    ziel = arbeit / "llama-server"
    if ziel.exists():
        print("llama-server ist schon gebaut:", ziel)
        return ziel
    for werkzeug, paket in (("cmake", "cmake"), ("ninja", "ninja-build")):
        if not shutil.which(werkzeug):
            lauf(["apt-get", "install", "-y", "-qq", paket])
    quelle = arbeit / "llama.cpp"
    if not (quelle / ".git").exists():
        quelle.mkdir(parents=True, exist_ok=True)
        lauf(["git", "init", "-q"], cwd=quelle)
        lauf(["git", "remote", "add", "origin", "https://github.com/ggml-org/llama.cpp"], cwd=quelle)
    lauf(["git", "fetch", "-q", "--depth", "1", "origin", commit], cwd=quelle)
    lauf(["git", "checkout", "-q", "FETCH_HEAD"], cwd=quelle)
    kopf = subprocess.run(["git", "rev-parse", "HEAD"], cwd=quelle, capture_output=True, text=True).stdout.strip()
    if kopf != commit:
        raise SystemExit(f"llama.cpp steht auf {kopf[:12]}, nicht auf dem Stand des Plans {commit[:12]}")
    lauf(["cmake", "-S", ".", "-B", "build", "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DGGML_CUDA=ON", f"-DCMAKE_CUDA_ARCHITECTURES={arch}", "-DBUILD_SHARED_LIBS=OFF", "-DLLAMA_CURL=OFF", "-DLLAMA_BUILD_TESTS=OFF",
          "-DLLAMA_BUILD_EXAMPLES=OFF", *cmake_cuda_argumente(cuda_treiber_bibliothek())], cwd=quelle)
    lauf(["cmake", "--build", "build", "-j", str(os.cpu_count() or 4), "--target", "llama-server"], cwd=quelle)
    shutil.copy2(quelle / "build" / "bin" / "llama-server", ziel)
    return ziel


def messwerkzeug(py: str, arbeit: Path, modelle: Path, server: Path, gpu: str, saetze: str, *befehl: str) -> list[str]:
    ergebnis = arbeit / "ergebnis"
    return [py, str(ROOT / "tools" / "gpu_messtag.py"), "--modelle", str(modelle), "--ergebnis", str(ergebnis), "--server", str(server), "--gpu", gpu, "--saetze", saetze, "--start-timeout", "1200", *befehl]


def bericht(doc: dict, commit: str) -> str:
    """Der Bericht aus qualitaet.json: je Satz Ergebnis gegen die E2B-Basis, Nachweisstand und Grenzen. Nichts wird geschätzt."""
    basis = (doc.get("vergleichsbasis_e2b") or {}).get("saetze", {})
    z = ["# Qualitätsmessung auf einer kostenlosen Kaggle-GPU", "",
         f"Modell `{doc['modell']}` auf {doc['gpu']}, Stand `{commit}`. **Nachweisstand: {NACHWEIS}.**", "",
         "| Satz | Ergebnis | E2B-Basis (Register) |", "|---|---|---|"]
    for s, v in doc["saetze"].items():
        ergebnis = f"{v['bestanden']}/{v['von']}" if "bestanden" in v else f"Fehler: {v.get('fehler', '?')[:60]}"
        b = basis.get(s)
        z.append(f"| {s} | {ergebnis} | {f'{b[0]}/{b[1]}' if b else '–'} |")
    g, gb = doc["gesamt"], (doc.get("vergleichsbasis_e2b") or {}).get("gesamt")
    z += [f"| **gesamt** | **{g['bestanden']}/{g['von']}** ({100 * g['bestanden'] / g['von']:.1f} %) | {f'{gb[0]}/{gb[1]} ({100 * gb[0] / gb[1]:.1f} %)' if gb else '–'} |" if g["von"] else "| gesamt | – | – |", "",
          "Grenzen: Entwicklungssätze, keine Abnahme (`buero-v1` bleibt beim Auditor); die E2B-Basis stammt aus einem früheren Stand des Kerns und ist nur dann ein fairer Vergleich, wenn derselbe Commit auch mit E2B gemessen wurde "
          "(Quelle der Basis steht im Plan). Zeiten dieser GPU gelten nicht für die Zielinstanz: C06 bis C09 bleiben „wartet auf Ziel-Infrastruktur“.",
          "", "Nur synthetische Daten. Das Notebook privat lassen; die Ergebnisdateien abholen und das Notebook danach nicht veröffentlichen."]
    if doc.get("weitere_wege"):  # derselbe Server, dasselbe Modell: der Produktkern gegen das rohe Modell und den nativen Funktionsaufruf
        def zeile(weg: str, saetze: dict, gesamt: dict) -> str:
            je = ", ".join(f"{s} {v['bestanden']}/{v['von']}" for s, v in saetze.items() if "bestanden" in v)
            return f"| {weg} | {gesamt['bestanden']}/{gesamt['von']} | {je} |"

        wege = ["", "Derselbe Server, dasselbe Modell, mehrere Wege (S Produktkern mit allen Haken, R rohes Modell ohne Kern, N Kern mit nativem Funktionsaufruf):", "", "| Weg | Ergebnis | je Satz |", "|---|---|---|",
                zeile(doc.get("weg", "S"), doc["saetze"], doc["gesamt"]), *[zeile(w, d["saetze"], d["gesamt"]) for w, d in doc["weitere_wege"].items()]]
        z[z.index(next(x for x in z if x.startswith("Grenzen"))):0] = wege + [""]
    if doc.get("wiederholungen"):  # derselbe Satz noch einmal am selben Server: die gezählte Fassung steht oben, hier die Wiederholungen
        z += ["", "Wiederholungen am selben Server (Streuungstest, nicht in der Summe oben):", ""]
        for weg, je in doc["wiederholungen"].items():
            for satz, laeufe in je.items():
                erste = (doc["saetze"] if weg == doc.get("weg", "S") else doc["weitere_wege"][weg]["saetze"]).get(satz, {})
                z.append(f"- Weg {weg}, {satz}: erste Fassung {erste.get('bestanden', '?')}/{erste.get('von', '?')}; Wiederholungen " + ", ".join(f"{x.get('bestanden', '?')}/{x.get('von', '?')}" for x in laeufe))
    if doc.get("gegenlauf"):
        z += ["", "Gegenlauf mit und ohne vorgerechneten Vorspann (Weg NV, derselbe Server, nicht in der Summe oben):", ""]
        for satz, g in doc["gegenlauf"].items():
            for name, k in (("noch einmal ohne Vorspann", "ohne_gegen_ohne"), ("mit Vorspann", "ohne_gegen_mit")):
                if v := g.get(k):
                    z.append(f"- {satz}, {name}: gleiche Antwort {v['gleiche_antwort']} von {v['verglichen']}, gleiches Urteil {v['gleiches_urteil']} von {v['verglichen']}; andere Antwort: {', '.join(v['andere_antwort']) or 'keine'}; anderes Urteil: {', '.join(v['anderes_urteil']) or 'keines'}")
                else:
                    z.append(f"- {satz}, {name}: nicht gemessen")
            v = g.get("vorspann") or {}
            z.append(f"- {satz}: Ergebnis mit Vorspann {g['mit_vorspann'].get('bestanden', '?')}/{g['mit_vorspann'].get('von', '?')}; Vorspann {v.get('gerechnet', '?')}-mal gerechnet, {v.get('geladen', '?')}-mal geladen")
    return "\n".join(z) + "\n"


def auswertung(ordner: Path, doc: dict) -> str:
    """Je Satz Ergebnis, Zeiten, Fehlerklassen und die roten Fälle; nur Kennungen, keine Antworttexte. So steht alles für das Urteil im Protokoll des Notebooks."""
    z = []
    for weg, saetze, gesamt in [(doc.get("weg", "S"), doc["saetze"], doc["gesamt"]), *((w, d["saetze"], d["gesamt"]) for w, d in (doc.get("weitere_wege") or {}).items())]:
        z.append(f"Auswertung {doc['modell']}, Weg {weg}: {gesamt['bestanden']} von {gesamt['von']}")
        for satz, v in saetze.items():
            datei = ordner / (f"qualitaet-{satz}.json" if weg == "S" else f"qualitaet-{satz}-{weg}.json")
            if "bestanden" not in v or not datei.exists():
                z.append(f"{satz}: nicht gemessen ({v.get('fehler', 'Ergebnisdatei fehlt')[-200:]})")
                continue
            e = json.loads(datei.read_text(encoding="utf-8"))
            rot = ", ".join(f"{x['id']} ({x.get('klasse')})" for x in e["ergebnisse"] if not x["bestanden"])
            klassen = {k: n for k, n in ((e.get("zusammenfassung") or {}).get("klassen") or {}).items() if k in ("kritisch", "halluzination")}
            z += [f"{satz}: {v['bestanden']} von {v['von']}, Median {v.get('median_s')} s, p95 {v.get('p95_s')} s, Klassen {json.dumps(klassen, ensure_ascii=False)}" + (f", Vorspann {json.dumps(e['vorspann'])}" if e.get("vorspann") else ""), f"  rot: {rot or 'keiner'}"]
    return "\n".join(z)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--commit", required=True, help="der geprüfte Stand des Repositories, 40 Zeichen (vom Auftraggeber genannt)")
    p.add_argument("--modell", default="qwen35-9b")
    p.add_argument("--saetze", default=None, help="Komma getrennt; Standard: die sechs Messsätze des Plans")
    p.add_argument("--schritt", choices=("alles", "umgebung", "bauen", "laden", "messen", "bericht"), default="alles")
    p.add_argument("--arbeit", type=Path, default=Path("/kaggle/working"))
    p.add_argument("--arch", default="", help="CUDA-Architektur, falls sie nicht erkannt wird (T4: 75, P100: 60)")
    p.add_argument("--trotzdem", action="store_true", help="auch starten, wenn die Schätzung sagt, dass das Modell nicht passt")
    p.add_argument("--ids", default="", help="nur diese Aufgaben (Probelauf)")
    p.add_argument("--wege", default="S", help="Komma getrennt: S Produktkern (Standard), R rohes Modell ohne Kern, N nativer Funktionsaufruf, NV wie N mit dem Verlauf als Funktionsaufrufe (so läuft der Dienst); derselbe Server, dasselbe Modell")
    p.add_argument("--wiederholungen", default="", help="Sätze, die am selben Server mehrfach laufen, etwa auswahl=2 (Streuungstest); gilt für --modell")
    p.add_argument("--gegenlauf", default="", help="Sätze, die zusätzlich mit vorgerechnetem Vorspann laufen (Weg NVP), Antwort für Antwort mit dem Weg NV verglichen")
    p.add_argument("--serie", default="", help="mehrere Modelle nacheinander mit einem Serverbau: modell=satz,satz|satz=n;modell2=satz (ersetzt --modell, --saetze, --wiederholungen)")
    a = p.parse_args(argv)
    pruefe_commit(a.commit)
    arbeit = a.arbeit
    plan = lade_plan()
    serie = serie_lesen(a.serie, a.saetze or ",".join(plan["qualitaetssaetze"]), a.modell)
    if len(serie) > 1 and a.schritt != "alles":
        raise SystemExit("--serie läuft nur mit --schritt alles")
    for eintrag in serie:  # alle Modelle vor dem Bau prüfen: Passt es? Gibt es den Schlüssel? Ein Fehler kostet sonst die Bauzeit
        a.modell = eintrag["modell"]
        info = schritt_umgebung(a, arbeit)
    if a.schritt == "umgebung":
        return 0
    server = schritt_bauen(a, arbeit, info["arch"]) if a.schritt in ("alles", "bauen", "laden", "messen") else arbeit / "llama-server"
    if a.schritt == "bauen":
        return 0
    py = python_312(arbeit)
    gpu = " + ".join(k["name"] for k in info["gpus"])
    berichte = []
    for eintrag in serie:
        m = modell(plan, eintrag["modell"])
        saetze = eintrag["saetze"]
        modelle = waehle_ordner([arbeit / "modelle", Path("/tmp/modelle")], m["bytes"])
        if a.schritt in ("alles", "laden", "messen"):
            lauf(messwerkzeug(py, arbeit, modelle, server, gpu, saetze, "laden", m["key"]), cwd=ROOT)
        if a.schritt == "laden":
            return 0
        if a.schritt in ("alles", "messen"):
            extra = ["--ids", a.ids] if a.ids else []
            wdh = ["--wiederholungen", eintrag["wiederholungen"] or a.wiederholungen] if (eintrag["wiederholungen"] or a.wiederholungen) else []
            befehl = messwerkzeug(py, arbeit, modelle, server, gpu, saetze, "qualitaet", m["key"], "--umgebung", "kaggle", "--wege", a.wege, *wdh, *(["--gegenlauf", a.gegenlauf] if a.gegenlauf else []))
            lauf([*befehl[:2], *extra, *befehl[2:]], cwd=arbeit / "ergebnis")  # das Slot-Verzeichnis des Servers entsteht im Arbeitsordner der Ergebnisse
        f = arbeit / "ergebnis" / m["key"] / "qualitaet.json"
        if not f.exists():
            raise SystemExit(f"{f} fehlt: zuerst messen")
        text = bericht(json.loads(f.read_text(encoding="utf-8")), a.commit)
        (arbeit / "ergebnis" / f"BERICHT-{m['key']}.md").write_text(text, encoding="utf-8")
        berichte.append(text)
        print(text)
        print(auswertung(f.parent, json.loads(f.read_text(encoding="utf-8"))))
        if len(serie) > 1:  # nächstes Modell: der Platz dieser Datei wird gebraucht; nur die Modelldatei, nie ein Ergebnis
            (modelle / m["datei"]).unlink(missing_ok=True)
    (arbeit / "ergebnis" / "BERICHT.md").write_text("\n".join(berichte), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
