import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_store as m  # noqa: E402


class Fake:
    """Stands in for the kaggle CLI: a dict of datasets, each a dict file -> bytes."""

    def __init__(self, listing_pages=None):
        self.calls, self.remote, self.pages, self.not_ready_for = [], {}, listing_pages or [[]], 0

    def __call__(self, args):
        self.calls.append(args)
        sub = args[2]
        if sub == "list":
            page = int(args[args.index("--page") + 1]) - 1
            rows = self.pages[page] if page < len(self.pages) else []
            return "ref,title,size,lastUpdated\n" + "".join(f"{r},t,{s},x\n" for r, s in rows)
        if sub == "status":
            self.status_calls = getattr(self, "status_calls", 0) + 1
            return "ready" if self.status_calls > self.not_ready_for else "queued"
        if sub == "files":
            ref = args[3]
            if ref not in self.remote:
                raise m.StoreError("404")
            return "name,size\n"
        if sub in ("create", "version"):
            d = Path(args[args.index("-p") + 1])
            ref = json.loads((d / "dataset-metadata.json").read_text())["id"]
            self.remote[ref] = {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*") if p.is_file()}
            return "ok"
        if sub == "download":
            ref, dest = args[3], Path(args[args.index("-p") + 1])
            files = self.remote[ref]
            names = [args[args.index("-f") + 1]] if "-f" in args else list(files)
            for n in names:
                (dest / n).parent.mkdir(parents=True, exist_ok=True)
                (dest / n).write_bytes(files[n])
            return "ok"
        raise AssertionError(args)


def test_parse_size_and_unknown_is_not_zero():
    assert m.parse_size("9GB") == 9 * 10**9 and m.parse_size("1.5 MB") == 1_500_000 and m.parse_size("312") == 312
    assert m.parse_size("") is None and m.parse_size("big") is None


def test_capacity_counts_all_pages_and_keeps_the_reserve():
    fake = Fake([[("a/x", "10GB"), ("a/y", "20GB")], [("a/z", "30GB")]])
    cap = m.KaggleDatasets("a", fake).capacity()
    assert cap["used_bytes"] == 60 * 10**9 and cap["usable_bytes"] == 160 * 10**9 and cap["free_bytes"] == 100 * 10**9 and cap["ok"]


def test_unknown_size_makes_capacity_not_ok():
    cap = m.KaggleDatasets("a", Fake([[("a/x", "???")]])).capacity()
    assert not cap["ok"] and "unknown" in cap["why"]


def test_put_refused_when_capacity_unknown_or_too_small(tmp_path):
    (tmp_path / "w.bin").write_bytes(b"x" * 10)
    man = m.build_manifest(tmp_path)
    with pytest.raises(m.StoreError, match="capacity unknown"):
        m.KaggleDatasets("a", Fake([[("a/x", "?")]])).put(tmp_path, "model-one", "t", "n", man)
    big = dict(man, bytes=200 * 10**9)
    with pytest.raises(m.StoreError, match="refused"):
        m.KaggleDatasets("a", Fake()).put(tmp_path, "model-one", "t", "n", big)


def test_roundtrip_verifies_hashes_and_repairs_a_damaged_file(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir(parents=True)
    (src / "a.bin").write_bytes(b"alpha" * 100)
    (src / "sub__b.bin").write_bytes(b"beta" * 100)
    fake = Fake()
    store = m.KaggleDatasets("a", fake)
    store.wait_ready = lambda slug, **k: "ready"  # noqa: ARG005
    man = m.build_manifest(src, parent={"repo": "Qwen/Qwen4-35B-A3B", "revision": "r" * 40})
    res = store.put(src, "qwen4-test", "t", "n", man)
    assert res["mode"] == "create" and res["ref"] == "a/qwen4-test"
    assert all("--public" not in c for c in fake.calls)  # there is no public path
    fake.remote["a/qwen4-test"]["sub__b.bin"] = b"corrupt"  # the store hands out a wrong file once
    good = b"beta" * 100
    orig = fake.__call__

    def heal(args):
        if "-f" in args:
            fake.remote["a/qwen4-test"]["sub__b.bin"] = good
        return orig(args)

    fake.__call__ = heal  # noqa: B010
    store.run = heal
    rep = store.get("qwen4-test", dst, manifest=man)
    assert rep["ok"] and rep["verified"] == 2
    again = m.KaggleDatasets("a", fake).put(src, "qwen4-test", "t", "n", man)
    assert again["mode"] == "version"


def test_check_files_detects_missing_wrong_and_extra(tmp_path):
    (tmp_path / "a").write_bytes(b"1")
    (tmp_path / "b").write_bytes(b"22")
    man = {"files": [{"name": "a", "bytes": 1, "sha256": m.sha256_of(tmp_path / "a")}, {"name": "b", "bytes": 2, "sha256": "0" * 64}, {"name": "c", "bytes": 1, "sha256": "0" * 64}]}
    (tmp_path / "x").write_bytes(b"?")
    r = m.check_files(tmp_path, man)
    assert not r["ok"] and r["missing"] == ["c"] and r["wrong"] == ["b"] and r["extra_ignored"] == ["x"]


def test_registry_registers_and_slug_is_validated(tmp_path):
    reg = tmp_path / "r.json"
    m.register(reg, "qwen4-c16", {"status": "uploaded"})
    assert m.load_registry(reg)["entries"]["qwen4-c16"]["status"] == "uploaded"
    with pytest.raises(m.StoreError):
        m.KaggleDatasets("a", Fake()).ref("Bad Slug")


def test_put_refuses_a_nested_payload(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a").write_bytes(b"1")
    with pytest.raises(m.StoreError, match="flat"):
        m.KaggleDatasets("a", Fake()).put(tmp_path, "model-one", "t", "n", m.build_manifest(tmp_path))


def test_wait_ready_waits_for_processing_and_gives_up():
    fake = Fake()
    fake.not_ready_for = 2
    slept = []
    assert m.KaggleDatasets("a", fake).wait_ready("qwen4-test", sleep=slept.append) == "ready" and len(slept) == 2
    never = Fake()
    never.not_ready_for = 10**6
    with pytest.raises(m.StoreError, match="not ready"):
        m.KaggleDatasets("a", never).wait_ready("qwen4-test", timeout_s=60, every_s=30, sleep=lambda _: None)
