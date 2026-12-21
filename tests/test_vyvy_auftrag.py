"""Antwortweg als Auftrag mit Abfrage und echtem Abbruch (vyvy_core/dienst.py, vyvy_core/llm.py), gegen einen Ersatz-Modellserver auf echten Sockets.

Anlass (Browserlauf 21.12.2026, Codespace): die Portweiterleitung beendet jede Anfrage nach 100 s mit HTTP 504, das 9B braucht ohne GPU drei bis zehn Minuten, und der Dienst rechnete eine Anfrage,
deren Client längst aufgegeben hatte, bis zum Ende weiter. Nachweisstand: Attrappe für das Modell (sie merkt eine getrennte Verbindung wie llama-server); echt sind HTTP-Schicht, Abbruch der Verbindung,
SlotBroker, SessionRegistry und dialog.antworte. Die Oberfläche ist hier nur statisch geprüft."""

import socket
import threading
import time
from pathlib import Path

import pytest

from tests.test_vyvy_dienst import Modell, rufe, sitzung, starte
from vyvy_core import dienst as D
from vyvy_core import llm

ROOT = Path(__file__).resolve().parent.parent
KOPF = D.SITZUNG_KOPF


@pytest.fixture()
def modell():
    m = Modell()
    yield m
    m.schliessen()


def auftrag(url, s, frage="Hallo"):
    return rufe(url, "/v1/auftrag", "POST", {"frage": frage}, {KOPF: s})


def abfragen(url, s, kennung):
    return rufe(url, f"/v1/auftrag/{kennung}", "GET", kopf={KOPF: s})


def warte_auf(url, s, kennung, ziel=("fertig", "fehler", "abgebrochen"), bis=20.0):
    ende = time.time() + bis
    while time.time() < ende:
        code, doc, _ = abfragen(url, s, kennung)
        if code == 200 and doc["status"] in ziel:
            return doc
        assert code == 200, (code, doc)
        time.sleep(0.1)
    raise AssertionError("Auftrag blieb in " + str(doc))


@pytest.fixture()
def lang(tmp_path):
    m = Modell(slots=2, lang_s=6.0)
    d, httpd, url = starte(m, tmp_path, verwaist_s=60.0)
    try:
        yield d, url, m
    finally:
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


# ---- Unterbau: die Anfrage an das Modell lässt sich abbrechen ----

def test_eine_anfrage_an_den_modellserver_endet_sofort_wenn_der_abbruch_gesetzt_wird():
    """Ein Server, der annimmt und nie antwortet: ohne Abbruch bliebe der Aufruf bis zur Zeitgrenze hängen."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    verbunden = []
    threading.Thread(target=lambda: verbunden.append(srv.accept()[0]), daemon=True).start()
    abbruch = threading.Event()
    server = llm.LlamaServer(f"http://127.0.0.1:{srv.getsockname()[1]}", timeout=30)
    threading.Timer(0.4, abbruch.set).start()
    t0 = time.time()
    with pytest.raises(llm.Abgebrochen):
        server.complete([{"role": "user", "content": "x"}], abbruch=abbruch)
    assert time.time() - t0 < 3.0
    assert issubclass(llm.Abgebrochen, OSError), "der Kern fängt OSError und beendet seine Schleife ohne Absturz"
    verbunden[0].settimeout(2)
    while (stueck := verbunden[0].recv(65536)) != b"":  # erst kommt die Anfrage, dann das Ende der Verbindung
        pass
    assert stueck == b"", "der Server sieht das Ende der Verbindung"
    srv.close()


def test_ein_schon_gesetzter_abbruch_sendet_gar_nichts():
    abbruch = threading.Event()
    abbruch.set()
    server = llm.LlamaServer("http://127.0.0.1:9", timeout=5)  # Port 9: hier hört niemand zu
    with pytest.raises(llm.Abgebrochen):
        server.complete([{"role": "user", "content": "x"}], abbruch=abbruch)


# ---- Auftrag starten, abfragen ----

def test_der_auftrag_kommt_sofort_mit_202_und_kennung_obwohl_das_modell_lange_rechnet(lang):
    d, url, m = lang
    s = sitzung(url)
    t0 = time.time()
    code, doc, _ = auftrag(url, s, "LANG bitte")
    assert code == 202 and doc["auftrag"] and doc["status"] in ("wartet", "denkt") and time.time() - t0 < 1.0, (code, doc)


def test_die_abfrage_zeigt_den_status_und_am_ende_das_ergebnis_einmal(modell, tmp_path):
    d, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        code, doc, _ = auftrag(url, s, "Wie heißt die Hauptstadt von Frankreich?")
        assert code == 202
        erg = warte_auf(url, s, doc["auftrag"])
        assert erg["status"] == "fertig" and erg["ergebnis"]["text"] and erg["ergebnis"]["status"] in ("answered", "partial")
        assert abfragen(url, s, doc["auftrag"])[0] == 404, "ein fertiges Ergebnis wird einmal ausgeliefert und danach vergessen (Zero-Retention)"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_der_status_ist_klartext_und_kennt_die_schritte(lang):
    d, url, m = lang
    s = sitzung(url)
    _, doc, _ = auftrag(url, s, "LANG bitte")
    time.sleep(0.6)
    code, st, _ = abfragen(url, s, doc["auftrag"])
    assert code == 200 and st["status"] in ("wartet", "denkt", "liest_dateien", "rechnet", "prueft")
    assert st["text"] and "{" not in st["text"] and st["sekunden"] >= 0
    rufe(url, f"/v1/auftrag/{doc['auftrag']}", "DELETE", kopf={KOPF: s})


def test_ein_zweiter_auftrag_derselben_sitzung_wird_mit_409_abgelehnt_solange_einer_laeuft(lang):
    d, url, m = lang
    s = sitzung(url)
    auftrag(url, s, "LANG bitte")
    code, doc, _ = auftrag(url, s, "Hallo")
    assert code == 409 and "Auftrag" in doc["fehler"] and doc["fehler"].strip().endswith((".", "!"))


def test_ein_auftrag_gehoert_seiner_sitzung_und_braucht_bei_einem_token_die_anmeldung(modell, tmp_path):
    d, httpd, url = starte(modell, tmp_path, token="geheim-nur-im-test")
    try:
        k = {"Authorization": "Bearer geheim-nur-im-test"}
        s1 = rufe(url, "/v1/sitzung", "POST", {}, k)[1]["sitzung"]
        s2 = rufe(url, "/v1/sitzung", "POST", {}, k)[1]["sitzung"]
        assert rufe(url, "/v1/auftrag", "POST", {"frage": "Hallo"}, {KOPF: s1})[0] == 401
        code, doc, _ = rufe(url, "/v1/auftrag", "POST", {"frage": "Hallo"}, {KOPF: s1, **k})
        assert code == 202
        assert rufe(url, f"/v1/auftrag/{doc['auftrag']}", "GET", kopf={KOPF: s2, **k})[0] == 404, "eine fremde Sitzung sieht den Auftrag nicht"
        assert rufe(url, f"/v1/auftrag/{doc['auftrag']}", "GET", kopf={KOPF: s1})[0] == 401
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_schlechte_auftraege_werden_abgelehnt(lang):
    d, url, m = lang
    s = sitzung(url)
    assert rufe(url, "/v1/auftrag", "POST", {"frage": ""}, {KOPF: s})[0] == 400
    assert rufe(url, "/v1/auftrag", "POST", {"frage": "Hallo"}, {KOPF: "geraten"})[0] == 404
    assert rufe(url, "/v1/auftrag/gibtsnicht", "GET", kopf={KOPF: s})[0] == 404


def test_der_synchrone_antwortweg_bleibt_unveraendert(lang):
    d, url, m = lang
    s = sitzung(url)
    code, doc, _ = rufe(url, "/v1/antwort", "POST", {"frage": "Hallo"}, {KOPF: s})
    assert code == 200 and doc["text"]


# ---- Abbruch ----

def test_abbrechen_beendet_den_auftrag_sofort_und_trennt_die_verbindung_zum_modell(lang):
    d, url, m = lang
    s = sitzung(url)
    _, doc, _ = auftrag(url, s, "LANG bitte")
    time.sleep(0.8)  # das Modell rechnet
    t0 = time.time()
    code, a, _ = rufe(url, f"/v1/auftrag/{doc['auftrag']}", "DELETE", kopf={KOPF: s})
    assert code == 200 and a["status"] == "abgebrochen" and time.time() - t0 < 1.0
    ende = time.time() + 3
    while m.getrennt == 0 and time.time() < ende:
        time.sleep(0.05)
    assert m.getrennt >= 1, "der Modellserver hat das Ende der Verbindung gesehen und hört auf zu rechnen"
    erst = abfragen(url, s, doc["auftrag"])
    assert erst[0] == 200 and erst[1]["status"] == "abgebrochen" and "ergebnis" not in erst[1]


def test_nach_dem_abbruch_ist_der_slot_frei_und_die_sitzung_nimmt_den_naechsten_auftrag(lang):
    d, url, m = lang
    s = sitzung(url)
    _, doc, _ = auftrag(url, s, "LANG bitte")
    time.sleep(0.6)
    rufe(url, f"/v1/auftrag/{doc['auftrag']}", "DELETE", kopf={KOPF: s})
    abfragen(url, s, doc["auftrag"])
    m.lang_s = 0.0  # die frühere Frage steht im Verlauf der Sitzung und enthält das Stichwort der Attrappe
    t0 = time.time()
    code, neu, _ = auftrag(url, s, "Wie heißt die Hauptstadt von Frankreich?")
    assert code == 202
    erg = warte_auf(url, s, neu["auftrag"], bis=10)
    assert erg["status"] == "fertig" and time.time() - t0 < 6.0, "nicht erst nach den sechs Sekunden des abgebrochenen Auftrags"


def test_ein_auftrag_den_niemand_mehr_abfragt_wird_abgebrochen(tmp_path):
    m = Modell(slots=2, lang_s=8.0)
    d, httpd, url = starte(m, tmp_path, verwaist_s=0.8)
    try:
        s = sitzung(url)
        _, doc, _ = auftrag(url, s, "LANG bitte")
        time.sleep(0.5)
        assert abfragen(url, s, doc["auftrag"])[1]["status"] != "abgebrochen"  # die Abfrage hält ihn am Leben
        ende = time.time() + 6
        while m.getrennt == 0 and time.time() < ende:
            time.sleep(0.1)
        assert m.getrennt >= 1, "verwaist: Tab zu, der Dienst trennt die Verbindung zum Modell von selbst"
        assert abfragen(url, s, doc["auftrag"])[1]["status"] == "abgebrochen"
    finally:
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


def test_wer_regelmaessig_abfragt_wird_nicht_als_verwaist_abgebrochen(tmp_path):
    m = Modell(slots=2, lang_s=2.5)
    d, httpd, url = starte(m, tmp_path, verwaist_s=1.0)
    try:
        s = sitzung(url)
        _, doc, _ = auftrag(url, s, "LANG bitte")
        erg = warte_auf(url, s, doc["auftrag"], bis=15)
        assert erg["status"] == "fertig" and m.getrennt == 0
    finally:
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


# ---- Zero-Retention ----

def test_sitzungsende_bricht_den_laufenden_auftrag_ab_und_loescht_alles(lang, tmp_path):
    d, url, m = lang
    s = sitzung(url)
    auftrag(url, s, "LANG bitte")
    time.sleep(0.6)
    code, doc, _ = rufe(url, "/v1/sitzung", "DELETE", kopf={KOPF: s})
    assert code == 200
    assert d._auftraege == {}, "nichts von Aufträgen bleibt im Speicher des Dienstes"
    ende = time.time() + 3
    while m.getrennt == 0 and time.time() < ende:
        time.sleep(0.05)
    assert m.getrennt >= 1
    assert rufe(url, "/v1/auftrag", "POST", {"frage": "Hallo"}, {KOPF: s})[0] == 404


def test_ein_fehlschlag_wird_als_fehler_mit_satz_gemeldet_und_nicht_gespeichert(modell, tmp_path):
    d, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        modell.antwort_text = '{"aktion": "buerodatei", "args": {"auftrag": "{\\"aktion\\": \\"pdf_lesen\\", \\"datei\\": \\"scan.pdf\\"}"}}\n{"aktion": "buerodatei", "args": {}}'  # der Werkzeugtext wird nie als Antwort gezeigt
        _, doc, _ = auftrag(url, s, "Lies bitte die Datei")
        erg = warte_auf(url, s, doc["auftrag"])
        assert erg["status"] == "fehler" and erg["code"] == 502 and "aktion" not in erg["fehler"] and erg["fehler"].strip().endswith(".")
        assert "text" not in erg.get("ergebnis", {}), erg
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_der_dienst_speichert_weder_frage_noch_antwort_im_auftrag(modell, tmp_path):
    d, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        _, doc, _ = auftrag(url, s, "Geheimfrage-4711 bitte beantworten")
        warte_auf(url, s, doc["auftrag"])
        rest = repr(d._auftraege) + repr(vars(d))
        assert "Geheimfrage-4711" not in rest
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---- Oberfläche (statisch) ----

def test_die_oberflaeche_nutzt_den_auftrag_zeigt_den_status_und_bietet_abbrechen():
    html = (ROOT / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8")
    assert "/v1/auftrag" in html and "setTimeout" in html or "setInterval" in html
    assert 'id="abbrechen"' in html and "Abbrechen" in html
    assert 'method: "DELETE"' in html and "/v1/auftrag/" in html
    assert "/v1/antwort" not in html, "keine lange synchrone Anfrage mehr aus der Oberfläche"
    assert "e.message" not in html
