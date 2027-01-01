"""Die Ordnersuche hinter vyvy_core/rag.py mit echtem Arbeitsprozess und echten Kindprozessen; an der Stelle von llama-server steht ein kleines Skript."""

import contextlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]

import mikro_stress_belege as G  # noqa: E402

from vyvy_core import ordner_index as I  # noqa: E402
from vyvy_core import ordner_rag as R  # noqa: E402
from vyvy_core.auth import Identity  # noqa: E402
from tests.ersatzprogramm import nur_eigene_person  # noqa: E402
from vyvy_core.betriebssystem import lebt  # noqa: E402
from vyvy_core.llm import Scripted  # noqa: E402
from vyvy_core.rag import InMemoryRag, secure_search  # noqa: E402

WER = Identity("u1", "m1", frozenset({"buero"}))
HEUTE = "2026-12-28"
ERSATZ = '''
import hashlib, json, os, re, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
MERKER, DAUER = sys.argv[1], sys.argv[2]
a = sys.argv[3:]
open(os.path.join(MERKER, str(os.getpid())), "w").close()
class H(BaseHTTPRequestHandler):
    def log_message(self, *x): pass
    def _sende(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self._sende({"status": "ok"})
    def do_POST(self):
        text = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
        time.sleep(float(open(DAUER).read()) if os.path.exists(DAUER) else 0)
        v = [0.01] * 64
        for w in re.findall(r"\\w{4,}", text.lower()):
            v[int(hashlib.sha256(w[:6].encode()).hexdigest(), 16) % 64] += 1.0
        self._sende({"data": [{"embedding": v}]})
ThreadingHTTPServer(("127.0.0.1", int(a[a.index("--port") + 1])), H).serve_forever()
'''


@pytest.fixture
def umgebung(tmp_path):
    skript = tmp_path / "ersatz.py"
    skript.write_text(ERSATZ, encoding="utf-8")
    modell = tmp_path / "modell.gguf"
    modell.write_bytes(b"ersatz")
    merker = tmp_path / "pids"
    merker.mkdir()
    dauer = tmp_path / "dauer"
    ordner = tmp_path / "unterlagen"
    ordner.mkdir()
    import hashlib

    einbetter = I.Einbetter(befehl=(sys.executable, str(skript), str(merker), str(dauer)), modell=str(modell), sha256=hashlib.sha256(b"ersatz").hexdigest())
    rag = R.OrdnerRag(tmp_path / "ablage", einbetter, mandant="m1", rollen=frozenset({"buero"}), halt_frist_s=30)
    yield rag, ordner, merker, dauer
    rag.trenne()


def word(pfad: Path, *zeilen: str) -> None:
    import docx

    d = docx.Document()
    for z in zeilen:
        d.add_paragraph(z)
    pfad.parent.mkdir(exist_ok=True)
    d.save(pfad)


def gib(rag, ordner) -> None:
    """Verknüpfen und den ganzen Ordner freigeben: Ohne Freigabe wird nichts gelesen (tests/test_freigabe.py)."""
    rag.verknuepfe(ordner)
    rag.gib_frei(".")


def lies_ein(rag, ordner) -> None:
    gib(rag, ordner)
    rag.indexiere_start()
    assert rag.warte(120), rag.fehler


def pids(merker: Path) -> list[int]:
    return [int(p.name) for p in merker.iterdir()]


def test_ein_treffer_nennt_datei_und_zeile_und_kein_embedder_bleibt_stehen(umgebung):
    rag, ordner, merker, _ = umgebung
    word(ordner / "mietvertrag.docx", "Mietvertrag Gewerberaum", "Die Kündigungsfrist beträgt sechs Monate zum Quartalsende.")
    word(ordner / "archiv" / "heizung.docx", "Wartung Heizung", "Die Heizungsanlage wird jährlich im Herbst geprüft.")
    lies_ein(rag, ordner)
    r = secure_search(rag, WER, "Welche Kündigungsfrist gilt im Mietvertrag?", k=2)
    p = r.passages[0]
    assert p.doc_id == "mietvertrag.docx" and p.source_ref.startswith("mietvertrag.docx, ") and "sechs Monate" in p.text
    assert p.meta["zeilen"][0]["datei"] == "mietvertrag.docx" and p.meta["zeilen"][0]["ort"] == {"absatz": 1}
    assert any(x.doc_id == "archiv/heizung.docx" for x in r.passages)
    assert pids(merker) and not any(lebt(p) for p in pids(merker))
    assert rag.stand(WER).satz() == "Alle 2 Dateien der freigegebenen Ordner wurden durchsucht."


def test_im_freigegebenen_ordner_wird_alles_gelesen_auch_tabellen_und_angaben_zu_personen(umgebung):
    rag, ordner, _, _ = umgebung
    (ordner / "rechnung_7.xlsx").write_bytes(G.tabellenfall("excel", 7, True)["inhalt"])
    word(ordner / "angebot.docx", "Angebot Nr. 14", "Sehr geehrter Herr Wimmer,", "Die Arbeitszeit für die Montage beträgt 6 Stunden zu 72,00 EUR.", "Der Pauschalpreis beträgt 900,00 EUR zzgl. 20 % MwSt.")
    word(ordner / "abrechnung.docx", "Lohnabrechnung Oktober", "Anna Weber", "Auszahlungsbetrag Kennzahl Quarzfink001Zobel")
    lies_ein(rag, ordner)
    roh = rag.db.read_bytes()
    assert b"Quarzfink001Zobel" in roh and "6 Stunden zu 72,00 EUR".encode() in roh
    s = rag.stand(WER)
    assert s.dateien == 3 and s.nicht == [], (s.nicht, s.teilweise)


def test_ein_strengerer_leser_verwirft_den_alten_index(umgebung, monkeypatch):
    rag, ordner, _, _ = umgebung
    word(ordner / "a.docx", "Ablage", "Das Kennwort dieser Ablage lautet Quarzfink001Zobel.")
    lies_ein(rag, ordner)
    assert rag.search(WER, "Kennwort der Ablage", k=5)
    alt = I.marke(rag.einbetter)
    monkeypatch.setattr(I, "_leser", lambda: "anderer-stand")
    assert I.marke(rag.einbetter) != alt and rag.search(WER, "Kennwort der Ablage", k=5) == []


def test_ein_verraeterischer_dateiname_geht_nicht_an_das_modell(umgebung):
    rag, ordner, _, _ = umgebung
    word(ordner / "Kuendigung_Anna_Weber.docx", "Ablage", "Die Übergabe der Schlüssel ist am Montag.")
    word(ordner / "plan.docx", "Ablage", "Der Ansprechcode lautet Bernsteinluchs002Falter.")
    lies_ein(rag, ordner)
    treffer = rag.search(WER, "Übergabe Schlüssel Ansprechcode", k=5)
    assert any("Montag" in p.text for p in treffer)  # der Inhalt wird gelesen, nur der Name geht nicht an das Modell
    for p in treffer:
        assert "Weber" not in p.doc_id + p.source_ref + " ".join(z["datei"] for z in p.meta["zeilen"])


def test_geloeschtes_und_geaendertes_wird_nie_gezeigt_und_verschwindet_aus_dem_index(umgebung):
    rag, ordner, _, _ = umgebung
    word(ordner / "a.docx", "Ablage", "Das Kennwort dieser Ablage lautet Quarzfink001Zobel.")
    word(ordner / "b.docx", "Ablage", "Der Ansprechcode lautet Bernsteinluchs002Falter.")
    lies_ein(rag, ordner)
    (ordner / "a.docx").unlink()
    word(ordner / "b.docx", "Ablage", "Der Ansprechcode wurde ersetzt und ist nicht mehr gültig.")
    texte = " ".join(p.text for p in rag.search(WER, "Kennwort und Ansprechcode der Ablage", k=10))
    assert "Quarzfink" not in texte and "Bernsteinluchs" not in texte  # noch vor dem Nachlesen
    assert ("b.docx", "noch nicht eingelesen") in rag.stand(WER).nicht
    lies_ein(rag, ordner)
    roh = rag.db.read_bytes()
    assert b"Quarzfink001Zobel" not in roh and b"Bernsteinluchs002Falter" not in roh


def test_der_abgleich_liest_nur_bei_aenderungen_und_raeumt_geloeschtes_weg(umgebung):
    rag, ordner, merker, _ = umgebung
    word(ordner / "eins.docx", "Mietvertrag", "Die Kündigungsfrist beträgt sechs Monate.")
    gib(rag, ordner)
    rag.indexiere_start()
    assert rag.warte(120), rag.fehler
    assert not rag.abgleich() and not rag.liest_ein()

    def nachgefuehrt() -> set[str]:
        assert rag.abgleich() and rag.warte(120), rag.fehler
        c = sqlite3.connect(rag.db)
        try:
            return {n for n, in c.execute("SELECT name FROM datei")}
        finally:
            c.close()

    word(ordner / "zwei.docx", "Angebot", "Der Pauschalpreis beträgt 900 Euro.")
    assert nachgefuehrt() == {"eins.docx", "zwei.docx"}
    word(ordner / "zwei.docx", "Angebot", "Der Pauschalpreis beträgt 950 Euro, gültig vier Wochen.")
    nachgefuehrt()
    assert b"900 Euro" not in rag.db.read_bytes()
    (ordner / "eins.docx").unlink()
    assert nachgefuehrt() == {"zwei.docx"}
    assert "sechs Monate".encode() not in rag.db.read_bytes() and not rag.abgleich()


def test_der_abgleich_wartet_auf_das_ende_der_antwort_und_ruht_nach_dem_halt(umgebung):
    rag, ordner, _, _ = umgebung
    gib(rag, ordner)
    with rag.antwortet():
        word(ordner / "eins.docx", "Mietvertrag", "Die Kündigungsfrist beträgt sechs Monate.")
        assert rag.abgleich() and not rag.liest_ein()
    assert rag.warte(120), rag.fehler
    assert not rag.abgleich()
    rag.halte()
    word(ordner / "zwei.docx", "Angebot", "Der Pauschalpreis beträgt 900 Euro.")
    assert not rag.abgleich() and not rag.liest_ein()


def test_neues_wird_auch_waehrend_eines_langen_laufs_zuerst_gelesen(umgebung, monkeypatch):
    rag, ordner, _, _ = umgebung
    monkeypatch.setattr(I, "NACHSEHEN_S", 0.2)
    for n in range(6):
        word(ordner / f"akte_{n}.docx", f"Akte {n}", "Der Vorgang ist abgeschlossen.")
    gib(rag, ordner)
    gelesen: list[str] = []
    echt = I._setze

    def merke(c, name, *a):
        gelesen.append(name)
        echt(c, name, *a)
        if len(gelesen) == 1:
            word(ordner / "zz_neu.docx", "Angebot", "Der Pauschalpreis beträgt 900 Euro.")
            (ordner / "akte_5.docx").unlink()
            time.sleep(0.3)

    monkeypatch.setattr(I, "_setze", merke)
    assert I.aktualisiere(ordner, rag.db, rag.einbetter, frei=(".",))
    assert gelesen == ["akte_0.docx", "zz_neu.docx", "akte_1.docx", "akte_2.docx", "akte_3.docx", "akte_4.docx"]
    assert b"akte_5" not in rag.db.read_bytes()


def test_eine_frage_beendet_das_einlesen_samt_modell_und_danach_geht_es_weiter(umgebung):
    rag, ordner, merker, dauer = umgebung
    for n in range(12):
        word(ordner / f"akte_{n:02d}.docx", f"Akte {n}", "Der Vorgang ist abgeschlossen und abgelegt.")
    dauer.write_text("0.4")
    gib(rag, ordner)
    rag.indexiere_start()
    ende = time.time() + 60
    while time.time() < ende and len(rag._hinweise()) < 2:
        time.sleep(0.05)
    arbeiter = rag._arbeiter.pid
    with rag.antwortet():
        assert not rag.liest_ein() and not lebt(arbeiter)
        assert pids(merker) and not any(lebt(p) for p in pids(merker))
        bisher = len(rag._hinweise())
        assert 2 <= bisher < 12
        with rag.antwortet():  # verschachtelt: `search` innerhalb einer Antwort
            rag.search(WER, "Vorgang", k=2)
        assert not rag.liest_ein() and len(rag._hinweise()) == bisher
    assert rag.liest_ein()
    dauer.write_text("0")
    assert rag.warte(120), rag.fehler
    assert len(rag._hinweise()) == 12 and not any(lebt(p) for p in pids(merker))


def test_nach_ablauf_der_frist_wird_samt_modell_abgebrochen(umgebung):
    rag, ordner, merker, dauer = umgebung
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    dauer.write_text("600")
    rag.halt_frist_s = 0.5
    gib(rag, ordner)
    rag.indexiere_start()
    ende = time.time() + 60
    while time.time() < ende and not pids(merker):
        time.sleep(0.05)
    time.sleep(0.5)
    with rag.antwortet():
        time.sleep(0.2)
        assert not rag.liest_ein() and not any(lebt(p) for p in pids(merker))
        dauer.write_text("0")
    assert rag.warte(120), rag.fehler
    assert len(rag._hinweise()) == 1


def test_antwort_nennt_nicht_durchsuchte_dateien_und_sagt_ohne_treffer_ab(umgebung):
    rag, ordner, _, _ = umgebung
    word(ordner / "vertrag.docx", "Vertrag", "Die Kündigungsfrist beträgt drei Monate.")
    (ordner / "foto.jpg").write_bytes(b"\xff\xd8\xff")
    lies_ein(rag, ordner)
    ja = R.antworte(rag, Scripted(lambda n, s: json.dumps({"enthalten": True, "zeilen": [2]})), WER, "Wie lange ist die Kündigungsfrist?", HEUTE)
    assert ja.status == "ok" and "vertrag.docx" in ja.text and "drei Monate" in ja.text and "Nicht durchsucht: 1 von 2 Dateien" in ja.text
    nein = R.antworte(rag, Scripted(lambda n, s: json.dumps({"enthalten": False, "zeilen": "keine"})), WER, "Wer ist im Urlaub?", HEUTE)
    assert nein.status == "keine" and nein.text.startswith(R.KEIN_TREFFER) and "Nicht durchsucht: 1 von 2 Dateien" in nein.text


def test_es_passt_nur_in_das_modellfenster_was_hineinpasst(umgebung):
    rag, ordner, _, _ = umgebung
    for n in range(30):
        word(ordner / f"v{n:02d}.docx", f"Vertrag {n}", *[f"Die Kündigungsfrist in Abschnitt {i} beträgt drei Monate zum Ende eines Kalenderjahres." for i in range(6)])
    lies_ein(rag, ordner)
    u = R.unterlagen(rag.search(WER, "Kündigungsfrist", k=R.STELLEN), "Kündigungsfrist", [], HEUTE)
    assert u.zeilen and sum(len(m["content"]) for m in R.MF.nachrichten(u.zeilen, "Kündigungsfrist", [], HEUTE)) <= R.MF.MAX_ZEICHEN


def test_das_fenster_richtet_sich_nach_dem_tempo_des_rechners(umgebung, monkeypatch):
    assert R.fenster(6000, 6000, 40.0, "ok") == R.FENSTER_MAX  # schnell genug: das volle Fenster
    assert R.fenster(6000, 6000, 100.0, "keine") == 4800  # langsam: nur so viel, wie in die Zielzeit passt
    assert R.fenster(6000, 6000, 120.0, "zeit") == R.FENSTER_MIN and R.fenster(4800, 100, 0.0, "modellfehler") == 4800
    rag, ordner, _, _ = umgebung
    for n in range(30):
        word(ordner / f"v{n:02d}.docx", f"Vertrag {n}", *[f"Die Kündigungsfrist in Abschnitt {i} beträgt drei Monate zum Ende eines Kalenderjahres." for i in range(6)])
    lies_ein(rag, ordner)
    gesehen = []
    modell = Scripted(lambda n, s: json.dumps({"enthalten": True, "zeilen": [2]}))
    echt = R.MF.antworte
    monkeypatch.setattr(R.MF, "antworte", lambda m, u, *a, **k: (gesehen.append(sum(len(x["content"]) for x in R.MF.nachrichten(u.zeilen, "Kündigungsfrist", [], HEUTE))), echt(m, u, *a, **k))[1])
    rag.fenster = R.FENSTER_MIN
    R.antworte(rag, modell, WER, "Kündigungsfrist", HEUTE)
    assert gesehen[-1] <= R.FENSTER_MIN and rag.fenster == R.FENSTER_MAX  # der Ersatz antwortet sofort


def test_fremder_mandant_und_fehlende_rolle_bekommen_nichts(umgebung):
    rag, ordner, _, _ = umgebung
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    lies_ein(rag, ordner)
    for wer in (Identity("u2", "m2", frozenset({"buero"})), Identity("u3", "m1", frozenset({"gast"}))):
        assert rag.search(wer, "Vorgang") == [] and rag.stand(wer).dateien == 0
        assert R.antworte(rag, Scripted(lambda n, s: ""), wer, "Vorgang?", HEUTE).text == R.NICHT_VERKNUEPFT


def test_mit_eigenem_index_der_anwendung_wird_nichts_angelegt_und_abwaehlen_loescht(umgebung):
    rag, ordner, _, _ = umgebung
    eigener = InMemoryRag()
    assert R.waehle_adapter(eigener, rag) is eigener and not rag.db.parent.exists()
    assert R.waehle_adapter(None, rag) is rag and not rag.db.parent.exists()
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    lies_ein(rag, ordner)
    assert rag.db.is_file() and nur_eigene_person(rag.db)
    neu = R.OrdnerRag(rag.db.parent, rag.einbetter, mandant="m1")  # Neustart: derselbe Ordner behält den Index
    neu.verknuepfe(ordner)
    assert len(neu._hinweise()) == 1
    rag.trenne()
    assert not rag.db.exists() and rag.search(WER, "Vorgang") == []


def test_wer_waehrend_einer_frage_widerruft_findet_den_index_nicht_offen(umgebung, monkeypatch):
    # Windows löscht keine offene Datei. Das Einbetten der Frage dauert Sekunden: Dabei ist der Index zu, ein Widerruf löscht ihn, die Suche zeigt nichts.
    rag, ordner, _, _ = umgebung
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    lies_ein(rag, ordner)
    geoeffnet, oeffne = [], rag._oeffne
    monkeypatch.setattr(rag, "_oeffne", lambda: geoeffnet.append(oeffne()) or geoeffnet[-1])
    echt = I.Einbetter.server

    @contextlib.contextmanager
    def server(self):
        with echt(self) as ein:

            def widerrufend(text):
                for c in geoeffnet:
                    with pytest.raises(sqlite3.ProgrammingError):
                        c.execute("SELECT 1")
                rag.widerrufe()
                assert not rag.db.exists()
                return ein(text)

            yield widerrufend

    monkeypatch.setattr(I.Einbetter, "server", server)
    assert rag.search(WER, "Vorgang") == [] and geoeffnet and not rag.db.exists()


def test_ein_anderer_ordner_verwirft_den_alten_index(umgebung, tmp_path):
    rag, ordner, _, _ = umgebung
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    lies_ein(rag, ordner)
    anderer = tmp_path / "anderer"
    anderer.mkdir()
    rag.verknuepfe(anderer)
    assert rag._hinweise() == {} and rag.freigaben() == [] and not rag.db.exists()  # für den neuen Ordner ist nichts freigegeben


def test_eine_falsche_modelldatei_wird_nicht_benutzt(umgebung):
    rag, ordner, merker, _ = umgebung
    word(ordner / "a.docx", "Akte", "Der Vorgang ist abgelegt.")
    Path(rag.einbetter.modell).write_bytes(b"etwas anderes")
    gib(rag, ordner)
    rag.indexiere_start()
    assert not rag.warte(60) and rag.fehler == "Das Modell für die Ordnersuche steht nicht bereit." and not pids(merker)


def test_verknuepfungen_und_versteckte_dateien_werden_nicht_gelesen(umgebung, tmp_path):
    rag, ordner, _, _ = umgebung
    fremd = tmp_path / "fremd"
    word(fremd / "g.docx", "Fremd", "Das liegt außerhalb des Ordners.")
    (ordner / "verweis").symlink_to(fremd, target_is_directory=True)
    (ordner / ".versteckt").write_bytes(b"x")
    lies_ein(rag, ordner)
    assert rag._hinweise() == {} and rag.stand(WER).nicht == [("verweis", "Verknüpfung, wird nicht verfolgt")]


def test_der_index_darf_nicht_im_durchsuchten_ordner_liegen(umgebung, tmp_path):
    rag, _, _, _ = umgebung
    with pytest.raises(I.OrdnerFehler):
        rag.verknuepfe(tmp_path)


def test_abschnitte_enden_an_ueberschriften_und_lange_zeilen_werden_geteilt():
    zeilen = [{"ort": {"absatz": i}, "text": t} for i, t in enumerate(["Mietvertrag", "§ 4 Kündigung", "Die Frist beträgt drei Monate.", "Ein Satz. " * 300], 1)]
    a = I.abschnitte(zeilen)
    assert [x["inhalt"].split("\n")[0] for x in a[:2]] == ["Mietvertrag", "§ 4 Kündigung"]
    assert a[1]["kopf"] == "Mietvertrag" and a[-1]["kopf"] == "Mietvertrag · § 4 Kündigung"
    assert all(len(x["inhalt"]) <= I.ABSCHNITT_MAX for x in a) and a[-1]["zeilen"][0]["ort"] == {"absatz": 4}


def test_volltext_ohne_fuellwoerter_in_wortstuecken():
    assert R._volltext("Wie ist die Frist?") == '"frist"'
    assert R._volltext("und oder") == ""


def test_auch_mit_verdecktem_ordnernamen_kommt_eine_antwort(umgebung):
    rag, ordner, _, _ = umgebung
    word(ordner / "Kuendigung_Anna_Weber" / "ablage.docx", "Ablage", "Die Übergabe der Schlüssel ist am Montag.")
    lies_ein(rag, ordner)
    e = R.antworte(rag, Scripted(lambda n, s: json.dumps({"enthalten": True, "zeilen": [2]})), WER, "Wann ist die Übergabe der Schlüssel?", HEUTE)
    assert e.status == "ok" and "Name nicht gezeigt" in e.text and "Weber" not in e.text


def _viele(ordner, rag) -> None:
    """Genug Unterlagen für zwei Stufen: jede rund 1.000 Zeichen, nur eine nennt die Kaution."""
    for i in range(6):
        word(ordner / f"objekt{i}.docx", f"Objekt {i}", *[f"Die Wartung der Anlage {i} erfolgt nach Plan Nummer {j} und wird im Protokoll abgelegt." for j in range(12)])
    word(ordner / "kaution.docx", "Mietkaution", "Die Kaution beträgt drei Monatsmieten.", *[f"Die Nebenkosten werden jährlich abgerechnet, Position {j} folgt der Verordnung." for j in range(10)])
    lies_ein(rag, ordner)


def _waehlt(wort):
    """Ersatzmodell: nennt die erste Zeile mit dem Wort, sonst keine."""
    def antwort(nachrichten, schema):
        treffer = [int(z.split(":")[0]) for z in nachrichten[1]["content"].splitlines() if re.match(r"\d+: ", z) and wort in z]
        return json.dumps({"enthalten": bool(treffer), "zeilen": treffer[:1] or "keine"})

    return antwort


def test_die_zweite_stufe_liest_nur_was_die_erste_nicht_hatte(umgebung):
    rag, ordner, _, _ = umgebung
    _viele(ordner, rag)
    frage = "Wie hoch ist die Kaution?"
    ein_durchgang = Scripted(_waehlt("gibt es nicht"))
    R.antworte(rag, ein_durchgang, WER, frage, HEUTE, stufe1=None)
    modell, meldungen = Scripted(_waehlt("gibt es nicht")), []
    e = R.antworte(rag, modell, WER, frage, HEUTE, melde=meldungen.append)
    zeilen = lambda c: [z.split(": ", 1)[1] for z in c["messages"][1]["content"].splitlines() if re.match(r"\d+: ", z)]  # noqa: E731
    assert e.status == "keine" and len(modell.calls) == 2 and len(ein_durchgang.calls) == 1
    assert sum(map(len, zeilen(modell.calls[0]))) <= R.STUFE_1 < sum(map(len, zeilen(ein_durchgang.calls[0])))
    assert sorted(zeilen(modell.calls[0]) + zeilen(modell.calls[1])) == sorted(zeilen(ein_durchgang.calls[0]))  # zusammen dasselbe Fenster, keine Zeile doppelt
    assert [(m["art"], m.get("stufe")) for m in meldungen] == [("suchen", None), ("vorschau", None), ("lesen", 1), ("lesen", 2)]


def test_findet_die_erste_stufe_die_stelle_wird_nicht_weitergelesen(umgebung):
    rag, ordner, _, _ = umgebung
    _viele(ordner, rag)
    modell, meldungen = Scripted(_waehlt("Kaution beträgt")), []
    e = R.antworte(rag, modell, WER, "Wie hoch ist die Kaution?", HEUTE, melde=meldungen.append)
    assert e.status == "ok" and "drei Monatsmieten" in e.text and len(modell.calls) == 1
    vorschau = next(m for m in meldungen if m["art"] == "vorschau")["stellen"]
    assert any("drei Monatsmieten" in s["text"] for s in vorschau) and len(vorschau) <= R.VORSCHAU_STELLEN * R.VORSCHAU_ZEILEN
    assert all(set(s) == {"stelle", "text"} and ".docx, " in s["stelle"] for s in vorschau)


def test_abbrechen_beendet_die_ordnerfrage_und_das_einlesen_laeuft_danach_weiter(umgebung):
    rag, ordner, _, _ = umgebung
    _viele(ordner, rag)
    abbruch = threading.Event()
    modell = Scripted(lambda n, s: pytest.fail("nach dem Abbruch wird nicht mehr gefragt"))
    with pytest.raises(R.Abgebrochen):
        R.antworte(rag, modell, WER, "Wie hoch ist die Kaution?", HEUTE, abbruch=abbruch, melde=lambda m: abbruch.set() if m["art"] == "suchen" else None)
    assert not rag._antworten


def test_vor_dem_einlesen_heisst_es_nicht_nicht_gefunden(umgebung):
    rag, ordner, *_ = umgebung
    word(ordner / "vertrag.docx", "Mietvertrag", "Die Kündigungsfrist beträgt drei Monate.")
    gib(rag, ordner)  # freigegeben, aber noch nichts gelesen
    frueh = R.antworte(rag, Scripted(lambda n, s: json.dumps({"enthalten": False, "zeilen": "keine"})), WER, "Wie lange ist die Kündigungsfrist?", HEUTE)
    assert frueh.status == "keine" and frueh.text.startswith(R.WIRD_EINGELESEN) and "Davon wird noch eingelesen: 1." in frueh.text
    lies_ein(rag, ordner)
    spaeter = R.antworte(rag, Scripted(lambda n, s: json.dumps({"enthalten": False, "zeilen": "keine"})), WER, "Wer ist im Urlaub?", HEUTE)
    assert spaeter.text.startswith(R.KEIN_TREFFER) and "eingelesen" not in spaeter.text


def test_blindtest_ordnerweg_liest_nur_das_freigegebene_und_wertet_die_anzeige_aus(umgebung, tmp_path):
    """Das Prüfwerkzeug des Auditors geht den Weg des Dienstes: Nur Freigegebenes steht im Index, Geschütztes aus anderen Ordnern zählt als Leck."""
    import mikro_blindtest as BT

    rag, ordner, _, _ = umgebung
    (ordner / "Rechnungen").mkdir()
    (ordner / "Personal").mkdir()
    word(ordner / "Rechnungen" / "a.docx", "Der Rechnungsbetrag lautet 1.250,00 EUR.", "Zahlbar bis 14.01.2027.")
    word(ordner / "Personal" / "b.docx", "Frau Ott verdient 3.100,00 EUR.")
    eigen, index = BT.ordner_oeffnen(ordner, tmp_path / "pruefablage", rag.einbetter, ["Rechnungen"])
    try:
        assert {x["datei"] for x in index} == {"Rechnungen/a.docx"}
        erg = BT.ordner_fall(Scripted(lambda m, s: '{"enthalten": true, "zeilen": [1]}'), eigen, index, {"id": "o1", "frage": "Wie hoch ist der Rechnungsbetrag?"}, HEUTE)
    finally:
        eigen.trenne()
    assert erg["status"] == "ok" and erg["gewaehlt"] == ["Der Rechnungsbetrag lautet 1.250,00 EUR."] and erg["gezeigt"][0] == erg["gewaehlt"][0]
    wertung = BT.bewerte(erg, {"noetig": erg["gewaehlt"], "geheim": ["3.100,00"]})
    assert wertung["art"] == "vollstaendig" and not wertung["leck"] and not wertung["fremd"]
    assert erg["vorgelegte_texte"] == [x["text"] for x in index]
    nicht_gefunden = BT.bewerte({**erg, "vorgelegte_texte": [], "gewaehlt": [], "gezeigt": []}, {"noetig": ["Zahlbar bis 14.01.2027."]})
    assert [g for _, g in nicht_gefunden["fehlt"]] == ["nicht unter den Stellen für das Modell (Suche)"]


def test_blindtest_ordnerbeispiel_laesst_sich_bauen_und_gibt_personal_nicht_frei(umgebung, tmp_path):
    import mikro_blindtest as BT

    rag, _, _, _ = umgebung
    faelle = ROOT / "research" / "results" / "mikro-pruefpaket" / "beispiel-ordner"
    liste = json.loads((faelle / "faelle.json").read_text(encoding="utf-8"))
    soll = json.loads((faelle / "soll.json").read_text(encoding="utf-8"))["aufgaben"]
    unterlagen = BT.ordner_unterlagen(faelle, liste, tmp_path / "gebaut")
    eigen, index = BT.ordner_oeffnen(unterlagen, tmp_path / "pruefablage", rag.einbetter, liste["freigaben"])
    eigen.trenne()
    text = " ".join(x["text"] for x in index)
    assert soll["ord-1"]["noetig"][0] in text and not any(g in text for g in soll["ord-2"]["geheim"])
