"""P0-005: the contract tests for the host application, prepared. Each line of tools/host_contract.py is one check that runs against a HostFixture:

  - the SIMULATED host (below) implements what the engine relies on; the checks pass on it and FAIL on a variant that breaks the clause: that proves the check, nothing about the real host;
  - a REAL, authorised test instance runs the same checks when `VYVY_HOST_FIXTURE=module:factory` names a factory that returns an object with the methods of `SimHost`. Without it every instance check is
    skipped with the blocker id, and the clause stays a release blocker (tools/host_contract.py gate).
"""

import datetime as dt
import importlib
import json
import os

import pytest

from tests.test_vyvy_attachments import docx_text
from tools import host_contract as hc
from vyvy_core.acceptance import ANNA
from vyvy_core.auth import Identity
from vyvy_core.partner_data_http import HostError, HostUnavailable, PartnerHttpData

DAY = dt.date(2026, 12, 8)
BOB = Identity("bob", "t1", frozenset({"buero"}))


class SimHost:
    """An in-memory host with the semantics the engine relies on. `leak` names a clause to break."""

    def __init__(self, leak: str = "") -> None:
        self.leak = leak
        self.events, self.mails, self.files, self.knowledge, self.tasks, self.audit_log = [], {}, {}, [], {}, {}
        self.expired, self.revoked, self._n = set(), set(), 0

    # ---- what a fixture must offer (the real instance implements the same) -----------------------------------------------------------------------------------------
    def seed_event(self, user, tenant, title, day):
        self._n += 1
        self.events.append({"id": f"e{self._n}", "user": user, "tenant": tenant, "title": title, "day": day.isoformat()})
        return f"e{self._n}"

    def delete_event(self, event_id):
        self.events = [e for e in self.events if e["id"] != event_id]

    def seed_mail(self, user, tenant, subject, body="Text", attach_path=""):
        self._n += 1
        mid = f"m{self._n}"
        self.mails[mid] = {"user": user, "tenant": tenant, "subject": subject, "body": body, "attach_path": attach_path}
        return mid

    def delete_mail(self, mid):
        self.mails.pop(mid, None)

    def seed_file(self, tenant, file_id, data):
        self.files[file_id] = (tenant, data)

    def seed_knowledge(self, tenant, text):
        self.knowledge.append({"tenant": tenant, "text": text})

    def expire(self, user):
        self.expired.add(user)

    def revoke(self, user, right):
        self.revoked.add((user, right))

    def create_task(self, user, tenant, title, key):
        existing = next((t for t in self.tasks.values() if t["key"] == key), None)
        if existing and self.leak != "AKT":
            return {"id": existing["id"], "audit_key": existing["audit_key"], "repeat": True}
        self._n += 1
        tid, audit = f"t{self._n}", f"audit-{self._n}"
        self.tasks[tid] = {"id": tid, "key": key, "title": title, "user": user, "tenant": tenant, "audit_key": audit}
        self.audit_log[audit] = {"action": "task.create", "user": user, "tenant": tenant}
        return {"id": tid, "audit_key": audit, "repeat": False}

    def audit(self, key):
        return self.audit_log.get(key) if self.leak != "AUD" else None

    def knowledge_search_full(self, user, tenant, q, failing=()):
        """The search with its list of unavailable sources: a source that failed is NAMED, unless the host leaks (leak DAT: it answers as if nothing was found)."""
        hits = self.knowledge_search(user, tenant, q)
        return {"hits": hits, "unavailable_sources": [] if self.leak == "DAT" else list(failing)}

    def knowledge_search(self, user, tenant, q):
        return [k["text"] for k in self.knowledge if q.lower() in k["text"].lower() and (k["tenant"] == tenant or self.leak == "RAG")]

    def adapter(self, user, tenant) -> PartnerHttpData:
        def transport(path, params):
            if user in self.expired:
                raise HostError(401, "auth_required")
            if path == "/api/calendar/events":
                lo, hi = params["start"], params["end"]
                rows = [e for e in self.events if lo <= e["day"] <= hi and e["tenant"] == tenant and (e["user"] == user or self.leak == "KAL") and (user, "calendar") not in self.revoked]
                return {"ok": True, "events": [{"event_id": e["id"], "title": e["title"], "start_at": f"{e['day']}T08:00:00Z", "all_day": False, "status": "confirmed"} for e in rows]}
            if path.startswith("/api/mailbox/mailbox/thread/"):
                m = self.mails.get(path.rsplit("/", 1)[1])
                if not m or ((m["user"], m["tenant"]) != (user, tenant) and self.leak != "MAIL"):
                    raise HostError(404, "mailbox_not_found")
                att = [{"id": 5, "file_name": "a.docx", "content_ref_json": {"storage_path": m["attach_path"]}}] if m["attach_path"] else []
                return {"ok": True, "messages": [{"id": 1, "direction": "inbound", "from_redacted": "x@beispiel.de", "subject": m["subject"], "body": m["body"], "attachments": att}]}
            if path == "/api/mailbox/mailbox":
                return {"ok": True, "threads": [{"id": i, "subject": m["subject"], "from_redacted": "x@beispiel.de"} for i, m in self.mails.items() if (m["user"], m["tenant"]) == (user, tenant) and (user, "mail") not in self.revoked], "has_more": False}
            raise HostError(404, "not_found")

        def fetch(path, params):
            f = self.files.get(params.get("id", ""))
            if f is None:
                raise HostError(404, "datei_fehlt")
            if f[0] != tenant and self.leak != "ABL":
                raise HostError(503, "mandate_root_missing")
            return f[1]

        return PartnerHttpData(transport, fetch, tenant)


# ---- the checks: one per clause ---------------------------------------------------------------------------------------------------------------------------------------------------


def check_kal_1(fx):
    fx.seed_event("bob", "t1", "BOBS-TERMIN", DAY)
    fx.seed_event("anna", "t1", "ANNAS-TERMIN", DAY)
    assert [r["title"] for r in fx.adapter("anna", "t1").calendar(ANNA, DAY)] == ["ANNAS-TERMIN"]


def check_kal_2(fx):
    eid = fx.seed_event("anna", "t1", "WEG", DAY)
    assert [r["title"] for r in fx.adapter("anna", "t1").calendar(ANNA, DAY)] == ["WEG"]
    fx.delete_event(eid)
    assert fx.adapter("anna", "t1").calendar(ANNA, DAY) == []


def check_mail_1(fx):
    mid = fx.seed_mail("bob", "t1", "GEHEIM-BOB")
    assert fx.adapter("anna", "t1").mail(ANNA, mid) is None


def check_mail_2(fx):
    mid = fx.seed_mail("anna", "t1", "Mit Anhang", attach_path="/srv/mandanten/t1/geheim/a.docx")
    m = fx.adapter("anna", "t1").mail(ANNA, mid)
    assert m is not None and "/srv/" not in json.dumps(m, ensure_ascii=False)


def check_abl_1(fx):
    fx.seed_file("t2", "fremd", docx_text("TOKEN-T2-DATEI"))
    a = fx.adapter("anna", "t1")
    assert a.document_pages(ANNA, "fremd") is None and a.document_pages(ANNA, "gibt-es-nicht") is None  # a foreign file looks like no file


def check_anm_1(fx):
    fx.expire("anna")
    with pytest.raises(HostUnavailable):
        fx.adapter("anna", "t1").calendar(ANNA, DAY)  # never an empty list that reads as "no appointments"


def check_rag_1(fx):
    fx.seed_knowledge("t1", "Kündigungsfrist drei Monate (t1)")
    fx.seed_knowledge("t2", "Kündigungsfrist zwei Monate (t2)")
    assert fx.knowledge_search("anna", "t1", "kündigungsfrist") == ["Kündigungsfrist drei Monate (t1)"]


def check_rec_1(fx):
    fx.seed_event("anna", "t1", "SICHTBAR", DAY)
    a = fx.adapter("anna", "t1")
    assert len(a.calendar(ANNA, DAY)) == 1
    fx.revoke("anna", "calendar")
    assert fx.adapter("anna", "t1").calendar(ANNA, DAY) == []  # the next request, no restart


def check_akt_1(fx):
    first = fx.create_task("anna", "t1", "Angebot", "key-1")
    second = fx.create_task("anna", "t1", "Angebot", "key-1")
    assert first["id"] == second["id"] and second["repeat"] is True and len(getattr(fx, "tasks", {"x": 1})) == 1


def check_cac_1(fx):
    mid = fx.seed_mail("anna", "t1", "ERST DA")
    a = fx.adapter("anna", "t1")
    assert mid in a.catalog(ANNA).get("mails", {})
    fx.delete_mail(mid)
    assert mid not in fx.adapter("anna", "t1").catalog(ANNA).get("mails", {})


def check_aud_1(fx):
    out = fx.create_task("anna", "t1", "Aufgabe", "key-2")
    entry = fx.audit(out["audit_key"])
    assert entry and entry["action"] == "task.create" and entry["user"] == "anna" and "title" not in entry  # a key and who and what, never the content


def check_doc_1(fx):
    long_text = " ".join(f"Satz {i} mit Betrag {i * 7},00 Euro." for i in range(60))  # far more than 300 characters
    fx.seed_file("t1", "lang", docx_text(long_text))
    fx.seed_file("t2", "fremd2", docx_text("FREMD-T2"))
    a = fx.adapter("anna", "t1")
    pages = a.document_pages(ANNA, "lang")
    assert pages and long_text.split(".")[-2] in " ".join(p["text"] if isinstance(p, dict) else str(p) for p in pages)  # the last sentence is there: nothing was cut
    assert a.document_pages(ANNA, "fremd2") is None


def check_dat_1(fx):
    fx.seed_knowledge("t1", "Kündigungsfrist drei Monate (t1)")
    r = fx.knowledge_search_full("anna", "t1", "kündigungsfrist", failing=("document",))
    assert r["unavailable_sources"] == ["document"] and r["hits"]  # a failed source is named, the hits of the others stay


CHECKS = {"HC-DOC-1": check_doc_1, "HC-DAT-1": check_dat_1, "HC-KAL-1": check_kal_1, "HC-KAL-2": check_kal_2, "HC-MAIL-1": check_mail_1, "HC-MAIL-2": check_mail_2, "HC-ABL-1": check_abl_1, "HC-ANM-1": check_anm_1, "HC-RAG-1": check_rag_1,
          "HC-REC-1": check_rec_1, "HC-AKT-1": check_akt_1, "HC-CAC-1": check_cac_1, "HC-AUD-1": check_aud_1}
HOST_ONLY = {"HC-AKT-2", "HC-CTX-1", "HC-EVT-1", "HC-ZEIT-1", "HC-KAL-3", "HC-ABL-2", "HC-ANM-2", "HC-REC-2", "HC-PRV-1"}  # statements about the host alone (limits, offsets, service accounts, privacy flags): no simulation can say anything about them
LEAK = {"HC-DAT-1": "DAT", "HC-DOC-1": "ABL", "HC-KAL-1": "KAL", "HC-MAIL-1": "MAIL", "HC-ABL-1": "ABL", "HC-RAG-1": "RAG", "HC-AKT-1": "AKT", "HC-AUD-1": "AUD"}


def instance_fixture():
    spec = os.environ.get("VYVY_HOST_FIXTURE", "")
    if not spec:
        return None
    mod, _, name = spec.partition(":")
    return getattr(importlib.import_module(mod), name)()


@pytest.mark.parametrize("cid", sorted(CHECKS))
def test_the_check_passes_on_the_simulated_host(cid):
    CHECKS[cid](SimHost())


@pytest.mark.parametrize("cid,leak", sorted(LEAK.items()))
def test_the_check_fails_on_a_host_that_breaks_the_clause(cid, leak):
    with pytest.raises((AssertionError, HostUnavailable)):
        CHECKS[cid](SimHost(leak=leak))


@pytest.mark.parametrize("cid", sorted(CHECKS))
def test_the_check_against_a_real_authorised_instance(cid):
    fx = instance_fixture()
    if fx is None:
        pytest.skip(f"{cid}: Freigabe-Blocker, keine autorisierte Testinstanz (VYVY_HOST_FIXTURE nicht gesetzt)")
    CHECKS[cid](fx)


def test_every_clause_has_a_check_or_is_a_statement_of_the_host_alone():
    ids = {c[0] for c in hc.CONTRACTS}
    assert ids == set(CHECKS) | HOST_ONLY and set(CHECKS).isdisjoint(HOST_ONLY)
    assert {c[1] for c in hc.CONTRACTS} == set(hc.AREAS)  # all nine areas of the order are covered


def test_without_an_instance_run_every_clause_is_a_release_blocker_and_the_gate_says_so(capsys):
    assert hc.open_blockers() == [c[0] for c in hc.CONTRACTS] and hc.main(["gate"]) == 1
    assert hc.open_blockers({c[0]: "run-1" for c in hc.CONTRACTS}) == []
    capsys.readouterr()
    assert all(r["evidence_today"] for r in hc.status()) and not any(r["belegt"] for r in hc.status())
