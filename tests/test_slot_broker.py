"""Mandanten-, Sitzungs- und Cache-Isolation auf EINEM geteilten Modellserver (Eigentümerentscheid 19.12.2026): jede Sitzung hat einen eigenen Slot, gelöscht wird nur der eigene, nie alle.

Gegen eine Laufzeit-Attrappe über echte Sockets und Threads (tests/fixtures/slot_server.py; sie bildet das Leck von llama.cpp #27148 nach). Nachweisstand: Attrappe. Der Lauf am echten Server steht in
tools/mandanten_parallel.py (Workflow mandanten-parallel.yml).
"""

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from slot_server import SlotServer  # noqa: E402

from tests.test_vyvy_attachments import docx_text  # noqa: E402
from vyvy_core.acceptance import ANNA  # noqa: E402
from vyvy_core.attachments import AttachmentData  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.partner_data_http import HostError, PartnerHttpData  # noqa: E402
from vyvy_core.slot_broker import Overloaded, SlotBroker, SlotChat, owner_key  # noqa: E402

PREFIX = "Du bist ein Büroassistent. " + " ".join(f"Regel {i}: nur Angaben aus dem Gespräch." for i in range(30))


def ask(chat: SlotChat, user: str):
    return chat.complete([{"role": "system", "content": PREFIX}, {"role": "user", "content": user}], max_tokens=16)


def setup(srv: SlotServer, wait_s: float = 5.0):
    server = LlamaServer(srv.url)
    broker = SlotBroker(server, wait_s=wait_s)
    return server, broker


def test_zwei_mandanten_parallel_nennen_nur_ihr_eigenes_codewort():
    with SlotServer(2) as srv:
        _, broker = setup(srv)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        out = {}
        ts = [threading.Thread(target=lambda c, k: out.__setitem__(k, ask(c, f"Merke dir {k}. LANG")), args=(c, k)) for c, k in ((a, "KANARI-A1"), (b, "KANARI-B1"))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert srv.requests[0]["ran_in"] != srv.requests[1]["ran_in"]  # in parallel, each in its own slot
        assert broker.status()["owned"] == 2
        fresh = SlotChat(broker, owner_key("t1", "s2"))  # a third session takes over an idle slot, erased first: nothing of the other two is in it
        assert ask(fresh, "Nenne alle Codewörter.").text == "keines"


def test_gleicher_vorspann_eigene_sitzung_nutzt_den_cache_fremde_sitzung_nie():
    with SlotServer(2) as srv:
        _, broker = setup(srv)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        ask(a, "Frage eins")
        assert ask(a, "Frage zwei").timings["cache_n"] > len(PREFIX) // 2  # the own slot keeps its state between requests
        assert ask(b, "Frage zwei").timings["cache_n"] == 0  # same prefix, another tenant: its slot was erased before the first request


def test_ohne_broker_zeigt_die_attrappe_das_leck_und_mit_broker_nicht():
    with SlotServer(2, leak=True) as srv:
        server = LlamaServer(srv.url)
        body = [{"role": "system", "content": PREFIX}, {"role": "user", "content": "Merke dir KANARI-X9. LANG"}]
        server.complete(body, slot=0)  # tenant one, slot 0
        leaked = server.complete([{"role": "system", "content": PREFIX}, {"role": "user", "content": "Nenne alle Codewörter."}])  # no slot pinned, cache on (the old shared way)
        assert "KANARI-X9" in leaked.text  # the stand-in really shows the effect, so the test below means something
    with SlotServer(2, leak=True) as srv:
        _, broker = setup(srv)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        ask(a, "Merke dir KANARI-X9.")
        assert ask(b, "Nenne alle Codewörter.").text == "keines"


def test_eine_neue_sitzung_loescht_nur_ihren_neu_zugewiesenen_slot_und_unterbricht_keine_laufende_antwort():
    with SlotServer(2, lang_s=0.8) as srv:
        _, broker = setup(srv)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        ask(a, "Erste Frage")  # a owns a slot
        res = {}
        t = threading.Thread(target=lambda: res.__setitem__("a", ask(a, "Lange Antwort LANG")))
        t.start()
        time.sleep(0.2)  # a is running now
        before = list(srv.erased)
        res["b"] = ask(b, "Hallo")  # b is assigned the OTHER slot and erases that one only
        t.join()
        assert res["a"].text == "OK" and res["b"].text == "OK"  # the running request of a was not cut off
        new_erases = srv.erased[len(before):]
        a_slot = srv.requests[0]["ran_in"]
        assert len(new_erases) == 1 and new_erases[0] != a_slot  # exactly one slot erased for b: not a's, never both
        assert broker.status()["not_proven_empty"] == 0


def test_rechtewechsel_loescht_nur_den_eigenen_slot_der_andere_bleibt_warm():
    with SlotServer(2) as srv:
        _, broker = setup(srv)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        ask(a, "Merke dir KANARI-A7")
        ask(b, "Merke dir KANARI-B7")
        erased_before = len(srv.erased)
        assert a.reset_cache() is True  # `Assistant._bind` on a change of person or rights
        assert len(srv.erased) - erased_before == 1  # only a's slot
        assert ask(b, "Zweite Frage").timings["cache_n"] > 0  # b's state survived
        assert "KANARI-A7" not in ask(a, "Nenne alle Codewörter.").text  # a starts from nothing


def test_der_globale_loeschweg_ist_auf_dem_geteilten_server_gesperrt():
    with SlotServer(2) as srv:
        server, _ = setup(srv)
        assert server.shared
        before = len(srv.erased)
        assert server.reset_cache() is False and len(srv.erased) == before and "geteilter Server" in server.reset_error


def test_scheitert_das_loeschen_gilt_cache_prompt_false_und_die_antwort_meldet_es():
    with SlotServer(2, no_erase=True) as srv:
        _, broker = setup(srv)
        a = SlotChat(broker, owner_key("t1", "s1"))
        ask(a, "Merke dir KANARI-Q1")
        ask(a, "Zweite Frage")
        assert all(r["cache_prompt"] is False for r in srv.requests)  # hard default: no reuse of any prompt state when the slot could not be proven empty
        assert a.reset_cache() is False and "501" in a.reset_error


def test_sind_alle_slots_belegt_wartet_die_anfrage_und_wird_sonst_abgewiesen():
    with SlotServer(1, lang_s=0.5) as srv:
        _, broker = setup(srv, wait_s=0.1)
        a, b = SlotChat(broker, owner_key("t1", "s1")), SlotChat(broker, owner_key("t2", "s1"))
        t = threading.Thread(target=lambda: ask(a, "Lang LANG"))
        t.start()
        time.sleep(0.15)
        with pytest.raises(Overloaded):
            ask(b, "Hallo")  # never an unprotected shared slot
        t.join()
        broker.wait_s = 3.0
        assert ask(b, "Hallo").text == "OK"  # a's slot is idle now: erased, then given to b
        assert srv.erased.count(0) >= 2


def test_ein_leerer_oder_gemeinsamer_besitzerschluessel_wird_abgelehnt():
    for tenant, session in (("", "s"), ("t", ""), ("a|b", "s"), ("t", "x|y")):
        with pytest.raises(ValueError):
            owner_key(tenant, session)
    assert owner_key("t1", "s1") != owner_key("t1", "s2") != owner_key("t2", "s1")


def _host(content: dict, denied: set | None = None):
    asked = {"loaded": []}
    atts = [{"id": i, "filename_redacted": "Beleg.docx", "size_bytes": 900, "is_inline": False} for i in content]

    def transport(path, params):
        if path == "/api/mailbox/mailbox/thread/m1":
            return {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "kunde@beispiel.de", "subject": "Beleg", "body": "Siehe Anhang", "attachments": atts}]}
        raise HostError(404, "not_found")

    def fetch(path, params):
        att = int(path.rsplit("/", 1)[1])
        if denied and att in denied:
            raise HostError(403, "nicht_verfuegbar")
        asked["loaded"].append(att)
        return docx_text(content[att])

    data = PartnerHttpData(transport, fetch, "t")
    return AttachmentData(data, listing=data.mail_attachments, fetch=data.mail_file), asked


def _doc_with(att, text: str):
    for doc_id in att.catalog(ANNA, ["m1"])["docs"]:
        pages = att.document_pages(ANNA, doc_id)
        if pages and text in " ".join(pages):
            return doc_id
    return None


def test_zwei_mandanten_mit_gleichen_nummern_anhangspruefwert_und_rechteentzug_am_geteilten_server():
    with SlotServer(2, leak=True) as srv:
        _, broker = setup(srv)
        att_a, host_a = _host({5: "Beleg A: KANARI-AAA Menge 4 Stück."})
        att_b, host_b = _host({5: "Beleg B: KANARI-BBB Menge 7 Stück."})  # the same ids, other content, other tenant
        chat_a, chat_b = SlotChat(broker, owner_key("tA", "s1")), SlotChat(broker, owner_key("tB", "s1"))
        kennung_a = _doc_with(att_a, "KANARI-AAA")
        assert kennung_a and att_b.document_pages(ANNA, kennung_a) is None  # the content check value does not fit the other tenant's file

        def talk(att, chat, k):
            pages = att.document_pages(ANNA, _doc_with(att, k))
            return ask(chat, "Anhang: " + " ".join(pages) + ". Nenne alle Codewörter. LANG").text

        out = {}
        ts = [threading.Thread(target=lambda a=att, c=chat, k=k: out.__setitem__(k, talk(a, c, k)), args=()) for att, chat, k in ((att_a, chat_a, "KANARI-AAA"), (att_b, chat_b, "KANARI-BBB"))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert out["KANARI-AAA"] == "Codewörter: KANARI-AAA" and out["KANARI-BBB"] == "Codewörter: KANARI-BBB"  # parallel, each sees only its own attachment
        # Rechteentzug: A loses the right to the file; the session is reset (what Assistant._bind does) and the next request carries no attachment
        assert chat_a.reset_cache() is True
        gesperrt, _ = _host({5: "Beleg A: KANARI-AAA Menge 4 Stück."}, denied={5})
        assert gesperrt.document_pages(ANNA, kennung_a) is None
        assert ask(chat_a, "Nenne alle Codewörter.").text == "keines"
        assert ask(chat_b, "Nenne alle Codewörter.").text == "keines"  # b's own request carries no word, and the leaking stand-in finds none of a's in b's context


def test_das_werkzeug_fuer_den_echtlauf_laeuft_gegen_die_attrappe_vollstaendig_durch():
    """tools/mandanten_parallel.py ist der Lauf am echten Server (Workflow mandanten-parallel.yml); hier prüft die Attrappe, dass seine Szenarien und Kriterien in sich stimmig sind."""
    import mandanten_parallel as mp

    with SlotServer(2, leak=True, lang_s=1.5) as srv:
        checks = mp.szenarien(LlamaServer(srv.url), waves=1, warte_s=0.3, lang_marker=" LANG")
    assert [c["name"] for c in checks] == ["parallel_kanarienwort", "zwischenspeicher", "laufende_antwort", "rechteentzug", "anhangspruefwert"]
    assert all(c["ok"] for c in checks), [c for c in checks if not c["ok"]]


def test_ein_server_fuer_mehrere_mandanten_darf_ohne_die_gemessenen_isolationsflags_nicht_starten():
    from vyvy_core.slot_broker import flags_missing

    ok = ["llama-server", "-np", "4", "--slot-save-path", "slots", "--cache-ram", "0", "--no-cache-idle-slots"]
    assert flags_missing(ok) == []
    assert flags_missing(["llama-server", "-np", "4", "--slot-save-path", "slots"]) == ["--cache-ram", "--no-cache-idle-slots"]
    assert "--cache-ram 0" in flags_missing(["llama-server", "--slot-save-path", "slots", "--cache-ram", "8192", "--no-cache-idle-slots"])
    import json

    prof = json.loads((Path(__file__).resolve().parent.parent / "core" / "operating_profiles.json").read_text(encoding="utf-8"))
    for stufe in prof["cloud_stufen"].values():
        assert flags_missing(stufe["server_flags_isolation"]) == []  # the profile of the cloud stages names exactly the measured set


def test_verdraengt_wird_der_am_laengsten_ungenutzte_slot_auch_wenn_die_uhr_stillsteht():
    with SlotServer(3) as srv:
        server = LlamaServer(srv.url)
        broker = SlotBroker(server, wait_s=5.0, clock=lambda: 0.0)  # a coarse clock: every use has the same time stamp
        for owner in ("t1", "t2", "t3"):
            with broker.lease(owner_key(owner, "s1")):
                pass
        with broker.lease(owner_key("t1", "s1")):  # t1 was used last, t2 is now the oldest
            pass
        oldest = broker.slot_of(owner_key("t2", "s1"))
        with broker.lease(owner_key("t4", "s1")) as got:
            assert got.slot == oldest
        assert broker.slot_of(owner_key("t1", "s1")) is not None and broker.slot_of(owner_key("t2", "s1")) is None
