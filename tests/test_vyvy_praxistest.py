"""Der Praxistest: Ohne Schalter bleibt nichts zurück, mit Schalter stehen Zeiten, Abbrüche und Urteile auf der Platte und sonst nichts."""

import json
import re
import time

from test_vyvy_container import lies_yaml
from test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401

from tests.ersatzprogramm import nur_eigene_person
from vyvy_core import praxistest as P

FRAGE = "Schreib bitte eine kurze Einladung zum Sommerfest."


def _auftrag(url, s, frage, abbrechen=False):
    k = rufe(url, "/v1/auftrag", "POST", {"frage": frage}, {"X-Vyvy-Sitzung": s})[1]["auftrag"]
    if abbrechen:
        time.sleep(0.2)
        rufe(url, f"/v1/auftrag/{k}", "DELETE", None, {"X-Vyvy-Sitzung": s})
        return k, None
    for _ in range(200):
        d = rufe(url, f"/v1/auftrag/{k}", kopf={"X-Vyvy-Sitzung": s})[1]
        if d["status"] in ("fertig", "fehler", "abgebrochen"):
            return k, d
        time.sleep(0.05)
    raise AssertionError("nicht fertig")


def _warte_auf_zeilen(datei, n):
    for _ in range(100):
        if len(zeilen := P.lies(datei)) >= n:
            return zeilen
        time.sleep(0.05)
    raise AssertionError(zeilen)


def test_ohne_schalter_gibt_es_weder_datei_noch_knopf_noch_schnittstelle(modell, tmp_path):  # noqa: F811
    _, httpd, url = starte(modell, tmp_path)
    try:
        s = sitzung(url)
        _auftrag(url, s, FRAGE)
        assert rufe(url, "/v1/urteil", "POST", {"urteil": "nicht", "antwort": "x"}, {"X-Vyvy-Sitzung": s})[0] == 404
        assert 'data-praxistest="nein"' in rufe(url, "/")[1].decode()
        assert not list(tmp_path.rglob("*.jsonl"))
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_mit_schalter_stehen_nur_zahlen_da_bis_jemand_urteilt(modell, tmp_path):  # noqa: F811
    _, httpd, url = starte(modell, tmp_path, praxistest=tmp_path / "pt")
    datei = tmp_path / "pt" / "praxistest.jsonl"
    try:
        s = sitzung(url)
        assert 'data-praxistest="ja"' in rufe(url, "/")[1].decode()
        k, d = _auftrag(url, s, FRAGE)
        zeilen = _warte_auf_zeilen(datei, 1)
        assert zeilen[0]["ausgang"] == "fertig" and zeilen[0]["auftrag"] == k and zeilen[0]["dateien"] == 0
        assert "Sommerfest" not in datei.read_text(encoding="utf-8") and s not in datei.read_text(encoding="utf-8")
        _auftrag(url, s, "LANG " + FRAGE, abbrechen=True)
        assert _warte_auf_zeilen(datei, 2)[1]["ausgang"] == "abgebrochen"
        assert rufe(url, "/v1/urteil", "POST", {"auftrag": k, "urteil": "nicht", "frage": FRAGE, "antwort": d["ergebnis"]["text"], "grund": "Datum fehlt"}, {"X-Vyvy-Sitzung": s})[0] == 200
        assert rufe(url, "/v1/urteil", "POST", {"auftrag": k, "urteil": "gut", "antwort": "x"}, {"X-Vyvy-Sitzung": s})[0] == 400
        text = P.bericht(P.lies(datei))
        assert "Hätte ich so nicht verschickt: 1" in text and "Datum fehlt" in text and FRAGE in text and "von der Person abgebrochen: 1" in text
        assert nur_eigene_person(datei)
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_bericht_zaehlt_das_letzte_urteil_und_uebersteht_eine_halbe_zeile(tmp_path):
    p = P.Protokoll(tmp_path)
    for i, sek in enumerate((10, 20, 30, 40, 100)):
        p.auftrag(f"a{i}", "fertig", sek, 5 if i == 4 else 0, i % 2, {"text": "[nicht geprüft: 5 Euro]" if i == 0 else "gut"})
    p.auftrag("weg", "verlassen", 70, 0, 0, None)
    p.urteil({"auftrag": "a1", "urteil": "verschickt", "antwort": "gut"})
    p.urteil({"auftrag": "a1", "urteil": "geaendert", "antwort": "gut"})
    with p.datei.open("a", encoding="utf-8") as f:
        f.write('{"zeit": "2026-')
    t = P.bericht(P.lies(p.datei))
    assert "6 Aufträge, 1 beurteilt" in t and "ohne Datei: 3 Antworten, Hälfte in 30 s, neun von zehn in 100 s" in t and "längstens 5 s" in t
    assert "- So verschickt: 0" in t and "- Nach Änderung verschickt: 1" in t and "Seite geschlossen: 1" in t and "Stelle: 1 von 5" in t
    assert P.bericht([]) == "Noch nichts festgehalten."


def test_ein_voller_datentraeger_kostet_nie_die_antwort(tmp_path, capsys):
    p = P.Protokoll(tmp_path)
    p.datei = tmp_path / "fehlt" / "praxistest.jsonl"
    p.auftrag("a", "fertig", 1, 0, 0, {"text": "x"})
    assert "nicht festgehalten" in capsys.readouterr().err
    assert p.urteil({"auftrag": "a", "urteil": "nicht", "antwort": "x"})[0] == 507


def test_der_container_haelt_nur_mit_der_ergaenzung_etwas_fest():
    dienst = P.Path(__file__).resolve().parent.parent / "tools" / "service"
    assert "raxistest" not in (dienst / "compose.yaml").read_text(encoding="utf-8")
    d = lies_yaml((dienst / "compose.praxistest.yaml").read_text(encoding="utf-8"))
    assert d["services"]["dienst"] == {"environment": {"VYVY_PRAXISTEST": "/praxistest"}, "volumes": ["praxistest:/praxistest"]}
    assert d["services"]["auswerten"]["network_mode"] == "none" and "chown vyvy /praxistest" in (dienst / "Dockerfile").read_text(encoding="utf-8")
    cmd = (dienst / "praxistest.cmd").read_bytes()
    assert cmd.count(b"\r\n") == cmd.count(b"\n") and not re.search(rb"^\xef\xbb\xbf", cmd), "cmd.exe braucht CRLF und kein BOM"
    assert json.dumps(sorted(P.URTEILE)) == json.dumps(sorted(re.findall(r'(?:sende|fragen)\("(\w+)"', (dienst.parent.parent / "vyvy_core" / "web" / "index.html").read_text(encoding="utf-8"))))
