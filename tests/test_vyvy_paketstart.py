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


# ---------------------------------------------------------------- Ordnersuche im Paket
def _original(pfad: Path, gewichte: dict[str, tuple[str, bytes]]) -> None:
    kopf, daten = {}, b""
    for name, (art, roh) in gewichte.items():
        kopf[name] = {"dtype": art, "shape": [len(roh) // (2 if art == "BF16" else 4)], "data_offsets": [len(daten), len(daten) + len(roh)]}
        daten += roh
    k = json.dumps(kopf).encode()
    pfad.write_bytes(len(k).to_bytes(8, "little") + k + daten)


def _rezept(tmp_path: Path) -> tuple[Path, Path, bytes]:
    """Ein kleines Original, das erwartete Ergebnis und das Rezept dazu: ein Gewicht quantisiert, eines von BF16 nach F32."""
    import array
    import struct

    from vyvy_core import einbetter_bau as EB

    gross = array.array("f", [(-1) ** k * k / 64 for k in range(64)])
    halb = b"".join(struct.pack("<f", w)[2:] for w in (1.0, -2.5, 0.15625, 0.0))  # BF16: die oberen zwei Bytes
    _original(tmp_path / "model.safetensors", {"a.weight": ("F32", gross.tobytes()), "b.weight": ("BF16", halb)})
    q, f = EB.q8_0(gross), array.array("f", [1.0, -2.5, 0.15625, 0.0]).tobytes()
    kopf = b"KOPF" * 8
    stelle_q, stelle_f = len(kopf), 128
    ziel = kopf + q + bytes(stelle_f - stelle_q - len(q)) + f + bytes(16)
    plan = {"datei": "m.gguf", "bytes": len(ziel), "sha256": hashlib.sha256(ziel).hexdigest(),
            "gewichte": [{"name": "a.weight", "rechnung": "q8_0", "stelle": stelle_q, "bytes": len(q)}, {"name": "b.weight", "rechnung": "f32", "stelle": stelle_f, "bytes": len(f)}]}
    (tmp_path / "r.rezept").write_bytes(EB.packe_rezept(plan, kopf))
    return tmp_path / "r.rezept", tmp_path / "model.safetensors", ziel


def test_die_rechnung_q8_0_rundet_wie_llama_cpp_von_null_weg():
    import array
    import struct

    from vyvy_core import einbetter_bau as EB

    werte = array.array("f", [127.0, 0.5, -0.5, 2.5, -2.5, 1.4999, -1.4999] + [0.0] * 25)  # Maßstab 1: die Werte selbst werden gerundet
    aus = EB.q8_0(werte)
    assert aus[:2] == struct.pack("<e", 1.0) and list(struct.unpack("<32b", aus[2:]))[:7] == [127, 1, -1, 3, -3, 1, -1]
    assert EB.q8_0(array.array("f", [0.0] * 32)) == bytes(34)
    with pytest.raises(EB.BauFehler):
        EB.q8_0(array.array("f", [1.0] * 31))


def test_aus_original_und_rezept_entsteht_nur_die_gepruefte_datei(tmp_path):
    from vyvy_core import einbetter_bau as EB

    rezept, original, ziel = _rezept(tmp_path)
    EB.baue(rezept, original, tmp_path / "m.gguf", hashlib.sha256(ziel).hexdigest(), sage=lambda s: None)
    assert (tmp_path / "m.gguf").read_bytes() == ziel
    (tmp_path / "m.gguf").unlink()
    daten = bytearray(original.read_bytes())
    daten[-1] ^= 1  # ein einziges Bit im Original
    original.write_bytes(bytes(daten))
    with pytest.raises(EB.BauFehler, match="Prüfsumme"):
        EB.baue(rezept, original, tmp_path / "m.gguf", hashlib.sha256(ziel).hexdigest(), sage=lambda s: None)
    assert not list(tmp_path.glob("m.gguf*"))
    with pytest.raises(EB.BauFehler, match="passen nicht zusammen"):
        EB.baue(rezept, original, tmp_path / "m.gguf", "0" * 64, sage=lambda s: None)


def test_die_ordnersuche_wird_nur_mit_zustimmung_eingerichtet(tmp_path, monkeypatch):
    rezept, original, ziel = _rezept(tmp_path)
    quelle = original.read_bytes()
    k = {"datei": "m.gguf", "bytes": len(ziel), "sha256": hashlib.sha256(ziel).hexdigest(), "repo": "o/r", "revision": "abc", "lizenz": "Apache-2.0",
         "original": {"datei": "model.safetensors", "bytes": len(quelle), "sha256": hashlib.sha256(quelle).hexdigest()}}
    monkeypatch.setattr(PS, "einbetter_angaben", lambda: k)
    monkeypatch.setattr(PS, "rezeptdatei", lambda: rezept)
    geholt = []

    def hole(url, teil, groesse, sage):
        geholt.append(url)
        teil.write_bytes(quelle)

    ablage = tmp_path / "modell"
    assert PS.einbetter_bereitstellen(ablage, lies=lambda f: "n", sage=lambda s: None, hole=hole) is None and not geholt
    assert PS.einbetter_bereitstellen(ablage, ja=True, sage=lambda s: None, hole=hole) == ablage / "m.gguf"
    assert (ablage / "m.gguf").read_bytes() == ziel and not (ablage / "original").exists()
    assert geholt == ["https://huggingface.co/o/r/resolve/abc/model.safetensors"]
    assert PS.einbetter_bereitstellen(ablage, sage=lambda s: None, hole=None) == ablage / "m.gguf"  # beim nächsten Start ohne Abruf


def test_der_suchordner_wird_einmal_erfragt_und_nie_ueber_den_eigenen_daten_gewaehlt(tmp_path):
    basis, ordner = tmp_path / "vyvy", tmp_path / "unterlagen"
    ordner.mkdir()
    fragen = []

    def lies(frage):
        fragen.append(frage)
        return f'"{ordner}"'

    assert PS.suchordner(basis, None, False, lies=lies, sage=lambda s: None) == ordner.resolve()
    assert PS.suchordner(basis, None, False, lies=None, sage=lambda s: None) == ordner.resolve() and len(fragen) == 1
    assert PS.suchordner(basis, tmp_path, False, sage=lambda s: None) is None  # enthält die Daten von Vyvy
    assert PS.suchordner(tmp_path / "neu", None, True, sage=lambda s: None) is None and not (tmp_path / "neu").exists()  # --ja fragt nicht und merkt nichts
    assert PS.suchordner(tmp_path / "ohne", None, False, lies=lambda f: "", sage=lambda s: None) is None and (tmp_path / "ohne" / "ordner.txt").read_text(encoding="utf-8") == ""


def test_das_original_der_ordnersuche_ist_festgelegt():
    k = PS.einbetter_angaben()
    assert k["original"]["datei"] == "model.safetensors" and len(k["original"]["sha256"]) == 64 and k["original"]["bytes"] > k["bytes"]
    assert "rezept" not in (ROOT / "core" / "ordner_einbetter.json").read_text(encoding="utf-8") and not PS.rezeptdatei().exists()  # es entsteht beim Paketbau


# ---------------------------------------------------------------- Messung mit Ordnersuche
def test_im_ordner_ist_jede_frage_nur_auf_eine_unterlage_gemeint(tmp_path):
    from vyvy_core import mikro_lesen as ML
    from vyvy_core import paketmessung as PM

    faelle = PM.unterlagen(tmp_path, eindeutig=True)
    assert len({f["frage"] for f in faelle}) == 40 == len(faelle) and all(f["frage"].endswith("?") for f in faelle)
    assert [f["soll"] for f in faelle] == [f["soll"] for f in PM.unterlagen(tmp_path, eindeutig=False)]
    assert len({f["frage"] for f in PM.unterlagen(tmp_path)}) < 40  # einzeln je Datei braucht es den Bezug nicht
    for f in PM.unterlagen(tmp_path, eindeutig=True):
        if f["art"] == "docx" and f["soll"]:
            text = "\n".join(z["text"] for z in ML.lies([f["datei"]], freigegeben=True).zeilen)
            assert f["soll"] in text and ("Standort" in f["frage"]) == ("Standort " in text)


def test_die_ordnerphase_wartet_auf_das_einlesen_zaehlt_die_grenze_nicht_mit_und_steht_im_bericht(tmp_path, monkeypatch):
    import io
    import urllib.error

    from vyvy_core import paketmessung as PM

    staende = [{"liest_ein": False, "fehler": "", "stand": "Nicht durchsucht: 1 von 1 Dateien. Davon wird noch eingelesen: 1."},
               {"liest_ein": False, "fehler": "", "stand": "Die eine Datei der freigegebenen Ordner wurde durchsucht."}]
    wege, grenze = [], [True]

    def rufe(url, pfad, doc, kopf=None, sekunden=0):
        wege.append((pfad, doc))
        if pfad == "/v1/sitzung":
            return {"sitzung": "s"}
        if doc is None:
            return staende.pop(0)
        if pfad == "/v1/ordner/freigabe":
            return {}
        if grenze:
            grenze.pop()
            raise urllib.error.HTTPError(url, 429, "zu viele", None, io.BytesIO(b'{"wiederholen_in_s": 0}'))
        if doc["frage"] == "Abbruch?":
            raise ConnectionError("weg")
        return {"status": "ok", "text": "Gefundene Textstellen\n  Gesamtbetrag 12,00 EUR"} if doc["frage"] == "Betrag?" else {"status": "keine", "text": "nichts"}

    def drei(ordner, eindeutig):
        assert eindeutig
        return [{"datei": ordner / "a.docx", "art": "docx", "frage": f, "soll": s} for f, s in (("Betrag?", "12,00 EUR"), ("Skonto?", None), ("Abbruch?", None))]

    monkeypatch.setattr(PS, "rufe", rufe)
    monkeypatch.setattr(PS.time, "sleep", lambda s: None)
    anfrage = {"nr": 1, "art": "docx", "status": "ok", "sekunden": 1.0, "abbruch": False, "enthalten": True, "treffer": True}
    doc = {"datum": "d", "paket": "p", "rechner": {"prozessor": "x", "kerne": 1, "speicher_mib": 1, "windows": "w"}, "anfragen": [anfrage], "werte": PM.werte([anfrage], 1, 0, 0, 0)}
    assert "Stufe 2" in PM.bericht(doc) and "nicht gemessen" in PM.bericht(doc)
    PM.messe_ordner(doc, "u", tmp_path, tmp_path, os.getpid(), sage=lambda _: None, faelle_aus=drei)
    w = doc["ordner"]["werte"]
    assert (w["anfragen"], w["ohne_abbruch"], w["gezeigt"], w["nichts_gezeigt"]) == (3, 2, 1, 1) and "kriterium_1_9" not in w and not staende
    assert [d["frage"] for p, d in wege if p == "/v1/ordner" and d] == ["Betrag?", "Betrag?", "Skonto?", "Abbruch?"]
    text = (tmp_path / "messung_d.txt").read_text(encoding="utf-8-sig")
    assert "Anfragen ohne Abbruch: 2 von 3" in text and "ConnectionError" in text and str(tmp_path) not in text
