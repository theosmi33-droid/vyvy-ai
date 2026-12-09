import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import challenger_filter as cf  # noqa: E402
import eval_sources as es  # noqa: E402

CSV = '''rank,model,mean_rank_score,generative_type,open,commercial,merge,trained_from_scratch,parameters,vocabulary_size,context
7,"<a href='x'>Qwen/Qwen3.5-9B (val)</a>",1.97 ± 0.1,🤔,(✓),✓,✗,✓,9700000000,1,1
10,"<a href='x'>Qwen/Qwen3.5-4B (val)</a>",2.31 ± 0.3,🤔,(✓),✓,✗,✓,4700000000,1,1
11,"<a href='x'>mistralai/Ministral-3-8B-Instruct-2512 (val)</a>",2.50 ± 0.3,📝,(✓),✓,✗,✓,7400000000,1,1
16,"<a href='x'>google/gemma-4-E2B-it@4adf15 (val)</a>",3.03 ± 0.3,📝,(✓),✓,✗,✓,5100000000,1,1
30,"<a href='x'>closed/model (zero-shot)</a>",2.00 ± 0.3,📝,✗,✓,✗,✓,,1,1
31,"<a href='x'>some/NonCommercial-7B</a>",2.10 ± 0.3,📝,(✓),✗,✗,✓,7000000000,1,1
'''


def sig():
    return {"models": es.parse(CSV)}


def test_the_benchmark_rows_are_parsed_and_looked_up_by_repository_id_without_suffixes():
    s = sig()
    assert es.lookup(s, "Qwen/Qwen3.5-4B")["score"] == 2.31 and es.lookup(s, "google/gemma-4-E2B-it")["type"] == "📝" and es.lookup(s, "nobody/none") is None
    assert es.normal("Qwen/Qwen3.5-4B (val)") == "qwen/qwen3.5-4b" and es.normal("x/y#no-thinking") == "x/y" and es.normal("x/y@abc (zero-shot, val)") == "x/y"


def test_the_second_path_lists_open_commercial_small_models_near_or_above_the_champion_and_marks_their_kind():
    rows = cf.signal_candidates(sig(), {"google/gemma-4-E2B-it"}, 2.31)
    names = [r["model"] for r in rows]
    assert "Qwen/Qwen3.5-9B (val)" in names and "mistralai/Ministral-3-8B-Instruct-2512 (val)" in names
    assert not any("closed" in n or "NonCommercial" in n or "gemma" in n for n in names)  # closed weights, no commercial use and known packages stay out
    assert [r for r in rows if "9B" in r["model"]][0]["better_than_champion"] and "Denken" in [r for r in rows if "9B" in r["model"]][0]["note"]


def entry(**kw):
    return {"repo": "x/y-GGUF", "license": "apache-2.0", "license_class": "permitted", "architecture": "llama", "edge": True, "professional": True, "smallest_file_gb": 2.0, "status": "neu", **kw}


def test_every_gate_can_fail_and_a_failed_gate_archives_the_repository_whatever_the_score():
    s = {"score": 2.0, "type": "📝", "rank": "5"}
    ok = cf.gates(entry(), 2.31, s, True, {"safetensors": True, "custom": False})
    assert all(x["status"] == "ja" for x in ok.values()) and cf.verdict(ok, s, 2.31) == "kurzer Test"
    for kw, key in ((dict(license_class="excluded", license="cc-by-nc-4.0"), "licence"), (dict(edge=False, professional=False), "memory")):
        g = cf.gates(entry(**kw), 2.31, s, True, {"safetensors": True, "custom": False})
        assert g[key]["status"] == "nein" and cf.verdict(g, s, 2.31) == "archivieren"
    assert cf.verdict(cf.gates(entry(), 2.31, s, False, {"safetensors": True, "custom": False}), s, 2.31) == "archivieren"  # architecture not in the pinned runtime
    assert cf.verdict(cf.gates(entry(), 2.31, s, True, {"safetensors": False, "custom": False}), s, 2.31) == "archivieren"  # no unquantised original
    far = {"score": 3.4, "type": "📝", "rank": "20"}
    assert cf.verdict(cf.gates(entry(), 2.31, far, True, {"safetensors": True, "custom": False}), far, 2.31) == "archivieren"  # clearly worse in German than the champion


def test_without_any_signal_a_model_is_only_watched_unless_the_card_names_german():
    g = cf.gates(entry(), 2.31, None, True, {"safetensors": True, "custom": False})
    assert cf.verdict(g, None, 2.31) == "beobachten" and g["dach"]["status"] == "offen"
    g2 = cf.gates(entry(german_card=True), 2.31, None, True, {"safetensors": True, "custom": False})
    assert cf.verdict(g2, None, 2.31) == "kurzer Test"
    own = cf.gates(entry(), 2.31, None, True, {"safetensors": True, "custom": True})  # custom model code: the original is modifiable only in part
    assert own["modifiable"]["status"] == "offen"


def test_a_european_entry_gets_a_documentation_gate_that_is_open_for_what_only_a_person_can_check_and_never_fails():
    e = {"repo": "eu-org/x", "license": "apache-2.0", "license_class": "permitted", "architecture": None, "edge": True, "professional": True, "smallest_file_gb": 4.5, "european": True, "languages": ["de", "en"], "german_card": True}
    g = cf.gates(e, 2.31, None, None, None)
    assert g["eu_dokumentation"]["status"] == "ja" and "Art. 53" in g["eu_dokumentation"]["why"] and "Fachprüfung" in g["eu_dokumentation"]["why"]
    g2 = cf.gates({**e, "languages": [], "license_class": "conditional"}, 2.31, None, None, None)
    assert g2["eu_dokumentation"]["status"] == "offen" and cf.verdict(g2, None, 2.31) != "archivieren"
    assert "eu_dokumentation" not in cf.gates({k: v for k, v in e.items() if k not in ("european", "languages")}, 2.31, None, None, None)
