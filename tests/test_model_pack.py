"""The engine knows a model only through its pack; stage 1 of the qualification is the same battery for every candidate."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_qualify as mq  # noqa: E402
from vyvy_core import llm, model_pack  # noqa: E402


def test_the_packs_are_valid_and_the_reference_is_the_one_the_engine_was_built_on():
    packs = model_pack.load()
    assert model_pack.validate(packs) == []
    ref = [p for p in packs.values() if p.status == "reference"][0]
    assert ref.id == "qwen3.5-4b" and ref.template_kwargs == {"enable_thinking": False}
    assert {"granite-4.0-h-tiny", "ling-3.0-tiny", "olala-v1.0-mini-7a1b", "smallthinker-4b-a0.6b"} <= set(packs)


def test_which_candidate_has_an_official_file_for_which_class():
    packs = model_pack.load()
    assert packs["granite-4.0-h-tiny"].fits_class("edge-4gb") and packs["granite-4.0-h-tiny"].file_for("edge-4gb") == "granite-4.0-h-tiny-Q3_K_M.gguf"
    assert not packs["ling-3.0-tiny"].fits_class("edge-4gb") and not packs["olala-v1.0-mini-7a1b"].fits_class("edge-4gb")  # the smallest official files are larger than the Edge class
    assert packs["smallthinker-4b-a0.6b"].file_for("edge-4gb") == "SmallThinker-4B-A0.6B-Instruct.Q4_0.gguf"  # the maker's own GGUF repository exists (an earlier statement that it did not was wrong)
    assert packs["mobilemoe"].status == "excluded" and "Noncommercial" in packs["mobilemoe"].license and not packs["mobilemoe"].files  # a licence that forbids commercial use is no candidate
    assert packs["granite-3.1-3b-a800m"].fits_class("edge-4gb") and packs["lfm2.5-8b-a1b"].fits_class("professional-8gb") and not packs["lfm2.5-8b-a1b"].fits_class("edge-4gb")


def test_the_client_takes_the_chat_template_parameters_from_the_pack(monkeypatch):
    seen = []

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}], "usage": {}}).encode()

    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda req, timeout=0: seen.append(json.loads(req.data)) or R())
    packs = model_pack.load()
    llm.LlamaServer.for_pack(packs["granite-4.0-h-tiny"]).complete([{"role": "user", "content": "x"}])
    llm.LlamaServer().complete([{"role": "user", "content": "x"}])
    assert seen[0]["chat_template_kwargs"] == {} and seen[1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_the_battery_scores_answers_and_names_loops_cuts_and_non_german():
    good = ["28", "Donnerstag", "297,50 €", "Rechnungen", "Bitte rufen Sie mich zurück, ich bitte um Rückruf.", "zum Beispiel", "Herren", "Bern", "Angebot, Mahnung, Zahlung", "Rechnung", "03.03.2027", "Ja"]
    tm = {"prompt_n": 20, "prompt_ms": 800.0, "predicted_n": 10, "predicted_ms": 1000.0}
    r = mq.evaluate([{"text": t, "finish": "stop", "timings": tm} for t in good])
    assert r["answers"][0] == "28" and r["empty"] == 0 and r["reasoning_answers"] == 0
    assert r["german_passed"] == 12 and r["loops"] == 0 and r["cut_off"] == 0 and r["generation_tps"] == 10.0 and r["prefill_tps"] == 25.0
    bad = mq.evaluate([{"text": "the answer is twenty eight and the answer is twenty eight and the answer is twenty eight and the answer is twenty eight", "finish": "length", "timings": {}}] * 12)
    assert bad["german_passed"] == 0 and bad["loops"] == 12 and bad["cut_off"] == 12 and bad["german_language_share"] == 0.0
    assert mq.is_german("Ja") and mq.is_german("Bitte rufen Sie mich morgen zurück, das ist für uns wichtig.") and not mq.is_german("Please call me back tomorrow, this is important for us.")


def test_the_plan_lists_every_candidate_with_checked_values_and_refuses_a_class_without_an_official_file():
    packs = model_pack.load()
    rows = mq.plan([{"pack": "qwen3.5-4b", "profile": "edge-4gb"}, {"pack": "granite-4.0-h-tiny", "profile": "professional-8gb"}], packs)
    assert [r["name"] for r in rows] == ["qwen3.5-4b-edge-4gb", "granite-4.0-h-tiny-professional-8gb"] and rows[1]["file"] == "granite-4.0-h-tiny-Q4_K_M.gguf"
    import pytest

    with pytest.raises(ValueError):
        mq.plan([{"pack": "ling-3.0-tiny", "profile": "edge-4gb"}], packs)
    with pytest.raises(ValueError):
        mq.plan([{"pack": "x", "profile": "edge-4gb"}], {"x": model_pack.ModelPack("x", "f", "candidate", "a", 1, 1, "MIT", "r", {"edge-4gb": "a;rm"}, {"repo": "r", "commit": "c"})})


def test_the_report_row_is_built_from_the_files_of_one_candidate(tmp_path):
    item = {"name": "granite-edge", "pack": "granite-4.0-h-tiny", "profile": "edge-4gb"}
    (tmp_path / "qualify-granite-edge.json").write_text(json.dumps({"german_passed": 10, "german_of": 12, "german_language_share": 1.0, "loops": 0, "generation_tps": 24.1, "prefill_tps": 60.0, "ttft_s_mean": 0.8}), encoding="utf-8")
    (tmp_path / "cases-granite-edge.json").write_text(json.dumps({"A01-000": [{"ok": True, "critical": False, "turns": [{"ok": True}]}], "A01-001": [{"ok": False, "critical": False, "turns": [{"ok": False}]}]}), encoding="utf-8")
    (tmp_path / "telemetry-granite-edge.json").write_text(json.dumps({"peak_rss_gb": [3.4], "load_seconds": [6.1]}), encoding="utf-8")
    r = mq.collect_row(tmp_path, item)
    assert r["german"] == "10/12" and r["cases"] == "1/2" and r["rss_mb"] == 3400 and r["load_s"] == 6.1 and "| granite-4.0-h-tiny | edge-4gb | 10/12 |" in mq.table([r])


def test_every_pack_starts_its_server_with_the_slot_actions_the_cache_isolation_needs():
    packs = model_pack.load()
    for p in packs.values():
        for prof in p.files:
            assert "--slot-save-path" in p.flags_for(prof), (p.id, prof)  # without it the erase of the prompt cache is answered with HTTP 501
    f = packs["qwen3.5-4b"].flags_for("edge-4gb")
    assert f.count("--slot-save-path") == 1 and f.count("--reasoning off") == 1 and all(p.flags_for(prof).count("--reasoning off") == 1 for p in packs.values() for prof in p.files)  # no model thinks in the product


def test_a_server_without_slot_actions_is_reported_with_its_reason_and_not_as_isolated(monkeypatch):
    import urllib.error

    from vyvy_core import llm

    def refuse(req, timeout=0):
        raise urllib.error.HTTPError("http://x/slots", 501, "Not Implemented", {}, None)

    monkeypatch.setattr(llm.urllib.request, "urlopen", refuse)
    c = llm.LlamaServer("http://127.0.0.1:1")
    assert c.reset_cache() is False and "501" in c.reset_error and "--slot-save-path" in c.reset_error

def test_an_own_file_is_a_labelled_candidate_with_a_fixed_hash_and_never_replaces_the_official_one():
    import pytest

    packs = model_pack.load()
    own = {"run": "48203573862", "artifact": "vyvy-quant-files", "file": "q40-ple-q3.gguf", "sha256": "a" * 64}
    rows = mq.plan([{"pack": "gemma-4-e2b-qat", "profile": "edge-4gb"}, {"pack": "gemma-4-e2b-qat", "profile": "edge-4gb", "label": "q40-ple-q3", "own": own}], packs)
    assert [r["name"] for r in rows] == ["gemma-4-e2b-qat-edge-4gb", "gemma-4-e2b-qat-q40-ple-q3-edge-4gb"] and rows[0]["own"] == "-"
    assert rows[1]["own"] == "48203573862:vyvy-quant-files:q40-ple-q3.gguf:" + "a" * 64 and rows[1]["flags"] == rows[0]["flags"]
    for bad in ({**own, "sha256": "zz"}, {**own, "file": "../x.gguf"}, {**own, "run": "abc"}, {k: v for k, v in own.items() if k != "sha256"}):
        with pytest.raises(ValueError):
            mq.plan([{"pack": "gemma-4-e2b-qat", "profile": "edge-4gb", "label": "q40-ple-q3", "own": bad}], packs)
    with pytest.raises(ValueError):  # without a label the own file would be taken for the maker's file
        mq.plan([{"pack": "gemma-4-e2b-qat", "profile": "edge-4gb", "own": own}], packs)
    with pytest.raises(ValueError):  # a label alone names nothing
        mq.plan([{"pack": "gemma-4-e2b-qat", "profile": "edge-4gb", "label": "q40-ple-q3"}], packs)


def test_the_early_abort_stops_a_candidate_on_a_basic_violation_and_never_on_a_missing_value():
    assert mq.early_abort({"generation_tps": 4.2}, 6100.0, 5.0, 8000.0) == "Erzeugung 4.2 t/s unter der Untergrenze 5 t/s"
    assert "Speicherspitze 8300 MB über der Grenze 8000 MB" in mq.early_abort({"generation_tps": 9.0}, 8300.0, 5.0, 8000.0)
    assert mq.early_abort({"generation_tps": 9.0}, 6100.0, 5.0, 8000.0) == ""
    assert mq.early_abort({}, None, 5.0, 8000.0) == "" and mq.early_abort({"generation_tps": 1.0}, 99999.0, 0.0, 0.0) == ""  # off or unknown: no abort
    both = mq.early_abort({"generation_tps": 2.0}, 9000.0, 5.0, 8000.0)
    assert "t/s" in both and "MB" in both
