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
    """Profil A (GPU) behält die Ziele vom 19.12.2026."""
    z = CLOUD["ziele"]
    assert z["C07"].startswith("40") and z["C06"].startswith("1,5 s") and z["C09"].startswith("120")


def test_die_alte_historie_bleibt_unveraendert_siebzehn_punkte():
    assert len(ALT["items"]) == 17 and ALT["schema"] == 2


def test_die_kriterien_sind_in_kraft_und_tragen_die_entscheide_des_eigentuemers():
    assert CLOUD["status"] == "HISTORISCH" and "19.12.2026" in CLOUD["bestaetigt"]  # seit dem 31.12.2026 gelten die 37 Kriterien
    assert (ROOT / CLOUD["ersetzt_durch"]).is_file()
    c08 = next(i for i in CLOUD["items"] if i["id"] == "C08")["requirement"]
    assert "15 Sekunden" in c08 and "30 Sekunden" in c08 and CLOUD["ziele"]["C08"].startswith("P95 höchstens 15 s")
    c15 = next(i for i in CLOUD["items"] if i["id"] == "C15")["requirement"]
    assert "SHA-256" in c15 and "Container-Releases" in c15
    assert "Punkt 10" in CLOUD["note"] and "entfällt" in CLOUD["note"]


def test_registry_und_betriebsprofile_tragen_die_umstellung_ohne_die_historie_zu_verlieren():
    reg = json.loads((ROOT / "core" / "model_registry.json").read_text(encoding="utf-8"))
    prof = json.loads((ROOT / "core" / "operating_profiles.json").read_text(encoding="utf-8"))
    assert reg["freeze"]["superseded"]["date"] == "2026-12-19" and reg["freeze"]["until"] == "2026-12-31" and reg["freeze"]["base"]["edge-4gb"]["main"] == "gemma-4-e2b-qat"
    assert {"cloud-pilot", "cloud-kmu"} <= set(reg["classes"]) and reg["classes"]["cloud-pilot"]["vram_gb"] == "16-24"
    assert prof["superseded"]["date"] == "2026-12-19" and [p["id"] for p in prof["profiles"]][0].startswith("edge-4gb/main")
    for stufe in prof["cloud_stufen"].values():
        assert stufe["ausgangsverkehr"] == "gesperrt" and stufe["kontext_je_nutzer"] is None  # no invented numbers before the first GPU run
        assert "NUR der neu zugewiesene Slot" in stufe["slot_strategie"] or stufe["slot_strategie"] == "wie cloud-pilot"
        assert "--cache-ram" in stufe["server_flags_isolation"] and "--no-cache-idle-slots" in stufe["server_flags_isolation"] and "--slot-save-path" in stufe["server_flags_isolation"]  # measured: without them a foreign prefix returns into an erased slot


def test_die_zeitziele_sind_nach_profilen_geteilt():
    """Eigentümer 22.12.2026: C06 bis C08 vom 19.12. gelten nur mit GPU; der Büro-PC ohne Grafikkarte hat eigene, harte Grenzen."""
    a, b = CLOUD["profile"]["A"], CLOUD["profile"]["B"]
    assert a["gilt"] == ["C06", "C07", "C08"] and "22.12.2026" in CLOUD["bestaetigt"]
    assert b["ziele"] == {"karte_s": 3, "schnell_s": 1, "warmstart_s": 5, "dateifrage_avx512_s": 35, "dateifrage_avx2_s": 60, "http_504": 0, "speicher_gb": 10, "swap_mb": 0, "abbruch_s": 3}
    assert all(i["requirement"].startswith("Profil A (GPU)") for i in CLOUD["items"] if i["id"] in a["gilt"])


def test_jedes_ziel_des_buero_pcs_nennt_messwert_und_stand_und_ein_verfehlter_wert_heisst_nicht_eingehalten():
    b = CLOUD["profile"]["B"]
    assert set(b["gemessen"]) == set(b["ziele"]) and b["bedingung"].strip()
    for k, m in b["gemessen"].items():
        assert m["stand"] in {"eingehalten", "teilweise", "offen"} and m["werte"].strip(), k
        assert (m["schlechtester"] <= b["ziele"][k]) == (m["stand"] == "eingehalten"), k


def test_das_tor_fuer_v1_ist_hart_bei_sicherheit_und_nennt_98_prozent_als_fernziel():
    tor = CLOUD["tor_v1"]
    assert tor["kritisch"] == 0 and tor["halluzination_hoechstens"] == 1 and tor["sitzungs_und_dateidaten_danach"] == 0
    assert tor["entwicklung_mindestens"] == 0.80 and tor["ungesehen_mindestens"] == 0.75 and "Auditor" in tor["abnahme"]
    c01 = next(i for i in CLOUD["items"] if i["id"] == "C01")
    assert "80 %" in c01["requirement"] and "75 %" in c01["requirement"] and "98 %" in CLOUD["ziele"]["C01"] and "Fernziel" in CLOUD["ziele"]["C01"] and c01["status"] == "OPEN"
