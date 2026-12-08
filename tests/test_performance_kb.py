"""The catalog of performance ideas: every verdict other than `ungeprüft` names the run that measured it on the machine of the reference; a foreign number is never entered as an own result."""

import json
from pathlib import Path

KB = json.loads((Path(__file__).resolve().parent.parent / "research" / "upstream" / "performance_kb.json").read_text(encoding="utf-8"))


def test_every_decided_idea_has_a_run_a_machine_and_a_result():
    ids = [i["id"] for i in KB["items"]]
    assert len(ids) == len(set(ids)) and all(i.startswith("PK-") for i in ids)
    for i in KB["items"]:
        assert i["verdict"] in ("übernommen", "verworfen", "ungeprüft"), i["id"]
        if i["verdict"] != "ungeprüft" and i["id"] not in ("PK-009",):
            assert (i["run"].isdigit() or i["machine"].startswith("lokal")) and i["machine"] and i["result"], i["id"]  # a cloud run id, or an explicitly local measurement without a model
        assert i["next_step"] and i["sources"] and i["result"]


def test_the_areas_of_the_order_are_covered_decided_or_marked_unchecked():
    text = json.dumps(KB, ensure_ascii=False)
    for word in ("Prefill", "Kontext", "Kerne", "Audio", "Bild", "Dokumente", "Routing", "Schnittstelle", "QKV-Fusion", "AVX2", "Prüfpunkte"):
        assert word in text, word
    assert {i["id"] for i in KB["items"] if i["verdict"] == "ungeprüft"} >= {"PK-009", "PK-010", "PK-012"}  # what was not measured says so
