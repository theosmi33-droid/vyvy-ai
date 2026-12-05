"""The Cloud Preview notebook is generated, valid, honest (no pre-written answers, no keepalive, no server, no credentials) and in step with the generator."""

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_preview_notebook as nb  # noqa: E402


def code_cells(doc):
    return ["".join(c["source"]) for c in doc["cells"] if c["cell_type"] == "code"]


def test_every_code_cell_is_valid_python_and_the_notebook_is_nbformat_4():
    doc = nb.notebook("main")
    assert doc["nbformat"] == 4 and len(code_cells(doc)) >= 6
    for src in code_cells(doc):
        ast.parse(src)


def test_nothing_in_it_is_simulated_or_kept_alive_or_a_credential():
    text = json.dumps(nb.notebook("main"), ensure_ascii=False).lower()
    for forbidden in ("keepalive", "keep_alive", "ngrok", "flask", "gradio", "streamlit", "password", "api_key", "token=", "kaggle_api", "beispielantwort", "illustrativ"):
        assert forbidden not in text, forbidden
    src = " ".join(code_cells(nb.notebook("main")))
    assert "reference_infer" in src and "ri.answer" in src and "chain.run" in src  # the answers come from the model code and the office chain


def test_visible_german_text_uses_umlauts_and_names_the_limits():
    intro = "".join(nb.notebook("main")["cells"][0]["source"])
    assert "Büro-Mini-PC" in intro and "keine echten Kundendaten" in intro and "für" in intro


def test_the_committed_notebook_is_what_the_generator_writes():
    committed = json.loads((ROOT / "research" / "notebooks" / "vyvy_cloud_preview.ipynb").read_text(encoding="utf-8"))
    commit = next(line for line in "".join(committed["cells"][2]["source"]).splitlines() if line.startswith("COMMIT")).split("=")[1].split("#")[0].strip().strip('"')
    assert committed == json.loads(json.dumps(nb.notebook(commit)))


def test_the_pinned_commit_is_written_as_given():
    assert 'COMMIT = "' + "a" * 40 + '"' in "".join(nb.notebook("a" * 40)["cells"][2]["source"])
