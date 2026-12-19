"""Cloud-Sitzungen auf einem geteilten Server: je Mandant und Sitzung ein Assistent und ein Slot; Identität, Rechtewechsel und Sitzungsende berühren nur den eigenen Slot.

Echter Assistent (vyvy_core/router.py) über SlotChat gegen die Laufzeit-Attrappe mit echten Sockets (tests/fixtures/slot_server.py). Nachweisstand: Attrappe für das Modell, Implementiert für die Sitzungsführung.
"""

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
from slot_server import SlotServer  # noqa: E402

from vyvy_core import acceptance as acc  # noqa: E402
from vyvy_core.auth import Identity, Ledger, Policy  # noqa: E402
from vyvy_core.cloud_sessions import SessionRegistry  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402
from vyvy_core.router import Assistant  # noqa: E402
from vyvy_core.slot_broker import Overloaded, SlotBroker  # noqa: E402

TEXT = "Formuliere höflicher um: Bitte schicken Sie mir die Unterlagen morgen früh zu."
LANGER_TEXT = "Formuliere höflicher um: Bitte schicken Sie mir die Unterlagen morgen früh zu. LANG"
ANNA_T2 = Identity("berta", "t2", frozenset({"buero"}))
ANNA_MEHR = Identity("anna", "t1", frozenset({"buero", "leitung"}))


def build(chat):
    d = acc.fixture()
    return Assistant(chat, d, Policy({k: set(v) | {"x.read"} for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: acc.TODAY, route_chat=chat)


def registry(srv, **kw):
    broker = SlotBroker(LlamaServer(srv.url), wait_s=5.0)
    return broker, SessionRegistry(broker, build, **kw)


def slots_between(srv, start, stop=None):
    """The slots that the model calls since `start` ran in (one request of a person can need several model calls)."""
    return {r["slot"] for r in srv.requests[start:stop]}


def test_je_sitzung_ein_eigener_assistent_und_ein_fester_eigener_slot():
    with SlotServer(2) as srv:
        _, reg = registry(srv)
        reg.ask("t1", "s1", acc.ANNA, TEXT, acc.CATALOG)
        n1 = len(srv.requests)
        reg.ask("t2", "s1", ANNA_T2, TEXT, acc.CATALOG)
        n2 = len(srv.requests)
        reg.ask("t1", "s1", acc.ANNA, TEXT, acc.CATALOG)
        first, second, third = slots_between(srv, 0, n1), slots_between(srv, n1, n2), slots_between(srv, n2)
        assert None not in first | second | third  # every model call is pinned to a slot
        assert len(first) == 1 and len(second) == 1 and first == third and first != second  # a session keeps its slot; two tenants never share one
        assert reg._get("t1", "s1")[1] is not reg._get("t2", "s1")[1]


def test_eine_identitaet_eines_anderen_mandanten_wird_vor_der_ersten_frage_abgewiesen():
    with SlotServer(2) as srv:
        _, reg = registry(srv)
        with pytest.raises(PermissionError):
            reg.ask("t1", "s1", ANNA_T2, TEXT, acc.CATALOG)
        assert srv.requests == [] and reg.count() == 0


def test_rechtewechsel_in_der_sitzung_loescht_nur_deren_slot():
    with SlotServer(2) as srv:
        broker, reg = registry(srv)
        reg.ask("t1", "s1", acc.ANNA, TEXT, acc.CATALOG)
        n1 = len(srv.requests)
        reg.ask("t2", "s1", ANNA_T2, TEXT, acc.CATALOG)
        n2 = len(srv.requests)
        (own,), (other,) = slots_between(srv, 0, n1), slots_between(srv, n1, n2)
        before = len(srv.erased)
        reg.ask("t1", "s1", ANNA_MEHR, TEXT, acc.CATALOG)  # same person, other set of rights: Assistant._bind resets the conversation
        assert srv.erased[before] == own and other not in srv.erased[before:]  # its own slot is erased first, the other tenant's never
        n3 = len(srv.requests)
        reg.ask("t2", "s1", ANNA_T2, TEXT, acc.CATALOG)
        assert srv.requests[n3]["slot"] == other and srv.requests[n3]["cache_n"] > 0  # the other tenant's slot stayed warm


def test_sitzungsende_und_leerlauf_loeschen_nur_den_eigenen_slot():
    now = [0.0]
    with SlotServer(2) as srv:
        broker = SlotBroker(LlamaServer(srv.url), wait_s=5.0)
        reg = SessionRegistry(broker, build, idle_s=100.0, clock=lambda: now[0])
        reg.ask("t1", "s1", acc.ANNA, TEXT, acc.CATALOG)
        n1 = len(srv.requests)
        reg.ask("t2", "s1", ANNA_T2, TEXT, acc.CATALOG)
        (s1,), (s2,) = slots_between(srv, 0, n1), slots_between(srv, n1)
        before = len(srv.erased)
        assert reg.close("t1", "s1") is True and srv.erased[before:] == [s1] and reg.count() == 1
        before = len(srv.erased)
        now[0] = 500.0  # t2 has been idle for longer than the limit: the next request of another session ends it
        reg.ask("t3", "s1", Identity("carl", "t3", frozenset({"buero"})), TEXT, acc.CATALOG)
        assert s2 in srv.erased[before:] and reg.count() == 1


def test_zu_viele_sitzungen_werden_abgewiesen():
    with SlotServer(2) as srv:
        _, reg = registry(srv, max_sessions=1)
        reg.ask("t1", "s1", acc.ANNA, TEXT, acc.CATALOG)
        with pytest.raises(Overloaded):
            reg.ask("t2", "s1", ANNA_T2, TEXT, acc.CATALOG)


def test_anfragen_einer_sitzung_laufen_nacheinander_die_verschiedener_parallel():
    with SlotServer(2, lang_s=0.4) as srv:
        _, reg = registry(srv)
        out = []
        ts = [threading.Thread(target=lambda t=t, s=s, w=w: out.append(reg.ask(t, s, w, LANGER_TEXT, acc.CATALOG))) for t, s, w in (("t1", "s1", acc.ANNA), ("t1", "s1", acc.ANNA), ("t2", "s1", ANNA_T2))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(out) == 3 and all(a is not None for a in out)
        by_slot: dict[int, int] = {}
        for r in srv.requests:
            by_slot[r["ran_in"]] = by_slot.get(r["ran_in"], 0) + 1
        assert sorted(by_slot) == [0, 1]  # two slots in use, nothing on an unpinned slot
