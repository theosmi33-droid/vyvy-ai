#!/usr/bin/env python3
"""Sammelt die Lizenztexte aller mitgelieferten Bestandteile aus der tatsächlich installierten Umgebung (Kriterium 4.1). Was mitgeliefert wird, steht in core/lieferumfang.json.

    python tools/schriften_beschneiden.py                                   wie bei der Auslieferung zuerst: entfernt die ungenutzten Schriften
    python tools/lizenztexte.py --ziel ORDNER [--llama-quelle ORDNER] [--system-doc /usr/share/doc] [--rust] [--vcpkg ORDNER/installed [--paket ORDNER]] [--python ORDNER] [--eigenbau ORDNER]

--rust holt die Texte der in die Python-Pakete eingebauten Rust-Bausteine (lädt Quellen von PyPI, crates.io und rust-lang, jede Kiste gegen die Prüfsumme in Cargo.lock; nichts davon wird ausgeführt).
--vcpkg nimmt die Texte des mit vcpkg gebauten Windows-Pakets von tesseract; --paket nennt dazu jede Datei der Microsoft-Laufzeit im fertigen Paketordner.

Ergebnis in ORDNER: texte/<Bestandteil>/…, LIZENZTEXTE.txt (alles hintereinander, für das Installationspaket) und verzeichnis.json (je Bestandteil Version, Lizenz, Dateien mit Prüfsumme,
eingebundene Bibliotheken; dazu Funde abweichender Lizenzen und was fehlt). Rückgabe 1, wenn ein Text fehlt oder ein Copyleft-Fund in core/lieferumfang.json nicht erklärt ist. Keine Rechtsberatung.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Dateien der Microsoft-C/C++-Laufzeit; in Python-Rädern auch mit angehängter Kennung
LAUFZEIT = re.compile(r"(?i)^(vcruntime|msvcp|concrt|vccorlib|vcomp)\d+([_-][0-9a-z_]+)?\.dll$")
TEXTNAME = re.compile(r"(?i)(licen[cs]e|copying|copyright|notice|authors|contributors)[^/]*$|(^|/)(licenses|LICENSES|BUILD_LICENSES)/")
NUR_NAMEN = re.compile(r"(?i)^(authors|contributors)")
KEIN_TEXT = (".py", ".pyc", ".pyi", ".so", ".pyd", ".dll", ".dylib")
BIBLIOTHEK = (".so", ".pyd", ".dll", ".dylib")
CRATE_TEXT = re.compile(r"(?i)^(licen[cs]e|copying|copyright|notice|unlicense)")
# Pfade, die der Rust-Übersetzer in die fertigen Dateien schreibt: welche Kisten darin stecken und mit welcher Fassung des Übersetzers gebaut wurde
BINAER_KISTE = re.compile(rb"(?:index\.crates\.io-[0-9a-f]+|[/\\]rust[/\\]deps)[/\\]([A-Za-z0-9_-]+?)-(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+?)?)[/\\]")
BINAER_RUSTC = re.compile(rb"[/\\]rustc[/\\]([0-9a-f]{40})[/\\]")
RUST_QUELLE = "https://raw.githubusercontent.com/rust-lang/rust/{}/{}"
# Copyleft und eingeschränkte Lizenzen: jeder Fund braucht eine Erklärung
COPYLEFT = {"AGPL": r"AFFERO GENERAL PUBLIC|\bAGPL", "LGPL": r"GNU (LESSER|LIBRARY) GENERAL PUBLIC|\bLGPL", "GPL": r"GNU GENERAL PUBLIC|\bGPL", "MPL": r"Mozilla Public License|\bMPL\b",
            "EPL": r"Eclipse Public License|\bEPL-\d", "CDDL": r"\bCDDL\b", "CC-BY": r"Creative Commons|\bCC[- ]BY\b"}
# nicht in der Liste des Eigentümers namentlich, ohne Copyleft: werden genannt
WEITERE = {"FreeType License": r"FreeType Project LICENSE|\bFTL\b", "IJG": r"Independent JPEG Group", "libtiff": r"Sam Leffler", "zlib": r"provided 'as-is', without any express or implied",
           "libpng": r"PNG Reference Library License", "Unicode": r"UNICODE LICENSE|Unicode License|Unicode-3\.0|Unicode-DFS", "0BSD oder gemeinfrei": r"\b0BSD\b|in(to)? the public domain",
           "PSF": r"PYTHON SOFTWARE FOUNDATION LICENSE|\bPSF-2\.0\b", "Bitstream Vera": r"Bitstream Vera", "Boost": r"Boost Software License", "LLVM-Ausnahme": r"LLVM[- ]Exception"}


# Der Zusatz "LLVM Exceptions" zur Apache-Lizenz nennt die GPLv2 nur, um das Verbinden mit solcher Software zusätzlich zu erlauben: kein Fund. Jede andere Nennung bleibt einer.
LLVM_ZUSATZ = re.compile(r"In addition, if you combine or link compiled forms of this Software with software that is licensed under the GPLv2 .{0,700}?with respect to the Combined Software\.")


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def kennungen(text: str, muster: dict[str, str]) -> list[str]:
    flach = " ".join(text.split())
    if muster is COPYLEFT:
        flach = LLVM_ZUSATZ.sub("", flach)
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


def hole(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "lizenztexte/1"}), timeout=120) as antwort:
        return antwort.read()


def geprueft(url: str, sha256: str, holer) -> bytes:
    daten = holer(url)
    if hashlib.sha256(daten).hexdigest() != sha256:
        raise ValueError(f"Prüfsumme passt nicht: {url}")
    return daten


def tar_dateien(daten: bytes, gesucht) -> dict[str, bytes]:
    """Liest nur die gesuchten Dateien in den Speicher; nichts wird entpackt oder ausgeführt. Schlüssel ohne den obersten Ordner."""
    with tarfile.open(fileobj=io.BytesIO(daten), mode="r:gz") as tar:
        return {m.name.split("/", 1)[1]: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile() and "/" in m.name and gesucht(m.name.split("/", 1)[1])}


def cargo_lock_aus_sdist(name: str, version: str, holer) -> str:
    angaben = json.loads(holer(f"https://pypi.org/pypi/{name}/{version}/json"))
    sdist = next(u for u in angaben["urls"] if u["packagetype"] == "sdist")
    locks = tar_dateien(geprueft(sdist["url"], sdist["digests"]["sha256"], holer), lambda n: n.rsplit("/", 1)[-1] == "Cargo.lock")
    return locks[min(locks, key=lambda n: n.count("/"))].decode("utf-8")


def im_binaer(dist: metadata.Distribution) -> tuple[set[tuple[str, str]], set[str]]:
    kisten, fassungen = set(), set()
    for eintrag in dist.files or []:
        datei = Path(dist.locate_file(eintrag))
        if datei.suffix in (".so", ".pyd") and datei.is_file():
            daten = datei.read_bytes()
            kisten |= {(a.decode(), b.decode()) for a, b in BINAER_KISTE.findall(daten)}
            fassungen |= {h.decode() for h in BINAER_RUSTC.findall(daten)}
    return kisten, fassungen


def nimm_bytes(s: Sammlung, k: dict, daten: bytes, name: str) -> None:
    zwischen = s.ziel / ".zwischen"
    zwischen.write_bytes(daten)
    s.nimm(k, zwischen, name)
    zwischen.unlink()


def kisten(s: Sammlung, k: dict, lock: str, apache: bytes | None, ohne_text: dict[str, str], holer) -> list[str]:
    """Je Kiste aus Cargo.lock die Lizenztexte aus dem Paket von crates.io. Enthält auch Kisten, die nur zum Bauen oder auf anderen Plattformen gebraucht werden."""
    import tomllib

    offen, apache_fuer = [], []
    for c in tomllib.loads(lock).get("package", []):
        quelle, kiste = c.get("source"), f"{c['name']}-{c['version']}"
        if quelle is None:
            continue  # Teil des Pakets selbst, dessen Lizenztext gilt
        if not (quelle.startswith("registry+") and "crates.io" in quelle):
            offen.append(f"{k['komponente']}: {kiste} stammt nicht von crates.io")
            continue
        dateien = tar_dateien(geprueft(f"https://static.crates.io/crates/{c['name']}/{kiste}.crate", c["checksum"], holer),
                              lambda n: n == "Cargo.toml" or bool(CRATE_TEXT.match(n.rsplit("/", 1)[-1]) and not n.endswith(".rs")))
        angaben = tomllib.loads(dateien.pop("Cargo.toml", b"").decode("utf-8")).get("package", {})
        lizenz = str(angaben.get("license") or "").replace("/", " OR ")
        k["bestandteile_laut_stueckliste"].append({"name": c["name"], "version": c["version"], "lizenz": lizenz or "nicht angegeben"})
        for n, daten in sorted(dateien.items()):
            nimm_bytes(s, k, daten, f"{kiste}/{n}")
        if dateien:
            continue
        if apache and re.search(r"\bApache-2\.0\b(?! WITH)", lizenz) and " AND " not in lizenz:
            apache_fuer.append(kiste)
        elif c["name"] not in ohne_text:
            offen.append(f"{k['komponente']}: {kiste} ({lizenz or 'ohne Angabe'}) bringt keinen Lizenztext mit und erlaubt nicht wahlweise Apache-2.0")
        else:
            k.setdefault("ohne_text", []).append({"kiste": kiste, "lizenz": lizenz, "grund": ohne_text[c["name"]]})
    if apache_fuer:
        k["apache_gewaehlt_ohne_eigene_datei"] = apache_fuer
        nimm_bytes(s, k, apache, "Apache-2.0-Volltext für Kisten ohne eigene Textdatei.txt")
    return offen


def rust_bausteine(s: Sammlung, pakete: list[str], dists: dict, apache: bytes | None, ohne_text: dict[str, str], holer) -> list[str]:
    offen, uebersetzer = [], {}
    for name in pakete:
        dist = dists.get(normal(name))
        if dist is None:
            offen.append(f"Rust-Bausteine in {name}: Paket nicht installiert")
            continue
        k = s.neu(f"Rust-Bausteine in {name}", "Rust-Bausteine", "je Kiste, siehe Liste", dist.version)
        offen += kisten(s, k, cargo_lock_aus_sdist(name, dist.version, holer), apache, ohne_text, holer)
        gefunden, fassungen = im_binaer(dist)
        k["im_binaer_nachgewiesen"] = sorted(f"{a}-{b}" for a, b in gefunden)
        if not gefunden:
            offen.append(f"Rust-Bausteine in {name}: in den fertigen Dateien keine Kiste erkennbar, Abgleich mit Cargo.lock nicht möglich")
        for f in fassungen:
            uebersetzer.setdefault(f, []).append(name)
        if not fassungen:
            offen.append(f"Rust-Standardbibliothek in {name}: Fassung des Übersetzers nicht erkennbar")
    for fassung, in_paketen in sorted(uebersetzer.items()):
        k = s.neu(f"Rust-Standardbibliothek {fassung[:9]} (in {', '.join(in_paketen)})", "Rust-Bausteine", "MIT OR Apache-2.0", fassung)
        for n in ("LICENSE-APACHE", "LICENSE-MIT", "COPYRIGHT", "library/compiler-builtins/LICENSE.txt"):
            try:
                nimm_bytes(s, k, holer(RUST_QUELLE.format(fassung, n)), n)
            except OSError as fehler:
                offen.append(f"{k['komponente']}: {n} nicht abrufbar ({fehler})")
        offen += kisten(s, k, holer(RUST_QUELLE.format(fassung, "library/Cargo.lock")).decode("utf-8"), apache, ohne_text, holer)
    # was nachweislich in den Dateien steckt, muss in einer der Listen vorkommen
    erfasst = {(b["name"], b["version"]) for k in s.komponenten if k["art"] == "Rust-Bausteine" for b in k["bestandteile_laut_stueckliste"]}
    for k in s.komponenten:
        fehlt = sorted(set(k.get("im_binaer_nachgewiesen", [])) - {f"{a}-{b}" for a, b in erfasst})
        offen += [f"{k['komponente']}: {x} steckt in der fertigen Datei, steht aber in keiner Cargo.lock" for x in fehlt]
    return offen


def windows_paket(s: Sammlung, vorgabe: dict, installiert: Path, wurzel: Path) -> list[str]:
    """Die von vcpkg installierten Bestandteile des tesseract-Pakets, je mit der Datei share/<Name>/copyright."""
    triplet = vorgabe["triplet"]
    namen = sorted({p.name.split("_")[0] for p in (installiert / "vcpkg" / "info").glob(f"*_{triplet}.list")})
    for name in namen:
        share = installiert / triplet / "share" / name
        angaben = {}
        if (share / "vcpkg.spdx.json").is_file():
            angaben = next(iter(json.loads((share / "vcpkg.spdx.json").read_text(encoding="utf-8")).get("packages", [])), {})
        k = s.neu(f"tesseract für Windows: {name}", "Windows-Paket", angaben.get("licenseConcluded", "NOASSERTION"), angaben.get("versionInfo", ""))
        if (share / "copyright").is_file():
            s.nimm(k, share / "copyright", "copyright")
    offen = []
    for name, datei in vorgabe.get("hinweise", {}).items():  # Pflichtangaben, die die Lizenzdatei von vcpkg nicht enthält
        k = next((k for k in s.komponenten if k["komponente"] == f"tesseract für Windows: {name}"), None)
        if k and (wurzel / datei).is_file():
            s.nimm(k, wurzel / datei, Path(datei).name)
        else:
            offen.append(f"tesseract für Windows: Hinweis {datei} zu {name} fehlt")
    if namen != sorted(vorgabe["bestandteile"]):
        offen.append(f"tesseract für Windows: Bestandteile weichen ab, zusätzlich {sorted(set(namen) - set(vorgabe['bestandteile']))}, fehlt {sorted(set(vorgabe['bestandteile']) - set(namen))}")
    return offen


def microsoft_laufzeit(s: Sammlung, hinweis: Path, paket_ordner: Path) -> list[str]:
    """Jede Datei der Microsoft-Laufzeit im Paket (neben tesseract und in den Python-Rädern) mit Prüfsumme und Hinweis."""
    funde = sorted(p for p in paket_ordner.rglob("*.dll") if LAUFZEIT.match(p.name))
    if not funde or not hinweis.is_file():
        return ["Microsoft Visual C++ Runtime: " + ("im Paket nicht gefunden" if not funde else "Hinweistext fehlt")]
    k = s.neu("Microsoft Visual C++ Runtime", "Windows-Paket", "Microsoft-Redistributable (keine freie Lizenz)")
    liste = "".join(f"{p.relative_to(paket_ordner).as_posix()}  {hashlib.sha256(p.read_bytes()).hexdigest()}\n" for p in funde)
    nimm_bytes(s, k, hinweis.read_bytes() + liste.encode("utf-8"), hinweis.name)
    return []


def eigenbau(s: Sammlung, arbeit: Path, quellen: dict) -> list[str]:
    """libxml2 und libxslt stecken im selbst gebauten lxml: ihre Copyright-Dateien und die Hinweise einzelner Quelldateien, die abweichen (dict.c, list.c)."""
    offen = []
    for name, dateien in (("libxml2", ("dict.c", "list.c")), ("libxslt", ())):
        version = quellen[name][0]
        ordner = arbeit / f"{name}-{version}"
        k = s.neu(name, "Eigenbau in lxml", "MIT", version)
        if not (ordner / "Copyright").is_file():
            offen.append(f"{name}: Copyright-Datei fehlt in {ordner.name}")
            continue
        s.nimm(k, ordner / "Copyright", "Copyright")
        for datei in dateien:
            quelle = (ordner / datei).read_text(encoding="utf-8", errors="replace") if (ordner / datei).is_file() else ""
            kopf = next((b for b in re.findall(r"/\*.*?\*/", quelle, re.S) if "Copyright" in b), "")
            if kopf:
                nimm_bytes(s, k, kopf.encode("utf-8"), f"Copyright-Hinweis aus {datei}")
            else:
                offen.append(f"{name}: kein Copyright-Hinweis in {datei} gefunden")
    return offen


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


def sammle(ziel: Path, umfang: dict, suchpfad: list[str] | None = None, llama: Path | None = None, system_doc: Path | None = None, wurzel: Path = ROOT,
           holer=None, vcpkg: Path | None = None, plattform: str = sys.platform,
           paket_ordner: Path | None = None, python: Path | None = None, eigen_quellen: Path | None = None) -> dict:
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

    offen = []
    if python:
        angaben = umfang["python_windows"]
        k = s.neu("Python (einbettbare Fassung)", "Laufzeit", angaben["lizenz"], angaben["version"])
        if (python / "LICENSE.txt").is_file():
            s.nimm(k, python / "LICENSE.txt", "LICENSE.txt")
    if eigen_quellen:
        sys.path.append(str(ROOT / "tools"))
        from lxml_eigenbau import QUELLEN

        offen += eigenbau(s, eigen_quellen, QUELLEN)
    if umfang.get("rust_bausteine"):
        if holer:
            volltext = (s.ziel / "texte" / apache[1]["datei"]).read_bytes() if apache else None
            offen += rust_bausteine(s, umfang["rust_bausteine"], dists, volltext, {e["kiste"]: e["grund"] for e in umfang.get("rust_ohne_text", [])}, holer)
        else:
            offen.append("Rust-Bausteine: ohne --rust nicht eingesammelt")
    if umfang.get("windows_tesseract"):
        if vcpkg:
            vorgabe = umfang["windows_tesseract"]
            offen += windows_paket(s, vorgabe, vcpkg, wurzel)
            if paket_ordner and vorgabe.get("microsoft_laufzeit"):
                offen += microsoft_laufzeit(s, wurzel / vorgabe["microsoft_laufzeit"], paket_ordner)
        elif plattform == "win32":
            offen.append("tesseract für Windows: ohne --vcpkg nicht eingesammelt")

    offen += [f"{k['komponente']}: kein Lizenztext gefunden" for k in s.komponenten
              if not any(not NUR_NAMEN.match(Path(t["quelle"]).name) and "sboms/" not in t["quelle"] for t in k["texte"])]
    by_name = {normal(k["komponente"]): k for k in s.komponenten}
    for teil in umfang.get("mitgebrachte_teile", []):
        muster, k = teil.get("text"), by_name.get(normal(teil["in"]))
        if muster and not (k and any(fnmatch.fnmatch(Path(t["quelle"]).name, muster) for t in k["texte"])):
            offen.append(f"{teil['teil']} (in {teil['in']}): Text {muster} fehlt")

    erklaert = umfang.get("lizenzfunde_erklaert", [])  # "komponente" und "datei" dürfen Platzhalter enthalten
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
        f["erklaerung"] = next((e["erklaerung"] for e in erklaert if e["kennung"] == f["kennung"] and fnmatch.fnmatchcase(normal(f["komponente"]), normal(e["komponente"]))
                                and fnmatch.fnmatchcase(f["datei"], e.get("datei", "*"))), None)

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
    p.add_argument("--rust", action="store_true")
    p.add_argument("--vcpkg", type=Path)
    p.add_argument("--paket", type=Path)
    p.add_argument("--python", type=Path, help="Ordner der einbettbaren Python-Fassung im Windows-Paket")
    p.add_argument("--eigenbau", type=Path, help="Arbeitsordner von tools/lxml_eigenbau.py (Quellen von libxml2 und libxslt)")
    a = p.parse_args(argv)
    umfang = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    b = sammle(a.ziel, umfang, llama=a.llama_quelle, system_doc=a.system_doc, holer=hole if a.rust else None, vcpkg=a.vcpkg, paket_ordner=a.paket, python=a.python, eigen_quellen=a.eigenbau)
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
