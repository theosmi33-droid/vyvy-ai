"""Die Prüfung der Vorspann-Dateien (tools/service/vorspann_pruefen.py): in der Datei stehen Token-Nummern, keine Buchstaben; eine Suche nach einem Kennwort fände dort nie etwas. Nachweisstand: Attrappe des
Modellservers; am echten Server läuft die Prüfung in service-check.yml."""

import datetime as dt
import hashlib
import json
import struct
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from vyvy_core import dienst as D
from vyvy_core import vorspann as V

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "service"))
import vorspann_pruefen as P  # noqa: E402


def vorlage(messages, tools):
    return "<system>" + json.dumps(tools, ensure_ascii=False) + messages[0]["content"] + "<person>" + messages[1]["content"] + "<vyvy>"


@pytest.fixture()
def server():
    """Ein Token je Zeichen: so sagt die Datei genau das, was der Text sagt."""
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, doc):
            raw = json.dumps(doc).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            self._send([{"id": 0}, {"id": 1}])

        def do_POST(self):
            doc = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/detokenize":
                return self._send({"content": "".join(map(chr, doc["tokens"]))})
            assert self.path == "/apply-template" and doc["chat_template_kwargs"] == {"enable_thinking": False}, "es darf kein Slot angefasst werden: " + self.path
            self._send({"prompt": vorlage(doc["messages"], doc.get("tools"))})

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def slot_datei(text: str, medien: int = 0, verpackt: bool = True) -> bytes:
    token = [ord(c) for c in text]
    kern = struct.pack(f"<iII{len(token)}iI{medien}I", -1, 1, len(token), *token, medien, *range(medien)) if verpackt else struct.pack(f"<{len(token)}i", *token)
    return struct.pack("<III", 0x67677371, 4, len(kern) // 4) + kern + b"zustand" * 50


@pytest.fixture()
def fassung(server, tmp_path):
    """Systemtext und Werkzeuge der häufigsten Fassung von heute, wie der Dienst sie rechnet."""
    system, verzeichnis = P.anfang(server, "qwen3.5-9b", True, tmp_path)(D.heute())[0]
    return system, [t for t in verzeichnis if t["function"]["name"] in V.HAEUFIG[0][1]]


def lege(ordner: Path, system: str, tools: list, inhalt: bytes, stand: str = "a" * 16, beleg: bool = True) -> Path:
    ordner.mkdir(exist_ok=True)
    p = ordner / f"{V.Vorspann.name(system, tools)[:-4]}-{stand}.bin"
    p.write_bytes(inhalt)
    if beleg:
        p.with_suffix(".json").write_text(json.dumps({"bytes": len(inhalt), "sha256": hashlib.sha256(inhalt).hexdigest()}))
    return p


def pruefe(server, ordner, capsys):
    rc = P.main([str(ordner), "--server-url", server, "--pack", "qwen3.5-9b"])
    return rc, capsys.readouterr().out


@pytest.mark.parametrize("rest, verpackt", [("", True), ("", False), ("I", True)])
def test_eine_datei_nur_mit_programmtext_besteht(server, tmp_path, fassung, capsys, rest, verpackt):
    system, tools = fassung
    text = vorlage([{"content": system}, V.NEUTRALE_FRAGE], tools) + rest  # das eine Zeichen, das der Server beim Vorrechnen erzeugt, darf dabeistehen
    lege(tmp_path / "c", system, tools, slot_datei(text, verpackt=verpackt))
    rc, aus = pruefe(server, tmp_path / "c", capsys)
    assert rc == 0 and "nur Programmtext" in aus and f"{len(text)} Token" in aus and "1 Datei geprüft, 0 beanstandet" in aus


@pytest.mark.parametrize("stoere, grund", [
    (lambda t: t.replace("Hallo", "KANARI 4711"), "weicht"),
    (lambda t: t + "Meine Kundennummer ist 10023", "weicht"),
    (lambda t: t.replace("<person>", " Die Person heißt Frau Berger.<person>"), "weicht"),
])
def test_worte_einer_person_fallen_auf_und_werden_nicht_ausgegeben(server, tmp_path, fassung, capsys, stoere, grund):
    system, tools = fassung
    lege(tmp_path / "c", system, tools, slot_datei(stoere(vorlage([{"content": system}, V.NEUTRALE_FRAGE], tools))))
    rc, aus = pruefe(server, tmp_path / "c", capsys)
    assert rc == 1 and grund in aus and not any(w in aus for w in ("KANARI", "10023", "Berger"))


def test_fremde_namen_medien_falscher_kopf_und_ein_falscher_beleg_werden_beanstandet(server, tmp_path, fassung, capsys):
    system, tools = fassung
    text, c = vorlage([{"content": system}, V.NEUTRALE_FRAGE], tools), tmp_path / "c"
    lege(c, system, tools, slot_datei(text, medien=1), "b" * 16)
    lege(c, system, tools, b"kein Zustand", "c" * 16)
    lege(c, system, tools, slot_datei(text), "d" * 16).with_suffix(".json").write_text(json.dumps({"bytes": 1, "sha256": "0"}))
    lege(c, system, tools, slot_datei(text), "e" * 16, beleg=False)
    (c / "sitzung-1.bin").write_bytes(slot_datei("Frage einer Person"))
    lege(c, "Ein anderer Systemtext", tools, slot_datei(text), "f" * 16)
    rc, aus = pruefe(server, c, capsys)
    assert rc == 1 and "6 Dateien geprüft, 6 beanstandet" in aus
    for grund in ("Bild", "kein Zustand des Modellservers", "Beleg", "Name", "Systemtext"):
        assert grund in aus, (grund, aus)


def test_die_fassungen_kommender_tage_und_links_im_slot_ordner_gelten(server, tmp_path, capsys):
    montag = D.heute() + dt.timedelta(days=3)
    system, verzeichnis = P.anfang(server, "qwen3.5-9b", True, tmp_path)(montag)[1]
    tools = [t for t in verzeichnis if t["function"]["name"] in ("daten", "buerodatei")]
    kopie = lege(tmp_path / "c", system, tools, slot_datei(vorlage([{"content": system}, V.NEUTRALE_FRAGE], tools)))
    slots = tmp_path / "slots"
    slots.mkdir()
    (slots / V.Vorspann.name(system, tools).replace(".bin", ".platte")).symlink_to(kopie)
    rc, aus = pruefe(server, slots, capsys)
    assert rc == 0 and f"{montag:%d.%m.%Y}" in aus and "buerodatei" in aus


def test_ein_leerer_ordner_ist_kein_nachweis(server, tmp_path, capsys):
    (tmp_path / "c").mkdir()
    assert pruefe(server, tmp_path / "c", capsys)[0] == 2


def test_eine_kopie_die_gerade_geschrieben_wird_ist_kein_befund_eine_liegengebliebene_schon(server, tmp_path, fassung, capsys, monkeypatch):
    """Lauf 51054840366: Während der Prüfung legte der Dienst die Fassung für morgen ab, und die halbe Kopie wurde beanstandet."""
    system, tools = fassung
    gut = slot_datei(vorlage([{"content": system}, V.NEUTRALE_FRAGE], tools))
    c = tmp_path / "c"
    fertig = lege(c, system, tools, gut)
    beleg = fertig.with_suffix(".json").read_text()
    fertig.with_suffix(".json").unlink()  # der Beleg kommt zuletzt
    halb = c / (fertig.name.replace("a" * 16, "b" * 16) + ".teil")
    halb.write_bytes(gut[:100])
    pausen = []

    def pause(s):  # inzwischen schreibt der Dienst zu Ende
        pausen.append(s)
        fertig.with_suffix(".json").write_text(beleg)
        halb.unlink(missing_ok=True)

    monkeypatch.setattr(P.time, "sleep", pause)
    rc, aus = pruefe(server, c, capsys)
    assert rc == 0 and pausen and "1 Datei geprüft, 0 beanstandet" in aus, aus
    halb.write_bytes(gut[:100])
    monkeypatch.setattr(P.time, "sleep", pausen.append)
    rc, aus = pruefe(server, c, capsys)
    assert rc == 1 and "unfertige Kopie" in aus and "2 Dateien geprüft, 1 beanstandet" in aus, aus
