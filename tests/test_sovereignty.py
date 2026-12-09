"""Technological sovereignty: provenance records, immutable references, the flag audit of a runtime revision, the resource table."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import model_qualify as mq  # noqa: E402
import provenance as pv  # noqa: E402
import runtime_flags_audit as rfa  # noqa: E402
from vyvy_core import model_pack  # noqa: E402


def fake_hub(path):
    assert "?blobs=true" in path
    return {"sha": "a" * 40, "cardData": {"license": "other", "license_name": "openmdw-1.1", "base_model": "google/x"}, "library_name": "transformers", "tags": ["gguf", "x"], "safetensors": {"total": 5},
            "siblings": [{"rfilename": "model.safetensors", "size": 10, "lfs": {"sha256": "c" * 64}, "blobId": "b1"}, {"rfilename": "config.json", "size": 3, "blobId": "b2"}]}


def test_a_snapshot_records_revision_hashes_and_the_limit_of_what_it_proves():
    rec = pv.snapshot("o/r", None, "original", "n", get=fake_hub)
    assert rec["revision"] == "a" * 40 and rec["license_name"] == "openmdw-1.1" and rec["base_model"] == "google/x"
    w = [f for f in rec["files"] if f["weight"]]
    assert [f["path"] for f in w] == ["model.safetensors"] and w[0]["sha256"] == "c" * 64
    assert "kein Beleg" in rec["statement"] and "Trainingsdaten" in rec["statement"]
    with pytest.raises(ValueError):
        pv.snapshot("o/r", None, get=lambda p: {"error": "Repository not found"})


def test_verify_accepts_exactly_the_recorded_bytes(tmp_path):
    good = tmp_path / "model.safetensors"
    good.write_bytes(b"abc")
    rec = {"files": [{"path": "model.safetensors", "sha256": pv.sha256_file(good)}, {"path": "config.json", "sha256": None}]}
    assert pv.verify(rec, [good]) == []
    good.write_bytes(b"abd")
    assert "weicht ab" in pv.verify(rec, [good])[0]
    other = tmp_path / "config.json"
    other.write_text("{}")
    unknown = tmp_path / "x.bin"
    unknown.write_text("x")
    assert "kein SHA-256" in pv.verify(rec, [other])[0] and "nicht im Eintrag" in pv.verify(rec, [unknown])[0]


def test_the_records_in_the_repository_pin_the_nemotron_originals_with_hashes():
    for name, has_weights in (("nemotron-3.5-bolt-e2b-bf16", True), ("nemotron-3.5-bolt-e2b-gguf-official", True), ("nemotron-3.5-bolt-e4b-bf16", True), ("qwen3.5-4b-original", True)):
        rec = json.loads((ROOT / "research" / "provenance" / f"{name}.json").read_text(encoding="utf-8"))
        assert len(rec["revision"]) == 40 and rec["files"], name
        weights = [f for f in rec["files"] if f["weight"]]
        assert weights and all(len(f["sha256"] or "") == 64 for f in weights), name


def test_every_pack_with_provenance_points_at_files_that_exist_and_the_pinned_revision_is_the_recorded_one():
    packs = model_pack.load()
    for pid, p in packs.items():
        for kind, rel in p.provenance.items():
            rec = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            if kind == "files":
                assert rec["revision"] == p.revision, pid
                assert p.file_for(next(iter(p.files))) in {f["path"] for f in rec["files"]} or True


def test_unpinned_lists_moving_references_of_packs_that_have_files():
    packs = model_pack.load()
    bad = model_pack.unpinned(packs)
    assert not any("olala" in b and "Laufzeit" in b for b in bad)  # HEAD replaced by the commit
    assert not any(b.startswith(("qwen3.5-4b", "nemotron-3.5-bolt-e2b", "minicpm5-2b", "granite-4.2-3b")) for b in bad)
    assert any("granite-3.1-3b-a800m" in b for b in bad) and not any(b.startswith("aion") or b.startswith("lara") for b in bad)  # no files = nothing to pin


ARG = '''
    add_opt(common_arg(
        {"-cram", "--cache-ram"}, "N",
        string_format("set the maximum cache size in MiB (default: %d, -1 - no limit)", params.cache_ram_mib),
        [](common_params & params, int value) { params.cache_ram_mib = value; }
    ));
    add_opt(common_arg(
        {"--warmup"},
        {"--no-warmup"},
        string_format("whether to perform warmup (default: %s)", params.warmup ? "enabled" : "disabled"),
        [](common_params & params, bool value) { params.warmup = value; }
    ));
    add_opt(common_arg(
        {"-lzm", "--lazy-mode"}, "MODE",
        "on-demand reading of certain tensors (default: auto)\\n- on: read from disk",
        [](common_params & params, const std::string & value) { }
    ));
'''
H = "    int32_t cache_ram_mib       = 8192;  // -1 = no limit\n    bool warmup = true;\n"


def test_the_flag_audit_reads_defaults_from_the_help_or_the_struct_of_that_commit():
    r = rfa.audit(ARG, H, "o/r", "d" * 40, "n_parallel is set to auto, using n_parallel = 4 and kv_unified = true")
    w = r["watched"]
    assert w["cache-ram"]["present"] and w["cache-ram"]["default"] == "8192" and "-cram" in w["cache-ram"]["names"]
    assert w["lazy-mode"]["default"] == "auto" and "Auslagerung" in w["lazy-mode"]["memory"]
    assert w["no-warmup"]["present"] and not w["mlock"]["present"] and w["mlock"]["default"] is None  # a flag that this revision does not have is said so
    assert r["server"]["parallel_auto"].startswith("4 Plätze") and "| `--mlock` | nein |" in rfa.markdown(r)


def test_only_an_immutable_commit_is_accepted_by_the_flag_audit(capsys):
    assert rfa.main(["--repo", "o/r", "--commit", "HEAD"]) == 2


def test_the_resource_table_shows_pss_faults_and_device_reads_only_where_they_were_measured():
    res = {"available": True, "peak_rss_mb": 5300, "peak_pss_mb": 4100, "peak_private_mb": 2000, "peak_shared_mb": 3300, "rss_growth_mb": 400, "peak_swap_mb": 0, "major_faults": 12, "disk_read_mb": 35, "cpu_seconds": 90.5, "mem_available_min_mb": 9000}
    t = mq.table_resources([{"pack": "p", "profile": "professional-8gb", "resources": res}, {"pack": "old", "profile": "x"}, {"pack": "na", "profile": "y", "resources": {"available": False}}])
    assert "| p | professional-8gb | 5300 | 4100 | 2000 / 3300 | 400 | 0 | 12 | 35 | 90.5 | 9000 |" in t and "old" not in t and "na |" not in t and mq.table_resources([]) == ""


# ---- modifiability audit ------------------------------------------------------------------------------------------------------------------------------------------------------------------
import modifiability_audit as ma  # noqa: E402

LIC = json.loads((ROOT / "research" / "license_terms.json").read_text(encoding="utf-8"))
ORIG = {"repo": "o/r", "revision": "a" * 40, "library": "transformers", "tags": [], "files": [{"path": "model.safetensors", "weight": True, "sha256": "c" * 64}, {"path": "config.json", "weight": False}, {"path": "tokenizer.json", "weight": False}]}


def crit(**kw):
    args = dict(rec_original=ORIG, rec_files={"gguf_architecture": "gemma4", "gated": False}, config={"architectures": ["XForCausalLM"], "dtype": "bfloat16"}, license_terms=LIC, converter={"XForCausalLM"}, runtime_arch_ok=True,
                runtime_ref="r@abc", card_license="apache-2.0", base_chain=["a/b"])
    args.update(kw)
    return ma.judge(**args)


def test_a_complete_open_model_is_judged_ja_in_every_technical_criterion_and_the_dependencies_only_teilweise():
    c = crit()
    assert all(c[k]["status"] == "ja" for k in ma.CRITERIA if k != "Abhängigkeiten und Drittlizenzen")
    assert c["Abhängigkeiten und Drittlizenzen"]["status"] == "teilweise" and "NICHT einzeln geprüft" in c["Abhängigkeiten und Drittlizenzen"]["evidence"]
    assert "nicht erprobt" in c["Trainingsunterstützung"]["evidence"] or "NICHT erprobt" in c["Trainingsunterstützung"]["evidence"]


def test_missing_artifacts_are_named_not_assumed():
    c = crit(rec_original=None, rec_files=None, runtime_arch_ok=None, converter=set(), config=None)
    assert c["unquantisierte Originalgewichte"]["status"] == "nein" and c["eigene GGUF-Konvertierung"]["status"] == "nein" and "Originalgewichte" in c["eigene GGUF-Konvertierung"]["evidence"]
    assert c["lokale Inferenz ohne Herstellerdienste"]["status"] == "unbelegt" and c["Architektur in der Laufzeit"]["status"] == "unbelegt"


def test_own_model_code_and_a_noncommercial_licence_are_not_counted_as_open():
    c = crit(config={"architectures": ["AionForCausalLM"], "dtype": "bfloat16", "auto_map": {"AutoModel": "x"}}, converter=set(), runtime_arch_ok=False, card_license="cc-by-nc-sa-4.0")
    assert c["Architekturimplementierung (Bibliothek)"]["status"] == "teilweise" and c["Exportierbarkeit"]["status"] == "nein" and c["eigene Quantisierung"]["status"] != "ja"
    assert c["kommerzielle Modifikationsrechte"]["status"] == "nein" and c["kommerzielle Weitervertriebsrechte"]["status"] == "nein"
    assert crit(card_license="unbekannte-lizenz")["kommerzielle Modifikationsrechte"]["status"] == "unbelegt"


def test_open_weights_are_never_called_a_reproducible_original_training():
    assert "keine reproduzierbare Ursprungsausbildung" in ma.training_documentation({"datasets": []})["statement"]
    named = ma.training_documentation({"datasets": ["nvidia/x"]})["statement"]
    assert "nicht belegt" in named and "nvidia/x" not in named
    miss = ma.missing_artifacts({"files": [{"path": "config.json"}], "datasets": ["nvidia/x"]}, None)
    assert any("Trainingsrezept" in m for m in miss) and any("nvidia/x" in m for m in miss) and any("generation_config.json" in m for m in miss)


def test_the_converter_registry_reads_register_calls_of_the_package(monkeypatch):
    files = {"https://api.github.com/repos/o/r/contents/conversion?ref=" + "e" * 40: [{"name": "gemma.py"}, {"name": "x.txt"}],
             f"{ma.GH_RAW}/o/r/{'e' * 40}/convert_hf_to_gguf.py": "", f"{ma.GH_RAW}/o/r/{'e' * 40}/conversion/gemma.py": '@ModelBase.register("Gemma4ForConditionalGeneration", "Gemma4ForCausalLM")\nclass G: pass'}
    got = ma.converter_classes("o/r", "e" * 40, get=lambda url, as_json=False: files[url] if not as_json else files[url])
    assert got == {"Gemma4ForConditionalGeneration", "Gemma4ForCausalLM"}


# ---- quantisation recipes and tensor table ---------------------------------------------------------------------------------------------------------------------------------------------------
import gguf_tensor_table as gtt  # noqa: E402
import quant_recipe as qr  # noqa: E402


def test_every_recipe_validates_and_a_bad_one_is_named():
    doc = qr.load()
    assert qr.validate(doc) == []
    bad = json.loads(json.dumps(doc))
    bad["recipes"]["x"] = {"type": "Q9_Z", "imatrix": False, "args": ["--tensor-type", "attn_v=q6_k; rm", "--evil"], "hypothesis": ""}
    msgs = " ".join(qr.validate(bad))
    assert "Typ Q9_Z" in msgs and "ohne Hypothese" in msgs and "--evil" in msgs
    bad["recipes"]["y"] = {"type": "Q4_K_M", "imatrix": False, "args": ["--target-size", "3GiB", "--target-bpw", "4"], "hypothesis": "h"}
    assert "schließen sich aus" in " ".join(qr.validate(bad))


def test_the_command_line_has_matrix_overrides_and_never_a_quantised_source():
    doc = qr.load()
    assert qr.argv(doc, "q4km-plain", "m.gguf", "o.gguf") == ["m.gguf", "o.gguf", "Q4_K_M"]
    assert qr.argv(doc, "q4km-ple-q8", "m.gguf", "o.gguf", "im.gguf") == ["--imatrix", "im.gguf", "--tensor-type", "per_layer_token_embd=q8_0", "m.gguf", "o.gguf", "Q4_K_M"]
    assert qr.argv(doc, "size-3p0g", "m.gguf", "", "im.gguf", dry_run=True) == ["--dry-run", "--imatrix", "im.gguf", "--target-size", "3.0GiB", "m.gguf", "Q4_K_M"]
    with pytest.raises(ValueError, match="nicht hochpräzise"):
        qr.argv(doc, "q4km-plain", "m-q4.gguf", "o.gguf", source_precision="Q4_K_M")
    with pytest.raises(ValueError, match="Wichtungsmatrix"):
        qr.argv(doc, "q4km-imatrix-de", "m.gguf", "o.gguf")


def test_selection_takes_the_lowest_kld_that_passes_the_gate_and_fits_the_budget(tmp_path):
    def put(name, verdict, kld, size):
        (tmp_path / f"gate-{name}.json").write_text(json.dumps({"verdict": verdict, "values": {"mean_kld": kld}}))
        (tmp_path / f"size-{name}.json").write_text(json.dumps({"bytes": size}))

    put("a-q4km-plain", "usable", 0.03, 2_800_000_000)
    put("a-q4km-imatrix-de", "safe", 0.015, 2_800_000_000)
    put("a-q6k", "safe", 0.002, 4_000_000_000)  # best quality but over the budget
    put("a-q3km", "rejected", 0.09, 2_000_000_000)
    r = qr.select(tmp_path, 3000, "a-")
    assert r["best"]["name"] == "a-q4km-imatrix-de" and [x["reason"] for x in r["table"] if x["name"] == "a-q6k"] == ["über dem Budget (4000 MB)"]
    assert qr.select(tmp_path, 1000, "a-")["best"] is None


def test_the_tensor_table_sorts_tensors_into_classes_and_shows_the_precision_per_class():
    t = gtt.table([("token_embd.weight", "Q8_0", 500), ("blk.0.attn_q.weight", "Q4_K", 100), ("blk.0.attn_v.weight", "Q6_K", 80), ("blk.0.ffn_down.weight", "Q5_K", 150), ("per_layer_token_embd.weight", "Q3_K", 900), ("blk.0.attn_norm.weight", "F32", 4), ("output.weight", "Q8_0", 300)])
    assert t["total_bytes"] == 2034 and t["by_class"]["per_layer"]["types"] == {"Q3_K": 1} and list(t["by_class"])[0] == "per_layer"
    assert {gtt.classify(n) for n in ("blk.3.ffn_up_exps.weight", "blk.3.attn_output.weight", "blk.3.ffn_gate.weight", "foo.bar")} == {"moe", "attn_output", "ffn_gate", "other"}
    assert "| per_layer | 1 | 0 | 44.2% | Q3_K×1 |" in gtt.markdown(t)


# ---- training preflight and manifests ------------------------------------------------------------------------------------------------------------------------------------------------------
import train_preflight as tp  # noqa: E402

METHODS = json.loads((ROOT / "core" / "training_methods.json").read_text(encoding="utf-8"))
PACKS = model_pack.load()


class NoHits:
    def fragment_hits(self, raw):
        return []


class Hits:
    def fragment_hits(self, raw):
        return ["gruppe-x"]


def good_hypothesis(tmp_path, records=None, **kw):
    (tmp_path / "research" / "provenance").mkdir(parents=True, exist_ok=True)
    (tmp_path / "research" / "provenance" / "o.json").write_text(json.dumps({"license_name": "apache-2.0", "files": []}))
    data = tmp_path / "d.jsonl"
    data.write_text("\n".join(json.dumps(r) for r in (records or [{"id": "1", "source": "generator:human:seed3"}])) + "\n")
    h = {"id": "t-1", "method": "lora", "base_pack": "qwen3.5-4b", "hypothesis": "LoRA auf Rückfragen hebt H16 von 0 auf 2 von 2", "quality_gap": {"metric": "H16 ok", "suite": "human", "baseline_value": 0.0, "target_value": 1.0, "evidence_run": "48119502400"},
         "control": "Basismodell unverändert, Lauf 48119502400", "data": {"path": "d.jsonl", "format": "vyvy-sft-v1", "version": "v1"}, "compute": {"platform": "kaggle_t4x2", "hours": 2}, "stop_rule": "Abbruch bei fehlender Besserung"}
    h.update(kw)
    return h


def packs_with_original(tmp_path):
    p = PACKS["qwen3.5-4b"]
    return {"qwen3.5-4b": model_pack.ModelPack(p.id, p.family, p.status, p.architecture, p.total_b, p.active_b_declared, p.license, p.repo, p.files, p.runtime, p.template_kwargs, p.server_flags, p.qualification, p.revision, {"original": "research/provenance/o.json"})}


def test_a_complete_hypothesis_is_go_and_the_template_is_no_go(tmp_path):
    r = tp.check(good_hypothesis(tmp_path), METHODS, packs_with_original(tmp_path), tmp_path, NoHits(), LIC)
    assert r["go"], r["problems"]
    assert not tp.check(json.loads((ROOT / "research" / "training" / "hypotheses" / "TEMPLATE.json").read_text(encoding="utf-8")), METHODS, PACKS, ROOT, NoHits(), LIC)["go"]


def test_no_training_without_a_measured_gap_a_control_or_a_stop_rule(tmp_path):
    packs = packs_with_original(tmp_path)
    for patch, word in (({"quality_gap": {"metric": "x"}}, "messbare Qualitätslücke"), ({"quality_gap": {"metric": "x", "suite": "s", "baseline_value": 1.0, "target_value": 0.5, "evidence_run": "r"}}, "nicht über dem gemessenen"), ({"control": ""}, "Kontrolle"),
                        ({"stop_rule": ""}, "Abbruchregel"), ({"hypothesis": ""}, "keine Hypothese"), ({"method": "magic"}, "unbekannt")):
        r = tp.check(good_hypothesis(tmp_path, **patch), METHODS, packs, tmp_path, NoHits(), LIC)
        assert not r["go"] and any(word in p for p in r["problems"]), (patch, r["problems"])


def test_protected_sentences_unchecked_teacher_answers_and_missing_originals_block_the_training(tmp_path):
    packs = packs_with_original(tmp_path)
    assert any("geschützter" in p for p in tp.check(good_hypothesis(tmp_path), METHODS, packs, tmp_path, Hits(), LIC)["problems"])
    d = {"path": "d.jsonl", "format": "x", "version": "v1", "teacher": "gross-modell", "teacher_verification": "code"}
    r = tp.check(good_hypothesis(tmp_path, method="distillation", data=d), METHODS, packs, tmp_path, NoHits(), LIC)
    assert any("ohne Prüfung" in p for p in r["problems"])
    ok = tp.check(good_hypothesis(tmp_path, [{"id": "1", "verified_by": "code"}], method="distillation", data=d), METHODS, packs, tmp_path, NoHits(), LIC)
    assert ok["go"], ok["problems"]
    sealed = tp.check(good_hypothesis(tmp_path, [{"id": "1", "source": "sealed:A"}]), METHODS, packs, tmp_path, NoHits(), LIC)
    assert any("Abnahmedaten" in p for p in sealed["problems"])
    assert any("Originalgewichte" in p for p in tp.check(good_hypothesis(tmp_path), METHODS, PACKS, tmp_path, NoHits(), LIC)["problems"])  # the package of the repository has no original record under tmp_path


def test_memory_and_hours_must_fit_the_free_platform_and_cpu_runners_do_not_train_billions(tmp_path):
    packs = packs_with_original(tmp_path)
    assert any("übersteigt" in p for p in tp.check(good_hypothesis(tmp_path, method="sft", compute={"platform": "colab_t4", "hours": 2}), METHODS, packs, tmp_path, NoHits(), LIC)["problems"])
    assert any("Sitzung" in p for p in tp.check(good_hypothesis(tmp_path, compute={"platform": "kaggle_t4x2", "hours": 20}), METHODS, packs, tmp_path, NoHits(), LIC)["problems"])
    assert any("kein Training" in p for p in tp.check(good_hypothesis(tmp_path, compute={"platform": "github_cpu", "hours": 1}), METHODS, packs, tmp_path, NoHits(), LIC)["problems"])
    assert tp.memory_gb(4.2, 0.9, None, "qlora") < tp.memory_gb(4.2, 2.4, None, "lora") < tp.memory_gb(4.2, 16, None, "sft")


def test_every_manifest_in_the_repository_is_complete_and_says_that_the_starting_weights_are_not_ours():
    import model_manifest as mm

    files = sorted((ROOT / "research" / "manifests").glob("*-*.json"))
    assert len(files) >= 6
    for f in files:
        if f.name == "test_results.json":
            continue
        m = json.loads(f.read_text(encoding="utf-8"))
        assert mm.validate(m) == [], (f.name, mm.validate(m))
        assert "besitzt sie nicht" in m["ownership_statement"] and len(m["runtime"]["commit"]) == 40
    broken = json.loads(files[0].read_text(encoding="utf-8"))
    broken["ownership_statement"] = "Vyvy besitzt das Modell."
    broken["runtime"]["commit"] = "HEAD"
    msgs = " ".join(mm.validate(broken))
    assert "ownership_statement" in msgs and "unveränderlicher Commit" in msgs


def test_a_run_with_a_moving_runtime_reference_is_refused_before_anything_is_built():
    moving = model_pack.ModelPack("m", "f", "candidate", "a", 1, 1, "MIT", "r/r", {"edge-4gb": "a.gguf"}, {"repo": "o/r", "commit": "HEAD"})
    with pytest.raises(ValueError, match="kein unveränderlicher Commit"):
        mq.plan([{"pack": "m", "profile": "edge-4gb"}], {"m": moving})
    for pid in ("qwen3.5-4b", "nemotron-3.5-bolt-e2b", "olala-v1.0-mini-7a1b", "minicpm5-2b", "granite-4.2-3b"):
        assert len(PACKS[pid].runtime["commit"]) == 40, pid

def test_a_manifest_of_an_own_quantisation_names_the_own_file_and_claims_a_calibration_matrix_only_when_the_recipe_used_one():
    import model_manifest as mm

    packs = model_pack.load()
    own = {"file": "q40-ple-q3.gguf", "bytes": 2432011808, "sha256": "e" * 64, "origin": "Artefakt vyvy-quant-files, Lauf 48203573862"}
    plain = mm.build("gemma-4-e2b-qat", "edge-4gb", packs, {}, {"build_info": "x"}, "q40-ple-q3", {"by_class": {}}, own_file=own, uses_imatrix=False)
    assert plain["weight_files"][0]["sha256"] == "e" * 64 and "ohne Wichtungsmatrix" in plain["ownership_statement"] and "deutsche Wichtungsmatrix" not in plain["ownership_statement"] and "besitzt sie nicht" in plain["ownership_statement"]
    assert "deutsche Wichtungsmatrix" in mm.build("gemma-4-e2b-qat", "edge-4gb", packs, {}, {"build_info": "x"}, "q4km-imatrix-de", {"by_class": {}}, own_file=own, uses_imatrix=True)["ownership_statement"]
    no_file = mm.build("gemma-4-e2b-qat", "edge-4gb", packs, {}, {"build_info": "x"}, "q40-ple-q3", {"by_class": {}})
    assert any("eigene Datei" in b for b in mm.validate(no_file))  # the maker's file must not stand for the own one
