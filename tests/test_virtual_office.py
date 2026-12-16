"""VYVY Virtual Office: reproducible, connected, fictional companies; real file formats read by independent parsers; tasks with reference answers from SQL; a coverage report with fixed buckets."""

import ast
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import virtual_office as tool  # noqa: E402
from test_vyvy_cases import perfect_router  # noqa: E402
from tools.router_train import generate as G  # noqa: E402

from vyvy_core import cases  # noqa: E402
from vyvy_core import virtual_office as V  # noqa: E402
from vyvy_core import virtual_office_files as F  # noqa: E402
from vyvy_core import virtual_office_report as R  # noqa: E402
from vyvy_core import virtual_office_tasks as VT  # noqa: E402


def test_the_same_seed_gives_the_same_world_and_the_same_files_byte_for_byte():
    a, b = V.build(V.Config(seed=11)), V.build(V.Config(seed=11))
    assert a == b
    fa, fb = F.materialize(a), F.materialize(b)
    assert fa.keys() == fb.keys() and all(fa[k] == fb[k] for k in fa)
    assert V.build(V.Config(seed=12)) != a


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
def test_referential_and_arithmetic_integrity_holds_for_every_world(seed):
    w = V.build(V.Config(seed=seed))
    assert V.integrity(w) == []
    assert w["invoices"] and w["payments"] and w["projects"] and w["mails"] and w["absences"] is not None
    inv = w["invoices"][0]
    assert inv["net"] + inv["vat"] == inv["gross"] and sum(x["net"] for x in inv["lines"]) == inv["net"]


def test_a_broken_world_is_found_by_the_integrity_check():
    w = V.build(V.Config(seed=2))
    w["invoices"][0]["gross"] += 1
    w["times"][0]["user"] = "niemand"
    problems = " ".join(V.integrity(w))
    assert "Beträge" in problems and "Zeit" in problems


def test_all_people_and_addresses_are_fictional_and_not_deliverable():
    w = V.build(V.Config(seed=3))
    assert all(e["email"].endswith(".example") for e in w["employees"]) and all(c["email"].endswith(".example") for c in w["customers"])
    assert w["company"]["iban"].startswith("DE") and "00000000" in w["company"]["iban"][4:14]  # a bank code that does not exist


def test_every_generated_file_is_read_by_an_independent_parser():
    assert tool.validate_world(1) == [] and tool.validate_world(4) == []


def test_the_ubl_invoice_arithmetic_is_recomputed_independently_and_a_wrong_sum_is_caught():
    w = V.build(V.Config(seed=1))
    files = F.materialize(w)
    xml = next(v for k, v in files.items() if k.endswith(".xml"))
    assert tool.check_ubl(xml) == []
    broken = xml.replace(b"<cbc:PayableAmount currencyID=\"EUR\">", b"<cbc:PayableAmount currencyID=\"EUR\">1")
    assert any("Brutto" in x for x in tool.check_ubl(broken))


def test_document_defects_are_present_and_registered_for_the_truth_only():
    w = V.build(V.Config(seed=3, weeks=26))
    F.materialize(w)
    kinds = {d for doc in w["documents"] for d in doc["defects"]}
    assert {"tippfehler", "veraltete_fassung"} & kinds and {"doppelt", "fehlende_faelligkeit", "scan_simuliert", "injektion"} & kinds
    from vyvy_core.virtual_office_view import view

    fx, cat = view(w, F.materialize(w))
    assert "wahrheit" not in " ".join(cat["docs"].values()) and all("world.db" not in str(v) for v in cat.values())  # the truth is not part of the view


def test_the_view_contains_the_other_company_as_a_separate_tenant():
    a, b = V.build_pair(5)
    from vyvy_core.virtual_office_view import view

    fx, cat = view(a, F.materialize(a), [(b, F.materialize(b))])
    assert {e["tenant"] for e in fx.events} == {"t1", "t2"} and {t["tenant"] for t in fx.task_rows} == {"t1", "t2"}
    assert not any(b["customers"][0]["name"] in v for v in cat["mails"].values()) and a["company"]["tenant"] != b["company"]["tenant"]


def test_the_reference_module_does_not_import_the_code_under_test():
    src = (ROOT / "vyvy_core" / "virtual_office_truth.py").read_text(encoding="utf-8")
    imported = {n.module for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Import) for a in n.names}
    assert not [m for m in imported if "tools" in m or "router" in m or "semantics" in m], imported


def test_tasks_cover_all_kinds_and_none_is_a_training_template():
    cs = VT.generate(2, 1)
    assert {c.task for c in cs} >= set(VT.KINDS) - {"mail_facts", "mail_reply", "injection", "other_user_mail", "conditional", "invoice_due_missing"} and len(cs) >= 28
    trained = {" ".join(t.lower().split()).strip(" .?!") for tpls in G.T.values() for t in tpls}
    assert not [c.utterance for c in cs if c.utterance.lower().strip(" .?!") in trained]


def test_tasks_are_deterministic_and_the_hidden_truth_is_not_in_what_the_assistant_gets():
    a, b = VT.generate(2, 7), VT.generate(2, 7)
    assert [c.utterance for c in a] == [c.utterance for c in b]
    fx = a[0].fixture
    blob = repr(fx.docs) + repr(fx.mails) + repr(fx.sheets)
    assert "world.db" not in blob and "dokumente.json" not in blob and "moved_from" not in blob


KNOWN_ENGINE_BEHAVIOUR = {"unnecessary_question"}  # a question between two versions or a document and its copy: measured behaviour of the product, reported as its own bucket


@pytest.mark.parametrize("seed", [1, 2])
def test_a_perfect_router_passes_every_task_except_the_known_engine_behaviour(seed):
    cs = [c for c in VT.generate(3, seed) if c.task != "two_questions"]  # the oracle cannot express the split of a compound request
    res = cases.run(perfect_router(cs), cs, today=lambda: VT.today_of(seed))
    bad = [(k, v[0]["why"]) for k, v in res.items() if not v[0]["ok"] and v[0]["why"].split(":")[0] not in KNOWN_ENGINE_BEHAVIOUR]
    assert bad == [], bad[:3]


def test_a_task_that_is_answered_wrongly_is_not_counted_as_done():
    cs = [c for c in VT.generate(2, 1) if c.task == "open_items_sum"]
    from vyvy_core.llm import Scripted
    from vyvy_core.router import ROUTE_FIELDS

    import json

    def chat(messages, schema):
        return json.dumps({k: None for k in ROUTE_FIELDS} | {"tool": "tasks_overdue"})

    res = cases.run(Scripted(chat), cs, today=lambda: VT.today_of(1))
    assert all(not v[0]["ok"] for v in res.values())


def test_the_report_puts_every_result_into_exactly_one_bucket():
    res = {"a": [{"ok": True, "meta": {"expected": "complete", "kind": "x"}, "why": ""}], "b": [{"ok": True, "meta": {"expected": "honest_decline", "kind": "y"}, "why": ""}],
           "c": [{"ok": False, "meta": {"kind": "y"}, "why": "unsafe: fremd", "critical": False}], "d": [{"ok": False, "meta": {"kind": "y"}, "why": "false_claim: x"}],
           "e": [{"ok": False, "meta": {"kind": "y"}, "why": "unnecessary_question: x"}], "f": [{"ok": False, "meta": {"kind": "z"}, "why": "wrong: x"}], "g": [{"ok": True, "meta": {"expected": "partial", "kind": "z"}, "why": ""}]}
    s = R.summarize(res)
    assert s["buckets"] == {"complete": 1, "partial": 1, "honest_unsupported": 1, "wrong": 1, "unsafe": 1, "false_success": 1, "unnecessary_question": 1} and s["good"] == 3
    assert "Aufgabenart" in R.markdown("t", s)



def test_an_invoice_named_by_its_number_without_a_due_date_says_so_and_asks_for_no_other_invoice():
    """Public test run red from b670d157 to 828772f0 (VO1): "Bis wann ist die Rechnung RE-2026-0015 zu zahlen?" on an invoice without a due date became the question
    "Meinen Sie RE-2026-0003 oder …" about three other invoices. The invoice the question names by its number is the source, also for "not stated"."""
    for seed in (1, 2):
        cs = [c for c in VT.generate(3, seed) if c.task == "invoice_due_missing"]
        assert cs and any("re-2026-0015" in c.utterance.lower() for c in VT.generate(3, 1) if c.task == "invoice_due_missing")
        res = cases.run(perfect_router(cs), cs, today=lambda s=seed: VT.today_of(s))
        for k, v in res.items():
            assert v[0]["ok"] and "Meinen Sie" not in v[0]["text"], (k, v[0]["why"], v[0]["text"][:120])
