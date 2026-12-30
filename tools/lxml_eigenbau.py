#!/usr/bin/env python3
"""lxml selbst bauen, ohne GNU libiconv mitzuliefern, und am Ergebnis nachweisen, was darin steckt (Kriterium 4.1). Läuft in .github/workflows/lxml-eigenbau.yml, nicht auf einem Arbeitsrechner.

    python tools/lxml_eigenbau.py bauen --variante ohne-iconv --arbeit ORDNER --aus ORDNER     libxml2 und libxslt statisch, lxml-Rad daraus
    python tools/lxml_eigenbau.py pruefen --aus DATEI.json [--arbeit ORDNER] [--variante V]    das installierte lxml untersuchen (Abhängigkeiten, Symbole, Kodierungen)
    python tools/lxml_eigenbau.py vergleich AMTLICH.xml EIGEN.xml --aus DATEI.json             Testergebnisse beider Räder nebeneinander; Rückgabe 1 bei neuem Fehlschlag

Varianten: `ohne-iconv` baut libxml2 ganz ohne iconv und ICU; `system-iconv` (nur Linux und macOS) bindet die iconv-Funktion des Betriebssystems (glibc beziehungsweise /usr/lib/libiconv.2.dylib);
`system-icu` (nur Windows) bindet die icu.dll, die Windows 10 ab Version 1903 selbst mitbringt. Was vom Betriebssystem kommt, wird nicht mitgeliefert.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# Quellen mit fester Prüfsumme: GNOME veröffentlicht die .sha256sum neben dem Archiv, PyPI nennt die des Quellpakets
QUELLEN = {
    "libxml2": ("2.15.4", "https://download.gnome.org/sources/libxml2/2.15/libxml2-2.15.4.tar.xz", "98087fd181d9070724f3fbc65c7377db03038eb92bd882374daff44940138821"),
    "libxslt": ("1.1.45", "https://download.gnome.org/sources/libxslt/1.1/libxslt-1.1.45.tar.xz", "9acfe68419c4d06a45c550321b3212762d92f41465062ca4ea19e632ee5d216e"),
    "lxml": ("6.2.1", "https://files.pythonhosted.org/packages/7c/b6/bf9f4746ced527642368ca56a9afe7f8c640fbf672c0f3d64d90f3d4a11f/lxml-6.2.1.tar.gz",
             "6cb01e7459e7a99d0e446ef323ec4e2c50549407d606756d1ed5f3e0dc82b8c6"),
}
# Ersetzt in setupinfo.py von lxml die Angaben, woher Köpfe und Bibliotheken kommen: aus dem eigenen Präfix, nie vom System
UMLENKUNG = '''

# --- tools/lxml_eigenbau.py ---
import os as _os
_inc, _lib, _def = include_dirs, library_dirs, define_macros
def include_dirs(*a):
    return _os.environ["VYVY_LXML_INCLUDE"].split(_os.pathsep) + _inc(*a)
def library_dirs(*a):
    return [_os.environ["VYVY_LXML_LIBDIR"]] + _lib(*a)
def libraries():
    return _os.environ["VYVY_LXML_LIBS"].split()
def define_macros():
    return _def() + [("LIBXML_STATIC", None), ("LIBXSLT_STATIC", None), ("LIBEXSLT_STATIC", None)]
'''
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
VARIANTEN = ("ohne-iconv", "system-iconv", "system-icu")


def lauf(*befehl: str, **kw) -> None:
    print("+", " ".join(befehl), flush=True)
    subprocess.run(befehl, check=True, **kw)


def ausgabe(*befehl: str) -> str:
    return subprocess.run(befehl, capture_output=True, text=True, errors="replace", check=True).stdout


def holen(name: str, arbeit: Path) -> Path:
    version, url, summe = QUELLEN[name]
    datei = arbeit / url.rsplit("/", 1)[1]
    urllib.request.urlretrieve(url, datei)
    ist = hashlib.sha256(datei.read_bytes()).hexdigest()
    if ist != summe:
        raise SystemExit(f"{datei.name}: Prüfsumme {ist} statt {summe}")
    with tarfile.open(datei) as archiv:
        archiv.extractall(arbeit, filter="data")
    return arbeit / f"{name}-{version}"


def cmake(quelle: Path, praefix: Path, *optionen: str) -> None:
    bau = quelle / "bau"
    gemeinsam = [f"-DCMAKE_INSTALL_PREFIX={praefix}", f"-DCMAKE_PREFIX_PATH={praefix}", "-DCMAKE_INSTALL_LIBDIR=lib", "-DCMAKE_BUILD_TYPE=Release",
                 "-DBUILD_SHARED_LIBS=OFF", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON"]
    if MAC:
        gemeinsam.append("-DCMAKE_OSX_DEPLOYMENT_TARGET=11.0")
    lauf("cmake", "-S", str(quelle), "-B", str(bau), *gemeinsam, *optionen)
    lauf("cmake", "--build", str(bau), "--config", "Release", "--parallel")
    lauf("cmake", "--install", str(bau), "--config", "Release")


def windows_icu(arbeit: Path) -> list[str]:
    """Die ICU des Betriebssystems aus dem Windows SDK. Das SDK hat nur den Sammelkopf icu.h; libxml2 erwartet die Namen unicode/*.h."""
    wurzel = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits" / "10"
    lib = max(wurzel.glob("Lib/*/um/x64/icu.lib"), key=lambda p: tuple(int(x) for x in p.parts[-4].split(".")))
    koepfe = arbeit / "icu-koepfe"
    (koepfe / "unicode").mkdir(parents=True, exist_ok=True)
    for name in ("ucnv.h", "ucnv_err.h", "ustring.h", "utypes.h", "uvernum.h"):
        (koepfe / "unicode" / name).write_text("#include <icu.h>\n", encoding="ascii")
    bibliotheken = [f"-DICU_{teil}_LIBRARY_RELEASE={lib.as_posix()}" for teil in ("UC", "DATA", "I18N")]  # ohne _RELEASE überschreibt FindICU die Angabe
    return ["-DLIBXML2_WITH_ICU=ON", f"-DICU_INCLUDE_DIR={koepfe.as_posix()}", *bibliotheken]


def bauen(variante: str, arbeit: Path, aus: Path) -> None:
    if WINDOWS and variante == "system-iconv":
        raise SystemExit("Windows hat keine iconv-Funktion im Betriebssystem")
    if not WINDOWS and variante == "system-icu":
        raise SystemExit("system-icu gibt es nur für Windows")
    arbeit, aus = arbeit.resolve(), aus.resolve()
    arbeit.mkdir(parents=True, exist_ok=True)
    aus.mkdir(parents=True, exist_ok=True)
    praefix = arbeit / "praefix"
    if WINDOWS:
        os.environ["CL"] = "/Brepro"  # ohne Zeitstempel übersetzen, damit zwei Bauten desselben Stands gleich sind
    iconv = "ON" if variante == "system-iconv" else "OFF"
    icu = windows_icu(arbeit) if variante == "system-icu" else ["-DLIBXML2_WITH_ICU=OFF"]
    cmake(holen("libxml2", arbeit), praefix, f"-DLIBXML2_WITH_ICONV={iconv}", *icu, "-DLIBXML2_WITH_ZLIB=OFF", "-DLIBXML2_WITH_LZMA=OFF",
          "-DLIBXML2_WITH_PYTHON=OFF", "-DLIBXML2_WITH_MODULES=OFF", "-DLIBXML2_WITH_SCHEMATRON=ON", "-DLIBXML2_WITH_TESTS=OFF", "-DLIBXML2_WITH_PROGRAMS=OFF")
    cmake(holen("libxslt", arbeit), praefix, "-DLIBXSLT_WITH_CRYPTO=OFF", "-DLIBXSLT_WITH_MODULES=OFF", "-DLIBXSLT_WITH_PYTHON=OFF", "-DLIBXSLT_WITH_TESTS=OFF",
          "-DLIBXSLT_WITH_PROGRAMS=OFF", *icu[1:])  # die Paketdatei von libxml2 sucht die ICU erneut

    lxml = holen("lxml", arbeit)
    with (lxml / "setupinfo.py").open("a", encoding="utf-8") as f:
        f.write(UMLENKUNG)
    env = dict(os.environ, VYVY_LXML_INCLUDE=os.pathsep.join([str(praefix / "include" / "libxml2"), str(praefix / "include")]), VYVY_LXML_LIBDIR=str(praefix / "lib"))
    if WINDOWS:
        statisch = [p.stem for p in (praefix / "lib").glob("*.lib")]
        ordnung = [next(s for s in statisch if teil in s.lower()) for teil in ("libexslt", "libxslt", "libxml2")]
        env["VYVY_LXML_LIBS"] = " ".join(ordnung + ["ws2_32", "bcrypt", "advapi32"] + (["icu"] if variante == "system-icu" else []))
        env["LINK"] = "/MAP /Brepro"  # je Modul eine Zuordnung neben der .pyd: sie nennt jede Bibliothek, aus der Code stammt
    else:
        env["VYVY_LXML_LIBS"] = " ".join(["exslt", "xslt", "xml2", "m"] + (["iconv"] if MAC and variante == "system-iconv" else []))
        env["LDFLAGS"] = env.get("LDFLAGS", "") + " -Wl,-t"  # der Binder nennt jede gelesene Datei
        env["PATH"] = f"{praefix / 'bin'}{os.pathsep}{env['PATH']}"
        for var, werkzeug in (("XML2_CONFIG", "xml2-config"), ("XSLT_CONFIG", "xslt-config")):
            if (praefix / "bin" / werkzeug).is_file():
                env[var] = str(praefix / "bin" / werkzeug)
        if MAC:
            env["MACOSX_DEPLOYMENT_TARGET"] = "11.0"
    print("Bibliotheken im Präfix:", sorted(p.name for p in (praefix / "lib").iterdir()), flush=True)
    with (aus / "bau-lxml.log").open("w", encoding="utf-8") as log:
        r = subprocess.run([sys.executable, "-m", "pip", "wheel", "-v", "--no-deps", "--no-cache-dir", "-w", str(aus / "rad"), str(lxml)], env=env, stdout=log, stderr=subprocess.STDOUT)
    if r.returncode:
        print((aus / "bau-lxml.log").read_text(encoding="utf-8", errors="replace")[-12000:])
        raise SystemExit("Bau von lxml gescheitert")


# ---------- Untersuchung des installierten Pakets ----------

SPRACHEN = {"de": "Grüße aus Köln: ÄÖÜ äöü ß", "euro": "Betrag 1.234,56 € „netto“ – fällig", "fr": "Café à Genève, ça coûte", "pl": "Łódź, żółć, ść", "gr": "Καλημέρα",
            "ru": "Счёт на оплату", "tr": "İstanbul ışığı", "ja": "請求書です", "zh": "发票金额", "tw": "發票金額", "ko": "청구서", "ascii": "Rechnung 4711"}
# (Kodierung im XML-Kopf, Python-Codec, Textprobe)
KODIERUNGEN = [("UTF-8", "utf-8", "euro"), ("UTF-8", "utf-8-sig", "euro"), ("UTF-16", "utf-16", "euro"), ("UTF-16LE", "utf-16-le", "euro"), ("UTF-16BE", "utf-16-be", "euro"),
               ("UTF-32", "utf-32", "euro"), ("US-ASCII", "ascii", "ascii"), ("ISO-8859-1", "iso-8859-1", "de"), ("latin1", "latin-1", "de"), ("ISO-8859-2", "iso-8859-2", "pl"),
               ("ISO-8859-5", "iso-8859-5", "ru"), ("ISO-8859-7", "iso-8859-7", "gr"), ("ISO-8859-9", "iso-8859-9", "tr"), ("ISO-8859-15", "iso-8859-15", "de"),
               ("windows-1250", "cp1250", "pl"), ("windows-1251", "cp1251", "ru"), ("windows-1252", "cp1252", "euro"), ("CP1252", "cp1252", "euro"), ("windows-1253", "cp1253", "gr"),
               ("windows-1254", "cp1254", "tr"), ("IBM437", "cp437", "de"), ("IBM850", "cp850", "de"), ("macintosh", "mac-roman", "fr"), ("KOI8-R", "koi8-r", "ru"),
               ("Shift_JIS", "shift_jis", "ja"), ("EUC-JP", "euc-jp", "ja"), ("GB2312", "gb2312", "zh"), ("GBK", "gbk", "zh"), ("GB18030", "gb18030", "zh"), ("Big5", "big5", "tw"),
               ("EUC-KR", "euc-kr", "ko"), ("IBM037", "cp037", "de")]


def kodierungen(etree) -> dict[str, dict[str, str]]:
    lesen, schreiben = {}, {}
    for name, codec, probe in KODIERUNGEN:
        text = SPRACHEN[probe]
        schluessel = f"{name} (BOM)" if codec == "utf-8-sig" else name
        roh = f'<?xml version="1.0" encoding="{name}"?><a>{text}</a>'.encode(codec)
        try:
            ist = etree.fromstring(roh, etree.XMLParser(resolve_entities=False, no_network=True)).text
            lesen[schluessel] = "ok" if ist == text else "falsch gelesen"
        except Exception as e:
            lesen[schluessel] = f"Fehler: {type(e).__name__}"
        try:
            wurzel = etree.Element("a")
            wurzel.text = text
            zurueck = etree.tostring(wurzel, encoding=name, xml_declaration=True).decode(codec)
            schreiben[schluessel] = "ok" if text in zurueck or "&#" in zurueck else "falsch geschrieben"
        except Exception as e:
            schreiben[schluessel] = f"Fehler: {type(e).__name__}"
    for name, text in (("Python-Text Latin-1", "<a>Grüße</a>"), ("Python-Text BMP", "<a>5 € – „x“</a>"), ("Python-Text jenseits BMP", "<a>ok \U0001F600</a>")):
        try:
            lesen[name] = "ok" if etree.fromstring(text).text == text[3:-4] else "falsch gelesen"
        except Exception as e:
            lesen[name] = f"Fehler: {type(e).__name__}"
    return {"lesen": lesen, "schreiben": schreiben}


def _dumpbin() -> str:
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    return ausgabe(str(vswhere), "-latest", "-products", "*", "-find", r"VC\Tools\MSVC\**\bin\Hostx64\x64\dumpbin.exe").splitlines()[-1]


def binaer(datei: Path) -> dict:
    """Abhängigkeiten und Symbole einer gebauten Bibliothek, so wie die Werkzeuge der Plattform sie nennen."""
    if WINDOWS:
        d = _dumpbin()
        abhaengig = re.findall(r"(?mi)^\s+(\S+\.dll)\s*$", ausgabe(d, "/nologo", "/dependents", str(datei)))
        symbole = ausgabe(d, "/nologo", "/imports", str(datei)).splitlines()
        definiert = []  # ausgelieferte .pyd tragen keine Symboltabelle; beim Eigenbau zeigt die Zuordnung des Binders, was drin ist
    elif MAC:
        abhaengig = [z.split(" (")[0].strip() for z in ausgabe("otool", "-L", str(datei)).splitlines()[1:]]
        symbole = ausgabe("nm", str(datei)).splitlines()
        definiert = [z for z in symbole if re.search(r" [TtDdSs] ", z)]
    else:
        abhaengig = re.findall(r"\(NEEDED\).*\[(.+?)\]", ausgabe("readelf", "-d", str(datei)))
        symbole = subprocess.run(["nm", str(datei)], capture_output=True, text=True).stdout.splitlines() + ausgabe("nm", "-D", str(datei)).splitlines()
        definiert = [z for z in symbole if re.search(r" [TtWDdBbRr] ", z)]
    return {"abhaengigkeiten": abhaengig, "symbole_iconv": sorted({z.strip().split()[-1] for z in symbole if "iconv" in z.lower() and z.strip()})[:40],
            "libxml2_fest_eingebaut": any(re.search(r"\b_?xml(ReadMemory|CtxtReadMemory|ParseDocument)\b", z) for z in definiert),
            "gnu_libiconv_symbole": sorted({z.split()[-1] for z in definiert if re.search(r"\b_?libiconv", z)})}


def zuordnungen(arbeit: Path) -> dict[str, list[str]]:
    """Windows: aus den Zuordnungsdateien des Binders, aus welchen Bibliotheken Code in welche .pyd gelangt ist."""
    ergebnis = {}
    for m in (arbeit / "lxml-6.2.1" / "build").rglob("*.map"):
        text = m.read_text(encoding="utf-8", errors="replace")
        ergebnis[m.name] = sorted({t.group(1).lower() for t in re.finditer(r"\s([A-Za-z0-9_+.-]+):[A-Za-z0-9_+.-]+\.(?:obj|dll)\s*$", text, re.M)})
    return ergebnis


def befunde(variante: str | None, bericht: dict) -> list[str]:
    """Was der Eigenbau verletzt; leer heißt: kein GNU libiconv und keine fremde libxml2 im Ergebnis."""
    fehler = []
    for name, b in bericht["binaerdateien"].items():
        deps = [d.lower() for d in b["abhaengigkeiten"]]
        if b["gnu_libiconv_symbole"]:
            fehler.append(f"{name}: GNU libiconv definiert")
        if any(re.search(r"libxml2|libxslt|libexslt", d) for d in deps):
            fehler.append(f"{name}: hängt an einer fremden libxml2 oder libxslt")
        if any("iconv" in d and d != "/usr/lib/libiconv.2.dylib" for d in deps):
            fehler.append(f"{name}: eigene iconv-Bibliothek in den Abhängigkeiten")
        if variante == "ohne-iconv" and (b["symbole_iconv"] or any("iconv" in d for d in deps)):
            fehler.append(f"{name}: Verweis auf iconv trotz Bau ohne iconv")
    if variante and tuple(bericht["libxml2"]) != tuple(int(x) for x in QUELLEN["libxml2"][0].split(".")):
        fehler.append(f"läuft mit libxml2 {bericht['libxml2']}, nicht mit der gebauten")
    if variante and ("iconv" in bericht["merkmale"]) != (variante == "system-iconv"):
        fehler.append(f"Merkmal iconv passt nicht zur Variante: {bericht['merkmale']}")
    if variante and ("icu" in bericht["merkmale"]) != (variante == "system-icu"):
        fehler.append(f"Merkmal icu passt nicht zur Variante: {bericht['merkmale']}")
    for liste in bericht.get("zuordnungen_windows", {}).values():
        fehler += [f"Zuordnung nennt {x}" for x in liste if "iconv" in x]
    return fehler


def pruefen(aus: Path, arbeit: Path | None, variante: str | None) -> int:
    import lxml
    from lxml import etree

    ordner = Path(lxml.__file__).parent
    dateien = sorted(p for p in ordner.rglob("*") if p.suffix in (".so", ".pyd", ".dylib", ".dll"))
    dateien += sorted(p for nachbar in ("lxml.libs",) for p in (ordner.parent / nachbar).glob("*"))
    bericht = {"plattform": sys.platform, "variante": variante or "amtliches Rad", "lxml": list(etree.LXML_VERSION), "libxml2": list(etree.LIBXML_VERSION), "libxslt": list(etree.LIBXSLT_VERSION),
               "merkmale": sorted(etree.LIBXML_FEATURES), "iconv_beim_bau": list(getattr(etree, "ICONV_COMPILED_VERSION", None) or []), "kodierungen": kodierungen(etree), "binaerdateien": {p.name: binaer(p) for p in dateien}}
    if WINDOWS and arbeit:
        bericht["zuordnungen_windows"] = zuordnungen(arbeit)
        if not bericht["zuordnungen_windows"]:
            raise SystemExit("keine Zuordnungsdatei des Binders gefunden: kein Nachweis, was in den .pyd steckt")
    bericht["befunde"] = befunde(variante, bericht) if variante else []
    aus.parent.mkdir(parents=True, exist_ok=True)
    aus.write_text(json.dumps(bericht, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    zusammen = {k: sorted({x for b in bericht["binaerdateien"].values() for x in b[k]}) for k in ("abhaengigkeiten", "symbole_iconv", "gnu_libiconv_symbole")}
    print(json.dumps({**{k: bericht[k] for k in ("variante", "libxml2", "libxslt", "merkmale", "befunde")}, **zusammen,
                      "libxml2_fest_in": sorted(n for n, b in bericht["binaerdateien"].items() if b["libxml2_fest_eingebaut"]),
                      "zuordnungen": bericht.get("zuordnungen_windows"),
                      "nicht_lesbar": [k for k, v in bericht["kodierungen"]["lesen"].items() if v != "ok"],
                      "nicht_schreibbar": [k for k, v in bericht["kodierungen"]["schreiben"].items() if v != "ok"]}, ensure_ascii=True, indent=1))
    return 1 if bericht["befunde"] else 0


# ---------- Testvergleich ----------

def ergebnisse(xml: Path) -> dict[str, str]:
    r = {}
    for t in ET.parse(xml).getroot().iter("testcase"):
        art = next((k.tag for k in t if k.tag in ("failure", "error", "skipped")), "passed")
        kennung = f"{t.get('classname')}::{t.get('name')}"
        if len(kennung) > 200:  # parametrisierte Tests mit langen Texten im Namen
            kennung = kennung[:180] + "…" + hashlib.sha256(kennung.encode()).hexdigest()[:12]
        r[kennung] = art
    return r


def vergleich(amtlich: Path, eigen: Path, aus: Path) -> int:
    a, e = ergebnisse(amtlich), ergebnisse(eigen)
    rot = ("failure", "error")
    bericht = {"amtlich": {k: list(a.values()).count(k) for k in ("passed", "failure", "error", "skipped")},
               "eigenbau": {k: list(e.values()).count(k) for k in ("passed", "failure", "error", "skipped")},
               "neu_rot": sorted(t for t, v in e.items() if v in rot and a.get(t) not in rot),
               "nur_amtlich_gelaufen": sorted(t for t in a if t not in e), "rot_mit_beiden": sorted(t for t, v in e.items() if v in rot and a.get(t) in rot)}
    aus.write_text(json.dumps(bericht, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(bericht, ensure_ascii=True, indent=1))
    return 1 if bericht["neu_rot"] or bericht["nur_amtlich_gelaufen"] or not bericht["eigenbau"]["passed"] else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    u = p.add_subparsers(dest="was", required=True)
    b = u.add_parser("bauen")
    b.add_argument("--variante", choices=VARIANTEN, required=True)
    b.add_argument("--arbeit", type=Path, required=True)
    b.add_argument("--aus", type=Path, required=True)
    q = u.add_parser("pruefen")
    q.add_argument("--aus", type=Path, required=True)
    q.add_argument("--arbeit", type=Path)
    q.add_argument("--variante", choices=VARIANTEN)
    v = u.add_parser("vergleich")
    v.add_argument("amtlich", type=Path)
    v.add_argument("eigen", type=Path)
    v.add_argument("--aus", type=Path, required=True)
    a = p.parse_args(argv)
    if a.was == "bauen":
        bauen(a.variante, a.arbeit, a.aus)
        return 0
    if a.was == "pruefen":
        return pruefen(a.aus, a.arbeit, a.variante)
    return vergleich(a.amtlich, a.eigen, a.aus)


if __name__ == "__main__":
    raise SystemExit(main())
