"""The model watch reports new small open models by licence class and fit; it decides nothing."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_watch as mw  # noqa: E402

LIMITS = {"edge_file_gb": 3.6, "professional_file_gb": 6.5, "per_org": 5}


def test_licence_classes_follow_the_policy():
    assert mw.licence_class("apache-2.0") == "permitted" and mw.licence_class("mit") == "permitted"
    assert mw.licence_class("fair-noncommercial-research-license") == "excluded" and mw.licence_class("cc-by-nc-4.0") == "excluded" and mw.licence_class("other", "lfm1.0") == "conditional"
    assert mw.licence_class(None) == "unknown" and mw.licence_class("llama3.1") == "conditional"


def test_the_active_parameter_hint_and_the_class_fit_come_from_names_and_file_sizes():
    assert mw.active_hint("LFM2.5-8B-A1B-GGUF") == 1.0 and mw.active_hint("SmallThinker-4BA0.6B") is None and mw.active_hint("granite-4.0-h-tiny-GGUF") is None and mw.active_hint("Foo-30B-A3B-Instruct") == 3.0
    f = mw.fits({"a.gguf": 2.4, "b.gguf": 4.8}, LIMITS)
    assert f == {"smallest_file_gb": 2.4, "edge": True, "professional": True} and mw.fits({"x.gguf": 5.2}, LIMITS)["edge"] is False and mw.fits({}, LIMITS)["professional"] is False


def fake(url):
    if "/models?author=org1" in url:
        return [{"id": "org1/small-A1B-GGUF", "tags": ["gguf"], "lastModified": "2026-12-01", "downloads": 10}, {"id": "org1/nc-GGUF", "tags": ["gguf"], "lastModified": "2026-12-02"}, {"id": "org1/plain", "tags": [], "lastModified": "x"}, {"id": "org1/known-GGUF", "tags": ["gguf"], "lastModified": "2026-11-01"}]
    if url.endswith("/models/org1/small-A1B-GGUF"):
        return {"cardData": {"license": "apache-2.0"}, "gguf": {"architecture": "foo", "total": 6_000_000_000}}
    if url.endswith("/models/org1/nc-GGUF"):
        return {"cardData": {"license": "cc-by-nc-4.0"}, "gguf": {"architecture": "bar", "total": 3_000_000_000}}
    if url.endswith("/models/org1/known-GGUF"):
        return {"cardData": {"license": "mit"}, "gguf": {"architecture": "baz", "total": 4_000_000_000}}
    if "/tree/main" in url:
        return [{"path": "m-Q4_K_M.gguf", "size": 3_300_000_000}, {"path": "readme.md", "size": 10}]
    return None


def test_the_scan_marks_known_new_and_excluded_and_the_shortlist_keeps_only_what_deserves_a_look():
    w = mw.scan({"orgs": ["org1"], "limits": LIMITS}, {"org1/known-GGUF"}, {}, fake)
    assert set(w) == {"org1/small-A1B-GGUF", "org1/nc-GGUF", "org1/known-GGUF"}  # a repository without GGUF is not observed
    assert w["org1/known-GGUF"]["status"] == "bekannt (Modellpaket)" and w["org1/small-A1B-GGUF"]["status"] == "neu" and w["org1/small-A1B-GGUF"]["edge"] is True and w["org1/small-A1B-GGUF"]["active_b_hint_from_name"] == 1.0
    assert [r["repo"] for r in mw.shortlist(w)] == ["org1/small-A1B-GGUF"] and "org1/nc-GGUF" in mw.markdown(w) and "keine Entscheidung" not in mw.markdown(w)
    again = mw.scan({"orgs": ["org1"], "limits": LIMITS}, set(), w, lambda u: fake(u) if "/models?author" in u else (_ for _ in ()).throw(AssertionError("an unchanged repository is not read again")))
    assert set(again) == set(w)


def test_a_vision_projector_a_draft_head_or_a_shard_is_not_the_model_file():
    tree = [{"path": "mmproj-F16.gguf", "size": 600_000_000}, {"path": "m-draft.gguf", "size": 200_000_000}, {"path": "m-Q4_K_M-00001-of-00004.gguf", "size": 5_000_000_000}, {"path": "m-Q4_K_M.gguf", "size": 20_000_000_000}]
    assert mw.sizes_gb(tree) == {"m-Q4_K_M.gguf": 20.0} and mw.fits(mw.sizes_gb(tree), LIMITS)["professional"] is False


def fake_eu(url):
    if "/models?author=eu-org" in url:
        return [{"id": "eu-org/Apertus-Test-8B", "tags": ["safetensors"], "lastModified": "2026-12-05", "downloads": 3}]
    if url.endswith("/models/eu-org/Apertus-Test-8B"):
        return {"cardData": {"license": "apache-2.0", "language": ["de", "fr", "en"]}, "safetensors": {"total": 8_000_000_000}, "config": {"model_type": "apertus"}}
    return None


def test_european_organisations_are_followed_without_a_gguf_file_and_the_size_is_an_estimate_that_says_so():
    sources = {"orgs": [], "european_orgs": ["eu-org"], "european_hints": ["apertus"], "limits": LIMITS}
    out = mw.scan(sources, set(), {}, fetch=fake_eu)
    e = out["eu-org/Apertus-Test-8B"]
    assert e["european"] is True and e["source_format"] == "safetensors" and e["german_card"] is True and e["languages"] == ["de", "fr", "en"] and e["config_model_type"] == "apertus"
    assert e["smallest_file_gb"] == 4.5 and list(e["files_gb"]) == ["geschätzt (4,5 Bit je Gewicht)"]  # 8 Mrd. x 0,5625 GB: an estimate, labelled as such
    assert mw.scan({"orgs": ["eu-org"], "limits": LIMITS}, set(), {}, fetch=fake_eu) == {}  # an ordinary organisation without a GGUF file stays out, as before
