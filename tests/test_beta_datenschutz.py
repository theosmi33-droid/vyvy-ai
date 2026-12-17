"""Persönliche Beta: Datenschutz nachweisbar (Nutzerauftrag 17.12.2026: keine nicht autorisierten Datenübertragungen, keine versteckten Cloud-Fallbacks).

Drei Nachweise: das Modell wird nur lokal angesprochen, die Oberfläche hört nur auf dieser Maschine, und ohne eingeschaltete Websuche öffnet ein vollständiger Gesprächsdurchlauf keine Verbindung
zu einem anderen Rechner. Die Adressen der Websuche stehen in einer festen Liste; eine neue braucht eine bewusste Änderung hier."""

import json
import re
import socket
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import cloud_lab as L  # noqa: E402
from vyvy_core import kern as K  # noqa: E402
from vyvy_core import llm  # noqa: E402
from vyvy_core.llm import Completion  # noqa: E402
from vyvy_core.timed_llm import TimedServer  # noqa: E402


@pytest.mark.parametrize("url", ["http://127.0.0.1:8080", "http://localhost:8090", "http://[::1]:8080", "http://127.0.0.1"])
def test_the_model_is_spoken_to_on_this_machine_only(url):
    for cls in (llm.LlamaServer, TimedServer):
        assert cls(url).url.startswith(url.rstrip("/"))
    assert llm.OpenAiServer(url, "m").url == url


@pytest.mark.parametrize("url", ["https://api.openai.com", "http://192.168.0.2:8080", "http://example.com", "http://127.0.0.1.evil.example:8080", "http://user@evil.example/", "", "http://x:1"])
def test_a_model_address_on_another_machine_is_refused_for_every_client(url):
    for build in (lambda: llm.LlamaServer(url), lambda: TimedServer(url), lambda: llm.OpenAiServer(url, "m")):
        with pytest.raises(PermissionError, match="nur lokal"):
            build()


def test_the_interface_listens_on_this_machine_only():
    """The way in is the signed-in port forwarding of the codespace or a local browser; never an open address."""
    web = (ROOT / "tools" / "lab_web.py").read_text(encoding="utf-8")
    assert 'host="127.0.0.1"' in web and "0.0.0.0" not in web and '"::"' not in web


def test_the_addresses_the_web_search_can_reach_are_a_fixed_list():
    erlaubt = {"nominatim.openstreetmap.org", "router.project-osrm.org", "de.wikipedia.org", "api.gdeltproject.org", "api.openalex.org", "www.gesetze-im-internet.de",
               "data.bka.gv.at", "ogd.ris.bka.gv.at", "fedlex.data.admin.ch", "www.fedlex.admin.ch", "api.open-meteo.com", "geocoding-api.open-meteo.com",
               "overpass-api.de", "api.crossref.org"}
    from vyvy_core import suche

    hosts = {urllib.parse.urlsplit(q["url"]).hostname for q in K.QUELLEN.values()} | {h for q in suche.STANDARD for h in q.hosts}
    assert hosts <= erlaubt, sorted(hosts - erlaubt)
    # no address of a cloud assistant anywhere in the package or the lab
    cloud = re.compile(r"api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis|openai\.azure\.com|api\.mistral\.ai|api\.cohere|inference\.huggingface|api-inference|bedrock-runtime", re.I)
    for p in [*(ROOT / "vyvy_core").glob("*.py"), *(ROOT / "tools").glob("lab_*.py"), ROOT / "tools" / "cloud_lab.py", ROOT / "tools" / "cloud_lab_backend.py"]:
        assert not cloud.search(p.read_text(encoding="utf-8")), p.name


class _Fake:
    def reset_cache(self):
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None, timeout=None, tools=None):
        return Completion(json.dumps({"aktion": "antwort", "art": "wissen", "text": "Canberra."}), 8, 40, 0.5, {"predicted_n": 8, "predicted_ms": 400, "prompt_n": 40, "prompt_ms": 100})


def test_a_whole_conversation_without_the_web_switch_opens_no_connection_to_another_machine(monkeypatch):
    """Every connect is recorded: with the web search off, a conversation (question, calculation, date, follow-up) talks to nobody but this machine."""
    verbindungen = []
    echtes_connect = socket.socket.connect

    def connect(self, address, *a, **k):
        verbindungen.append(address)
        if not (isinstance(address, tuple) and str(address[0]) in ("127.0.0.1", "::1", "localhost")):
            raise AssertionError(f"Verbindung zu {address!r}")
        return echtes_connect(self, address, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(AssertionError(f"Namensauflösung {a[:1]!r}")))
    lab = L.Lab("http://127.0.0.1:1", chats={"A": _Fake(), "B": _Fake(), "C": _Fake()}, meta={"profil": "test"})
    lab.set_web(False)
    for frage in ("Wie heißt die Hauptstadt von Australien?", "Ein Laptop kostet 849 Euro netto. Was kostet er brutto bei 19 Prozent?", "Welcher Wochentag ist der 3. Mai 2027?", "Und eine Woche später?",
                  "Wie ist das Wetter in Berlin?", "Suche im Internet nach dem neuesten DAX-Stand."):
        lab.ask("A", frage)
    assert [v for v in verbindungen if not (isinstance(v, tuple) and str(v[0]) in ("127.0.0.1", "::1", "localhost"))] == []


def test_the_network_tools_do_not_exist_for_the_model_without_the_switch():
    namen = {w.name for w in K.registry(False, False, False)}
    assert not namen & set(K.QUELLEN) and "seite" not in namen
    with pytest.raises(ValueError, match="ausgeschaltet"):
        K.fuehre_aus("nachrichten", ["Zugspitze"], K.Lauf(anfrage="x", heute="2026-12-17"))
