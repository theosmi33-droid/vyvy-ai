"""Zugang zum Dienst und was die Seite zeigt: eigener Name, Hinweis auf die KI, zu langer Text (Funde vom 23.12.2026)."""

import http.client
import re

from test_vyvy_dienst import modell, rufe, sitzung, starte  # noqa: F401

from vyvy_core import ai_act
from vyvy_core import dienst as D

SEITE = D.SEITE.read_text(encoding="utf-8")


def _status(url, host, origin=""):
    adresse = url.removeprefix("http://")
    c = http.client.HTTPConnection(adresse, timeout=10)
    c.putrequest("POST", "/v1/sitzung", skip_host=True)
    for k, v in (("Host", host), ("Origin", origin), ("Content-Length", "2")):
        if v:
            c.putheader(k, v)
    c.endheaders(b"{}")
    r = c.getresponse()
    r.read()
    return r.status


def test_ohne_anmeldung_antwortet_der_dienst_nur_unter_eigenem_namen(modell, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VYVY_NAMEN", "buero-pc, vyvy.firma.example")
    _, httpd, url = starte(modell, tmp_path)
    port = url.rsplit(":", 1)[1]
    try:
        assert [_status(url, h) for h in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}", "buero-pc:8000", "VYVY.firma.example")] == [200] * 5
        assert _status(url, "fremd.example") == 421 and _status(url, "localhost.fremd.example") == 421 and _status(url, "127.0.0.1.fremd.example") == 421
        assert _status(url, f"localhost:{port}", "http://fremd.example") == 421 and _status(url, f"localhost:{port}", "null") == 421
        assert _status(url, f"localhost:{port}", f"http://localhost:{port}") == 200
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_mit_anmeldung_entscheidet_das_token(modell, tmp_path):  # noqa: F811
    _, httpd, url = starte(modell, tmp_path, token="nur-im-test")
    try:
        assert _status(url, "vyvy.firma.example") == 401
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_die_seite_sagt_dass_eine_ki_antwortet():
    kopf = SEITE[SEITE.index("<h1>"):SEITE.index('<ol id="verlauf"')]
    assert ai_act.UI_NOTICE in kopf


def test_zu_langer_text_wird_nicht_still_abgeschnitten(modell, tmp_path):  # noqa: F811
    feld = re.search(r"<textarea id=\"auswahl\"[^>]*>", SEITE).group(0)
    assert "maxlength" not in feld and "zulang" in SEITE
    _, httpd, url = starte(modell, tmp_path)
    try:
        code, d, _ = rufe(url, "/v1/auftrag", "POST", {"frage": "Kürzen", "auswahl": "a" * 20001}, {"X-Vyvy-Sitzung": sitzung(url)})
        assert code == 400 and "20.000" in d["fehler"] and "Text" in d["fehler"], d
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_die_seite_wartet_nicht_ewig_und_prueft_die_dateigroesse_vor_dem_hochladen():
    """Hinter einem Tunnel kommt weder die Absage für eine zu große Datei noch das Ende eines abgestürzten Dienstes an (live am 23.12.2026): Die Seite blieb auf „Ich lade die Datei …“ und bei gesperrtem Knopf stehen."""
    from vyvy_core import bueroweg as BW

    assert f"DATEI_HOECHSTENS = {BW.MAX_BYTES}" in SEITE.replace("10 * 1024 * 1024", str(10 * 1024 * 1024)) and "f.size > DATEI_HOECHSTENS" in SEITE
    abfrage = SEITE[SEITE.index("async function abfragenBis"):SEITE.index("async function verarbeiten")]
    assert "AbortSignal.timeout(" in abfrage
