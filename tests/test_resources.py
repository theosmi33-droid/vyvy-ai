"""P1-009: shared resource control and the cut text. The governor never lets the sum of reservations exceed the class budget, whatever runs at the same time."""

import json
import threading
import time

import pytest

from vyvy_core import resources as res
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import Completion
from vyvy_core.router import ROUTE_FIELDS, Assistant
from tests.test_vyvy_dialogs import ANNA


def gov(budget=4000, base=3300, **r):
    return res.Governor(budget, base, {"ocr": 300, "audio": 250, "docs": 200, **r})


def test_a_job_that_fits_runs_and_gives_its_share_back():
    g = gov()
    with g.reserve("ocr"):
        assert g.free_mb == 400 and g.report()["held"] == [{"job": "ocr", "mb": 300}]
    assert g.free_mb == 700 and g.report()["held"] == []


def test_a_job_that_does_not_fit_beside_another_is_refused_with_the_numbers_and_recorded():
    g = gov()
    with g.reserve("ocr"), pytest.raises(res.ResourceBusy) as e:
        with g.reserve("audio"):  # 3300 + 300 + 250 > 4000? 3850 fits; a second ocr does not: 3300 + 300 + 300 + 200
            with g.reserve("docs"):
                pass
    assert e.value.job == "docs" and e.value.wanted_mb == 200 and e.value.free_mb == 150 and g.refused[-1]["why"] == "budget held by other jobs"


def test_a_job_without_a_measured_reservation_is_not_admitted_and_one_larger_than_the_budget_never():
    g = gov()
    with pytest.raises(res.Unmeasured):
        with g.reserve("vision"):
            pass
    with pytest.raises(res.ResourceBusy):
        with gov(huge=900).reserve("huge"):
            pass
    with pytest.raises(ValueError):
        res.Governor(4000, 4000)


def test_a_waiting_job_starts_when_another_gives_its_share_back_and_the_budget_is_never_exceeded():
    g = gov(base=3400)  # 600 free: two ocr jobs (300) fit exactly, a third has to wait
    peak, lock = [0], threading.Lock()

    def job():
        with g.reserve("ocr", wait_seconds=5):
            with lock:
                peak[0] = max(peak[0], g.used_mb)
            time.sleep(0.05)

    threads = [threading.Thread(target=job) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak[0] <= 4000 and g.used_mb == 3400 and not g.refused


def test_the_context_headroom_says_before_sending_whether_the_request_fits_without_a_cut():
    assert res.context_headroom(3000, 300, 4096) == {"need": 3364, "context": 4096, "fits": True, "over_by": 0}
    assert res.context_headroom(3900, 300, 4096)["fits"] is False and res.context_headroom(3900, 300, 4096)["over_by"] == 168


class Cut:
    """A writer that is cut at the token limit: the text looks like an answer, the finish reason says it is not."""

    def __init__(self, reasons):
        self.reasons, self.calls = list(reasons), 0

    def complete(self, messages, *, schema=None, max_tokens=300):
        if schema is not None and "tool" in json.dumps(schema)[:300]:
            return Completion(json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "mail_summary", "mail_id": "m1"}), 5)
        self.calls += 1
        body = messages[-1]["content"].split("<daten>")[1].split("</daten>")[0].strip()
        return Completion(body[: len(body) // 2] if self.reasons[min(self.calls - 1, len(self.reasons) - 1)] == "length" else body, 10, None, 0.0, None, self.reasons[min(self.calls - 1, len(self.reasons) - 1)])


def _mail_assistant(chat):
    d = FixtureData()
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "kunde@beispiel.de", "subject": "Anfrage", "body": "Bitte bis 15.12.2026 ein Angebot für 12 Stück senden."}}
    return Assistant(chat, d, Policy({"buero": {"mail.read"}}, d.owner_of), Ledger(), today=lambda: __import__("datetime").date(2026, 12, 8))


def test_a_cut_text_is_never_shown_as_the_answer():
    chat = Cut(["length", "length"])
    ans = _mail_assistant(chat).ask(ANNA, "Fasse die Mail von Kunde zusammen.", {"mails": {"m1": "E-Mail von Kunde: Anfrage"}})
    assert chat.calls == 2 and ans.status == "fallback" and "Hier ist die Quelle selbst" in ans.text and ans.trace["verification"]["truncated"] is True  # twice cut: the source itself, not half an answer


def test_a_cut_first_attempt_is_retried_and_a_complete_second_one_is_shown():
    chat = Cut(["length", "stop"])
    ans = _mail_assistant(chat).ask(ANNA, "Fasse die Mail von Kunde zusammen.", {"mails": {"m1": "E-Mail von Kunde: Anfrage"}})
    assert chat.calls == 2 and ans.status == "written" and "15.12.2026" in ans.text


def test_memory_under_load_measures_the_documents_scenario_and_says_what_it_did_not_measure(tmp_path, monkeypatch):
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import memory_load as ml

    monkeypatch.delenv("VYVY_WHISPER", raising=False)
    r = ml.scenario_documents([], paragraphs=2000)
    assert r["status"] in ("ok", "partial") and r["units"] > 0 and r["peak_mb"] >= r["baseline_mb"] > 0 and r["delta_mb"] >= 0
    c = ml.combined(4000, 3500.0, {"documents": 120.0, "ocr": 300.0})
    assert c == {"server_peak_mb": 3500.0, "helpers_mb": {"documents": 120.0, "ocr": 300.0}, "total_mb": 3920.0, "budget_mb": 4000, "fits": True, "headroom_mb": 80.0}
    assert ml.combined(4000, 3800.0, {"ocr": 300.0})["fits"] is False
    out = tmp_path / "load.json"
    assert ml.main(["--out", str(out), "--budget-mb", "4000"]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["not_measured"] == ["audio", "ocr", "vision"] and "documents" in doc and "combined" in doc and doc["combined"]["helpers_mb"].keys() == {"documents"}
