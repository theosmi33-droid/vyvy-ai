#!/usr/bin/env python3
"""Sammelt die Lizenztexte aller mitgelieferten Bestandteile aus der tatsächlich installierten Umgebung (Kriterium 4.1). Was mitgeliefert wird, steht in core/lieferumfang.json.

    python tools/schriften_beschneiden.py                                   wie bei der Auslieferung zuerst: entfernt die ungenutzten Schriften
    python tools/lizenztexte.py --ziel ORDNER [--llama-quelle ORDNER] [--system-doc /usr/share/doc]

Ergebnis in ORDNER: texte/<Bestandteil>/…, LIZENZTEXTE.txt (alles hintereinander, für das Installationspaket) und verzeichnis.json (je Bestandteil Version, Lizenz, Dateien mit Prüfsumme,
eingebundene Bibliotheken; dazu Funde abweichender Lizenzen und was fehlt). Rückgabe 1, wenn ein Text fehlt oder ein Copyleft-Fund in core/lieferumfang.json nicht erklärt ist. Keine Rechtsberatung.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import shutil
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXTNAME = re.compile(r"(?i)(licen[cs]e|copying|copyright|notice|authors|contributors)[^/]*$|(^|/)(licenses|LICENSES|BUILD_LICENSES)/")
NUR_NAMEN = re.compile(r"(?i)^(authors|contributors)")
KEIN_TEXT = (".py", ".pyc", ".pyi", ".so", ".pyd", ".dll", ".dylib")
BIBLIOTHEK = (".so", ".pyd", ".dll", ".dylib")
# Copyleft und eingeschränkte Lizenzen: jeder Fund braucht eine Erklärung
COPYLEFT = {"AGPL": r"AFFERO GENERAL PUBLIC|\bAGPL", "LGPL": r"GNU (LESSER|LIBRARY) GENERAL PUBLIC|\bLGPL", "GPL": r"GNU GENERAL PUBLIC|\bGPL", "MPL": r"Mozilla Public License|\bMPL\b",
            "EPL": r"Eclipse Public License|\bEPL-\d", "CDDL": r"\bCDDL\b", "CC-BY": r"Creative Commons|\bCC[- ]BY\b"}
# nicht in der Liste des Eigentümers namentlich, ohne Copyleft: werden genannt
WEITERE = {"FreeType License": r"FreeType Project LICENSE|\bFTL\b", "IJG": r"Independent JPEG Group", "libtiff": r"Sam Leffler", "zlib": r"provided 'as-is', without any express or implied",
           "libpng": r"PNG Reference Library License", "Unicode": r"UNICODE LICENSE|Unicode License|Unicode-3\.0|Unicode-DFS", "0BSD oder gemeinfrei": r"\b0BSD\b|in(to)? the public domain",
           "PSF": r"PYTHON SOFTWARE FOUNDATION LICENSE|\bPSF-2\.0\b", "Bitstream Vera": r"Bitstream Vera", "Boost": r"Boost Software License", "LLVM-Ausnahme": r"LLVM[- ]Exception"}


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def kennungen(text: str, muster: dict[str, str]) -> list[str]:
    flach = " ".join(text.split())
    gross_klein = 0 if muster is WEITERE else re.I  # GNU-Lizenzen stehen auch in gemischter Schreibung da
    return [k for k, m in muster.items() if re.search(m, flach, re.I if k in ("zlib", "0BSD oder gemeinfrei") else gross_klein)]


def verboten_im_ausdruck(ausdruck: str) -> list[str]:
    """SPDX-Ausdruck aus einer Stückliste: eine Wahlmöglichkeit mit OR ohne Copyleft genügt."""
    wege = [kennungen(w, COPYLEFT) for w in re.split(r"\bOR\b", ausdruck)]
    return [] if not all(wege) else sorted({k for w in wege for k in w})


class Sammlung:
    def __init__(self, ziel: Path):
        self.ziel, self.komponenten = ziel, []
        shutil.rmtree(ziel / "texte", ignore_errors=True)
        (ziel / "texte").mkdir(parents=True)

    def neu(self, name: str, art: str, lizenz: str, version: str = "") -> dict:
        k = {"komponente": name, "art": art, "version": version, "lizenz": lizenz, "texte": [], "eingebundene_bibliotheken": [], "bestandteile_laut_stueckliste": []}
        self.komponenten.append(k)
        return k

    def nimm(self, k: dict, quelle: Path, name: str) -> None:
        daten = quelle.read_bytes()
        flach = re.sub(r"[^A-Za-z0-9._+-]+", "_", name).strip("._")
        ordner = self.ziel / "texte" / re.sub(r"[^A-Za-z0-9._+-]+", "_", k["komponente"])
        ordner.mkdir(exist_ok=True)
        (ordner / flach).write_bytes(daten)
        k["texte"].append({"datei": f"{ordner.name}/{flach}", "quelle": name, "sha256": hashlib.sha256(daten).hexdigest()})

    def text(self, t: dict) -> str:
        return (self.ziel / "texte" / t["datei"]).read_text(encoding="utf-8", errors="replace")


def paket(s: Sammlung, name: str, lizenz: str, dist: metadata.Distribution | None) -> None:
    k = s.neu(name, "Python-Paket", lizenz, dist.version if dist else "nicht installiert")
    if dist is None:
        return
    for eintrag in sorted(dist.files or [], key=str):
        pfad, datei = str(eintrag).replace("\\", "/"), Path(dist.locate_file(eintrag))
        if not datei.is_file() or "__pycache__" in pfad:
            continue  # entfernt (etwa die Schriften) oder nur im Verzeichnis geführt
        if pfad.lower().endswith(BIBLIOTHEK) or ".so." in pfad:
            if re.search(r"(\.libs|\.dylibs)/", pfad):
                k["eingebundene_bibliotheken"].append(pfad)
        elif ".dist-info/sboms/" in pfad and pfad.endswith(".json"):
            for c in json.loads(datei.read_text(encoding="utf-8")).get("components", []):
                ausdruck = " AND ".join(x.get("expression") or x.get("license", {}).get("id") or x.get("license", {}).get("name", "") for x in c.get("licenses", []))
                k["bestandteile_laut_stueckliste"].append({"name": c.get("name"), "version": c.get("version", ""), "lizenz": ausdruck})
            s.nimm(k, datei, pfad.split(".dist-info/", 1)[1])
        elif TEXTNAME.search(pfad) and not pfad.lower().endswith(KEIN_TEXT):
            s.nimm(k, datei, pfad.split(".dist-info/", 1)[-1])


def sammle(ziel: Path, umfang: dict, suchpfad: list[str] | None = None, llama: Path | None = None, system_doc: Path | None = None, wurzel: Path = ROOT) -> dict:
    s = Sammlung(ziel)
    dists = {}
    for d in metadata.distributions(**({"path": suchpfad} if suchpfad else {})):
        dists.setdefault(normal(d.metadata["Name"]), d)

    eigen = s.neu("Vyvy AI", "eigener Code", "AGPL-3.0-only")
    for n in ("LICENSE", "NOTICE"):
        if (wurzel / n).is_file():
            s.nimm(eigen, wurzel / n, n)
    for name, p in umfang.get("pakete", {}).items():
        paket(s, name, p["lizenz"], dists.get(normal(name)))

    laufzeit = umfang.get("laufzeit")
    if laufzeit:
        k = s.neu("llama.cpp", "Laufzeit", laufzeit["lizenz"], laufzeit["commit"])
        if llama:
            for datei in sorted(p for p in llama.rglob("*") if p.is_file() and ".git" not in p.parts and re.match(r"(?i)(licen[cs]e|copying|notice)", p.name) and p.suffix not in KEIN_TEXT):
                s.nimm(k, datei, datei.relative_to(llama).as_posix())

    # Gewichte und Systemprogramme bringen hier keine eigene Datei mit: der Volltext der Apache-Lizenz aus einem Paket, das ihn enthält
    apache = next(((k, t) for k in s.komponenten for t in k["texte"] if all(x in " ".join(s.text(t).split()) for x in ("Apache License Version 2.0, January 2004", "END OF TERMS AND CONDITIONS"))), None)
    for art, teile in (("Modell", umfang.get("modelle", [])), ("Systemprogramm", umfang.get("systemprogramme", []))):
        for t in teile:
            k = s.neu(t["name"], art, t["lizenz"], t.get("revision") or t.get("version", ""))
            if t["lizenz"] == "Apache-2.0" and apache:
                s.nimm(k, s.ziel / "texte" / apache[1]["datei"], f"Apache-2.0-Volltext aus {apache[0]['komponente']}")
    if system_doc and system_doc.is_dir():
        for ordner in sorted(p for muster in ("tesseract-ocr*", "libtesseract*", "liblept*", "libleptonica*") for p in system_doc.glob(muster)):
            if (ordner / "copyright").is_file():
                s.nimm(s.neu(ordner.name, "Systempaket", "siehe Text"), ordner / "copyright", "copyright")

    offen = [f"{k['komponente']}: kein Lizenztext gefunden" for k in s.komponenten
             if not any(not NUR_NAMEN.match(Path(t["quelle"]).name) and "sboms/" not in t["quelle"] for t in k["texte"])]
    by_name = {normal(k["komponente"]): k for k in s.komponenten}
    for teil in umfang.get("mitgebrachte_teile", []):
        muster, k = teil.get("text"), by_name.get(normal(teil["in"]))
        if muster and not (k and any(fnmatch.fnmatch(Path(t["quelle"]).name, muster) for t in k["texte"])):
            offen.append(f"{teil['teil']} (in {teil['in']}): Text {muster} fehlt")

    erklaert = {(normal(e["komponente"]), e["kennung"]): e["erklaerung"] for e in umfang.get("lizenzfunde_erklaert", [])}
    copyleft, weitere = [], []
    for k in s.komponenten:
        if k["art"] == "eigener Code":
            continue
        genannt = set()
        for t in k["texte"]:
            if "sboms/" in t["quelle"]:
                continue  # Stücklisten werden je Bestandteil ausgewertet, ihre Werkzeugangaben sind nicht Teil der Auslieferung
            inhalt = s.text(t)
            copyleft += [{"komponente": k["komponente"], "datei": t["datei"], "kennung": x} for x in kennungen(inhalt, COPYLEFT)]
            genannt.update(kennungen(inhalt, WEITERE))
        for b in k["bestandteile_laut_stueckliste"]:
            copyleft += [{"komponente": k["komponente"], "datei": f"Stückliste: {b['name']} ({b['lizenz']})", "kennung": x} for x in verboten_im_ausdruck(b["lizenz"])]
            genannt.update(kennungen(b["lizenz"], WEITERE))
        weitere += [{"komponente": k["komponente"], "kennung": x} for x in sorted(genannt)]
    for f in copyleft:
        f["erklaerung"] = erklaert.get((normal(f["komponente"]), f["kennung"]))

    bericht = {"schema": 1, "plattform": sys.platform, "komponenten": s.komponenten, "copyleft_funde": copyleft, "weitere_lizenzen": weitere,
               "unerklaert": sorted({f"{f['komponente']}: {f['kennung']} in {f['datei']}" for f in copyleft if not f["erklaerung"]}), "offen": offen}
    with (ziel / "LIZENZTEXTE.txt").open("w", encoding="utf-8") as aus:
        for k in s.komponenten:
            for t in k["texte"]:
                if "sboms/" not in t["quelle"]:
                    aus.write(f"\n{'=' * 100}\n{k['komponente']} {k['version']} – {k['lizenz']} – {t['quelle']}\n{'=' * 100}\n\n{s.text(t).rstrip()}\n")
    (ziel / "verzeichnis.json").write_text(json.dumps(bericht, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return bericht


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--ziel", type=Path, required=True)
    p.add_argument("--llama-quelle", type=Path)
    p.add_argument("--system-doc", type=Path)
    a = p.parse_args(argv)
    umfang = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    b = sammle(a.ziel, umfang, llama=a.llama_quelle, system_doc=a.system_doc)
    zusammen = {f"{f['komponente']}: {f['kennung']}": f["erklaerung"] or "NICHT ERKLÄRT" for f in b["copyleft_funde"]}
    print(f"{len(b['komponenten'])} Bestandteile, {sum(len(k['texte']) for k in b['komponenten'])} Dateien in {a.ziel}")
    print("Copyleft-Funde:", json.dumps(zusammen, ensure_ascii=False, indent=1))
    print("Weitere Lizenzen:", ", ".join(sorted({f"{w['komponente']}: {w['kennung']}" for w in b["weitere_lizenzen"]})))
    for zeile in b["offen"] + b["unerklaert"]:
        print("OFFEN:", zeile)
    return 1 if b["offen"] or b["unerklaert"] else 0


if __name__ == "__main__":
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
