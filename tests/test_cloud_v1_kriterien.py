"""Der Entwurf der Cloud-v1-Kriterien (Eigentümerentscheidung 19.12.2026) bleibt vollständig, ehrlich und trennt sich von der Historie."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOUD = json.loads((ROOT / "core" / "release_readiness_cloud_v1.json").read_text(encoding="utf-8"))
ALT = json.loads((ROOT / "core" / "release_readiness.json").read_text(encoding="utf-8"))
STATUS = {"VERIFIED", "PARTIAL", "OPEN", "BLOCKED"}
STUFEN = ("Konzipiert", "Implementiert", "Attrappe", "Echtes Modell", "EU-GPU-Test", "Partneranwendung", "Unabhängig abgenommen")


def test_siebzehn_kriterien_c01_bis_c17_je_einmal():
    assert [i["id"] for i in CLOUD["items"]] == [f"C{n:02d}" for n in range(1, 18)]


def test_nichts_ist_verified_solange_kein_gpu_lauf_und_keine_abnahme_vorliegt():
    assert all(i["status"] in STATUS for i in CLOUD["items"])
    assert not [i["id"] for i in CLOUD["items"] if i["status"] == "VERIFIED"]


def test_jedes_kriterium_nennt_nachweisstand_luecke_und_wer_entsperrt_und_die_belege_existieren():
    for i in CLOUD["items"]:
        assert i["gap"].strip() and i["unlocks"].strip() and i["requirement"].strip(), i["id"]
        assert any(i["nachweisstand"].startswith(s) for s in STUFEN), (i["id"], i["nachweisstand"])
        for e in i["evidence"]:
            assert (ROOT / e["file"]).exists(), (i["id"], e["file"])


def test_die_zielwerte_stehen_wie_beschlossen():
    z = CLOUD["ziele"]
    assert z["C01"] == "98 %" and z["C07"].startswith("40") and z["C06"].startswith("1,5 s") and z["C09"].startswith("120")


def test_die_alte_historie_bleibt_unveraendert_siebzehn_punkte():
    assert len(ALT["items"]) == 17 and ALT["schema"] == 2


def test_der_entwurf_gilt_nicht_vor_der_bestaetigung():
    assert CLOUD["status"] == "ENTWURF"
