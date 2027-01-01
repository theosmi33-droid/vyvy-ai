"""Das Startprogramm des Windows-Pakets und die neuen Schritte des Paketbaus, ohne Netz und ohne Modell."""
import hashlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pytest

from vyvy_core import paketstart as PS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import lizenztexte as LT  # noqa: E402
import paket_windows as PW  # noqa: E402

INHALT = b"GGUF" + bytes(range(256)) * 40


def angaben(inhalt: bytes = INHALT) -> dict:
    return {"name": "Modell", "repo": "o/r", "revision": "abc", "datei": "m.gguf", "bytes": len(inhalt), "sha256": hashlib.sha256(inhalt).hexdigest(), "lizenz": "Apache-2.0", "herkunft": "Test"}


class Antwort(io.BytesIO):
    def __init__(self, daten: bytes, status: int):
        super().__init__(daten)
        self.status = status


def gegenstelle(inhalt: bytes, setzt_fort: bool = True):
    anfragen = []

    def oeffne(anfrage, timeout):
        ab = int((anfrage.get_header("Range") or "bytes=0-")[6:-1])
        anfragen.append(ab)
        return Antwort(inhalt[ab:], 206) if ab and setzt_fort else Antwort(inhalt, 200)

    return oeffne, anfragen


@pytest.mark.parametrize("setzt_fort", [True, False])
def test_ein_angefangener_abruf_wird_fortgesetzt_oder_neu_begonnen(tmp_path, setzt_fort):
    teil = tmp_path / "m.teil"
    teil.write_bytes(INHALT[:100])
    oeffne, anfragen = gegenstelle(INHALT, setzt_fort)
    PS.laden("https://beispiel.invalid/m", teil, len(INHALT), sage=lambda s: None, oeffne=oeffne)
    assert teil.read_bytes() == INHALT and anfragen == [100]


def test_mehr_als_festgelegt_wird_abgebrochen(tmp_path):
    oeffne, _ = gegenstelle(INHALT + b"x")
    with pytest.raises(PS.Abbruch, match="mehr"):
        PS.laden("https://beispiel.invalid/m", tmp_path / "m", len(INHALT), sage=lambda s: None, oeffne=oeffne)


def test_modell_wird_nur_nach_zustimmung_und_mit_passender_pruefsumme_uebernommen(tmp_path):
    geholt = []

    def hole(inhalt):
        def lade(url, ziel, groesse, sage):
            geholt.append(url)
            ziel.write_bytes(inhalt)

        return lade

    with pytest.raises(PS.Abbruch, match="Ohne Sprachmodell"):
        PS.modell_bereitstellen(tmp_path, angaben(), lies=lambda f: "", sage=lambda s: None, hole=hole(INHALT))
    assert not geholt
    with pytest.raises(PS.Abbruch, match="Prüfsumme"):
        PS.modell_bereitstellen(tmp_path, angaben(), ja=True, sage=lambda s: None, hole=hole(bytes(len(INHALT))))
    assert not list(tmp_path.glob("m.gguf*"))
    ziel = PS.modell_bereitstellen(tmp_path, angaben(), lies=lambda f: "j", sage=lambda s: None, hole=hole(INHALT))
    assert ziel.read_bytes() == INHALT and geholt[-1] == "https://huggingface.co/o/r/resolve/abc/m.gguf"
    assert PS.modell_bereitstellen(tmp_path, angaben(), sage=lambda s: None, hole=None) == ziel  # beim zweiten Start ohne Abruf


def test_eine_veraenderte_datei_startet_nicht(tmp_path):
    ziel = tmp_path / "m.gguf"
    ziel.write_bytes(INHALT)
    assert PS.stimmt(ziel, angaben())
    davor = ziel.stat().st_mtime_ns
    ziel.write_bytes(bytes(len(INHALT)))  # gleiche Größe, anderer Inhalt: der Vermerk gilt nicht mehr
    os.utime(ziel, ns=(davor + 10**9, davor + 10**9))  # unter Windows bekommen zwei Schreibvorgänge kurz nacheinander sonst denselben Zeitstempel
    with pytest.raises(PS.Abbruch, match="löschen"):
        PS.modell_bereitstellen(tmp_path, angaben(), sage=lambda s: None, hole=None)


def test_das_startprogramm_nimmt_das_festgelegte_modell_und_die_gemessenen_einstellungen():
    assert PS.modellangaben()["sha256"] == json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))["modell"]["sha256"]
    server = PS.server_befehl(Path("llama-server"), Path("m.gguf"), 8080, Path("slots"), 4)
    gemessen = (ROOT / "tools" / "live" / "mikro_fundstelle.py").read_text(encoding="utf-8")
    for teil in ('"-np", "1"', '"-b", "128", "-ub", "128", "--jinja"', '"--cache-ram", "0", "--no-repack"'):
        assert teil in gemessen
        assert " ".join(json.loads(f"[{teil}]")) in " ".join(server)
    assert "--host 127.0.0.1" in " ".join(server)
    dienst = PS.dienst_befehl(8000, Path("d"), Path("s"))
    assert dienst[1:3] == ["-m", "vyvy_core.dienst"] and "127.0.0.1" in dienst and "--ordner" not in dienst
    assert "--ordner-server" in PS.dienst_befehl(8000, Path("d"), Path("s"), Path("o"), Path("e.gguf"), Path("llama-server"))


def test_der_selbsttest_verlangt_beide_antworten(monkeypatch):
    def rufe(antworten):
        def f(url, pfad, doc, kopf=None, sekunden=0):
            return {"sitzung": "s"} if pfad == "/v1/sitzung" else {"status": "ok", "text": antworten.pop(0)}

        return f

    monkeypatch.setattr(PS, "rufe", rufe(["Karfreitag: 26.03.2027", "Die Hauptstadt ist Paris."]))
    PS.selbsttest("http://127.0.0.1:1", sage=lambda s: None)
    monkeypatch.setattr(PS, "rufe", rufe(["Karfreitag: 26.03.2027", ""]))
    with pytest.raises(PS.Abbruch, match="Paris"):
        PS.selbsttest("http://127.0.0.1:1", sage=lambda s: None)


def test_ohne_paket_sagt_es_was_fehlt(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(PS, "PAKET", tmp_path)
    assert PS.main(["--daten", str(tmp_path / "d")]) == 1
    assert "Modellserver fehlt" in capsys.readouterr().err


def test_python_kommt_nur_mit_passender_pruefsumme_und_sucht_nur_im_paket(tmp_path):
    archiv = io.BytesIO()
    with zipfile.ZipFile(archiv, "w") as z:
        z.writestr("python.exe", b"MZ")
        z.writestr("python314._pth", "python314.zip\n.\nimport site\n")
        z.writestr("LICENSE.txt", "PSF")
    daten = archiv.getvalue()
    a = {"version": "3.14.11", "url": "u", "sha256": hashlib.sha256(daten).hexdigest()}
    with pytest.raises(SystemExit, match="Prüfsumme"):
        PW.python_beilegen(tmp_path / "x", {**a, "sha256": "0" * 64}, holer=lambda u: daten)
    PW.python_beilegen(tmp_path / "python", a, holer=lambda u: daten)
    assert (tmp_path / "python" / "python314._pth").read_text().split() == ["python314.zip", ".", "..\\pakete", "..\\anwendung"]
    festgelegt = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))["python_windows"]
    assert festgelegt["version"] in festgelegt["url"] and len(festgelegt["sha256"]) == 64
    assert PW.PLATTFORM[PW.PLATTFORM.index("--python-version") + 1] == ".".join(festgelegt["version"].split(".")[:2])


def test_fehlende_microsoft_laufzeit_kommt_neben_das_startende_programm(tmp_path):
    redist, ziel, pakete = tmp_path / "redist", tmp_path / "python", tmp_path / "pakete" / "p"
    for o in (redist, ziel, pakete):
        o.mkdir(parents=True)
    for n in ("vcruntime140.dll", "msvcp140.dll"):
        (redist / n).write_bytes(n.encode())
    (ziel / "vcruntime140.dll").write_bytes(b"liegt schon bei")
    (pakete / "msvcp140-0123456789abcdef.dll").write_bytes(b"umbenannt, bringt das Paket mit")
    (pakete / "x.pyd").write_bytes(b"MZ")
    braucht = {"x.pyd": ["KERNEL32.dll", "VCRUNTIME140.dll", "MSVCP140.dll", "msvcp140-0123456789abcdef.dll"]}
    assert PW.laufzeit_ergaenzen([pakete / "x.pyd"], ziel, [redist], lambda d: braucht.get(d.name, [])) == ["msvcp140.dll"]
    assert (ziel / "vcruntime140.dll").read_bytes() == b"liegt schon bei"
    with pytest.raises(SystemExit, match="VC"):
        PW.laufzeit_ergaenzen([pakete / "x.pyd"], ziel, [redist], lambda d: ["vcomp140.dll"] if d.name == "x.pyd" else [])


def test_startdateien_fuer_windows(tmp_path):
    PW.startdateien(tmp_path)
    cmd = (tmp_path / "Vyvy starten.cmd").read_bytes()
    assert b"\r\n" in cmd and b'"%~dp0python\\python.exe" -X utf8 -m vyvy_core.paketstart %*' in cmd
    text = (tmp_path / "LIESMICH.txt").read_text(encoding="utf-8-sig")
    assert "Prüfsumme" in text and "keine Freigabe" in text and "%LOCALAPPDATA%\\Vyvy" in text


def test_die_hinweise_von_libxml2_und_libxslt_werden_gesammelt(tmp_path):
    quellen = {"libxml2": ("2.0",), "libxslt": ("1.0",)}
    for name, version in (("libxml2", "2.0"), ("libxslt", "1.0")):
        o = tmp_path / "q" / f"{name}-{version}"
        o.mkdir(parents=True)
        (o / "Copyright").write_text("MIT, (C) " + name)
    (tmp_path / "q" / "libxml2-2.0" / "dict.c").write_text("/*\n * Copyright (C) Daniel Veillard\n */\nint x;\n")
    s = LT.Sammlung(tmp_path / "ziel")
    assert LT.eigenbau(s, tmp_path / "q", quellen) == ["libxml2: kein Copyright-Hinweis in list.c gefunden"]
    assert [k["komponente"] for k in s.komponenten] == ["libxml2", "libxslt"]
    assert any("Daniel Veillard" in s.text(t) and "int x" not in s.text(t) for t in s.komponenten[0]["texte"])


# ---------------------------------------------------------------- Messung auf dem 8-GB-PC
def test_die_messung_stellt_vierzig_fragen_und_jede_erwartete_angabe_steht_in_den_unterlagen(tmp_path):
    from vyvy_core import mikro_fundstelle as MF
    from vyvy_core import mikro_lesen as ML
    from vyvy_core import paketmessung as PM

    faelle = PM.unterlagen(tmp_path)
    assert len(faelle) == 40 and {f["art"] for f in faelle} == {"docx", "pdf", "scan"} and any(f["soll"] is None for f in faelle)
    gelesen = {}
    for f in faelle:
        if f["art"] == "scan":
            continue
        u = gelesen.setdefault(f["datei"], ML.lies([f["datei"]], freigegeben=True))
        assert sum(len(m["content"]) for m in MF.nachrichten(u.zeilen, f["frage"], [], "2027-01-01")) <= MF.MAX_ZEICHEN, f["datei"].name  # sonst misst man nur die Absage „zu lang“
        assert f["soll"] is None or any(f["soll"] in z["text"] for z in u.zeilen), (f["datei"].name, f["frage"], f["soll"])


def test_die_messung_zaehlt_zeiten_treffer_und_abbrueche_und_schreibt_den_bericht(tmp_path):
    from vyvy_core import paketmessung as PM
    from vyvy_core.llm import Scripted

    def drei(ordner):
        PM._docx(ordner / "a.docx", ["Rechnung 7", "Gesamtbetrag 12,00 EUR"])
        return [{"datei": ordner / "a.docx", "art": "docx", "frage": f, "soll": s} for f, s in (("Betrag?", "12,00 EUR"), ("Skonto?", None), ("Abbruch?", None))]

    def modell(nachrichten, schema):
        frage = nachrichten[-1]["content"]
        if "Abbruch?" in frage:
            raise ConnectionError("Server weg")
        return '{"enthalten": true, "zeilen": [2]}' if "Betrag?" in frage else '{"enthalten": false, "zeilen": "keine"}'

    doc = PM.messe(Scripted(modell), tmp_path / "aus", os.getpid(), sage=lambda _: None, faelle_aus=drei)
    w = doc["werte"]
    assert (w["anfragen"], w["ohne_abbruch"], w["gezeigt"], w["enthalten"], w["nichts_gezeigt"], w["nicht_enthalten"]) == (3, 2, 1, 1, 1, 2), w
    assert w["kriterium_1_9"]["40 ohne Abbruch"] is False
    text = next((tmp_path / "aus").glob("messung_*.txt")).read_text(encoding="utf-8-sig")
    assert "Anfragen ohne Abbruch: 2 von 3" in text and "NICHT erfüllt" in text and str(tmp_path) not in text
    if sys.platform in ("linux", "win32"):
        assert w["arbeitssatz_mib"] > 0 and doc["rechner"]["speicher_mib"] > 0


def test_die_speicherabfrage_sieht_die_kinder():
    import subprocess

    from vyvy_core import paketmessung as PM

    if sys.platform not in ("linux", "win32"):
        pytest.skip("gemessen wird auf Windows; die Abfrage gibt es sonst nur unter Linux")
    kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert kind.pid in PM.baum(os.getpid()) and PM.speicher(kind.pid)[0] > 0
    finally:
        kind.kill()
        kind.wait()


def test_die_startdateien_bringen_die_messung_mit(tmp_path):
    PW.startdateien(tmp_path)
    cmd = (tmp_path / "Vyvy messen.cmd").read_bytes()
    assert b"-m vyvy_core.paketstart --messen" in cmd and cmd.count(b"\r\n") == cmd.count(b"\n")
