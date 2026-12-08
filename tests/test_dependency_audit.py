"""P1-006: the check of the library versions that are actually used, against OSV, without network (a made-up answer)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import dependency_audit as da  # noqa: E402


def make_repo(tmp_path):
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / "requirements.txt").write_text("llama-cpp-python==0.3.16\nhuggingface_hub==0.36.2  # pinned\n-r other.txt\nnumpy\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows" / "t.yml").write_text('''on: push
env:
  X: 1
jobs:
  a:
    steps:
      - run: pip install -q pypdf==6.1.3 numpy pillow==11.*
      - run: pip install -q kaggle==2.2.5 six==1.17.0
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - name: fork
        with:
          fork_commit:
            default: "ba8becbe83fc7026ead9775f9f9696b576f64417"
        run: git clone https://github.com/PrismML-Eng/llama.cpp
''', encoding="utf-8")
    return tmp_path


def test_the_inventory_lists_pinned_versions_unpinned_requirements_and_pinned_runtime_commits(tmp_path):
    items = da.inventory(make_repo(tmp_path))
    by = {(i["kind"], i["name"]): i for i in items}
    assert by[("pypi", "llama-cpp-python")]["version"] == "0.3.16" and by[("pypi", "pypdf")]["version"] == "6.1.3" and by[("pypi", "numpy")]["version"] is None
    assert ("pypi", "pillow") not in by  # a wildcard is not a version
    assert by[("git", "PrismML-Eng/llama.cpp")]["version"] == "ba8becbe83fc7026ead9775f9f9696b576f64417"  # the commit of an action (uses: …@sha) is not the runtime


def test_the_audit_reports_exact_versions_never_guesses_unpinned_ones_and_separates_product_from_ci(tmp_path):
    items = da.inventory(make_repo(tmp_path))

    def fetch(body):
        out = []
        for q in body["queries"]:
            name = (q.get("package") or {}).get("name")
            out.append({"vulns": [{"id": "GHSA-test-0001"}]} if name == "pypdf" or q.get("commit") else {})
        return {"results": out}

    rep = da.audit(items, fetch, kb={"classes": [{"id": "K1", "sources": [{"project": "PrismML-Eng/llama.cpp"}]}]})
    by = {(r["kind"], r["name"]): r for r in rep["items"]}
    assert by[("pypi", "pypdf")]["status"] == "findings" and by[("pypi", "pypdf")]["scope"] == "ci" and by[("pypi", "numpy")]["status"] == "unpinned" and by[("pypi", "numpy")]["advisories"] == []
    assert by[("pypi", "llama-cpp-python")]["status"] == "none_known" and by[("pypi", "llama-cpp-python")]["scope"] == "product"
    assert by[("git", "PrismML-Eng/llama.cpp")]["scope"] == "product" and by[("git", "PrismML-Eng/llama.cpp")]["kb_classes"] == ["K1"]
    assert rep["summary"]["product_with_findings"] == 1 and rep["summary"]["unpinned"] == 1 and "Produkt" in da.markdown(rep)
