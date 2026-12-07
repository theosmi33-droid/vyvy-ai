import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import spec_matrix as sm  # noqa: E402


def test_every_variant_sets_spec_type_explicitly(monkeypatch, tmp_path):
    seen = []

    def fake(server, port, args, log):
        seen.append(args)
        return [{"text": "a", "predicted_n": 10, "predicted_ms": 1000.0, "prompt_n": 5, "prompt_ms": 100.0, "draft_n": None, "draft_accepted": None, "wall_s": 1.0}]

    monkeypatch.setattr(sm, "run_server", fake)
    monkeypatch.chdir(tmp_path)
    assert sm.main(["--target", "t.gguf", "--draft", "d.gguf", "--mtp", "m.gguf", "--drafts", "2,4", "--server", "x"]) == 0
    with_spec = [a for a in seen if "--spec-type" in a]
    without = [a for a in seen if "--spec-type" not in a]
    assert len(with_spec) == 4 and len(without) == 2  # draft 2, draft 4, ngram-mod, mtp; two baselines
    assert ["--spec-type", "draft-mtp"] == [a for a in with_spec if "draft-mtp" in a][0][-4:-2]
    assert (tmp_path / "spec-result-draft-simple-4.json").exists()


def test_failed_server_is_reported_and_matrix_continues(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sm, "run_server", lambda *a: None)
    monkeypatch.chdir(tmp_path)
    assert sm.main(["--target", "t", "--draft", "d", "--drafts", "2", "--server", "x"]) == 0
    assert capsys.readouterr().out.count("failed") == 3


def test_self_mtp_variants_compare_against_the_same_file(monkeypatch, tmp_path):
    seen = []

    def fake(server, port, args, log):
        seen.append(args)
        return [{"text": "a", "predicted_n": 10, "predicted_ms": 1000.0, "prompt_n": 5, "prompt_ms": 100.0, "draft_n": 4, "draft_accepted": 3, "wall_s": 1.0}]

    monkeypatch.setattr(sm, "run_server", fake)
    monkeypatch.chdir(tmp_path)
    assert sm.main(["--self-mtp", "own.gguf", "--mtp-drafts", "1,3", "--server", "x"]) == 0
    assert [a for a in seen if "--spec-type" not in a] == [["-m", "own.gguf"]]
    assert sorted(a[-1] for a in seen if "draft-mtp" in a) == ["1", "3"]
    assert (tmp_path / "spec-result-self-mtp-3.json").exists()
