"""Schritt 0 der Bereinigung (Eigentümer 19.12.2026, No Billing): die Bot-Kette und die Colab-Läufe sind abgeschaltet, nichts ist gelöscht, und keine aktive Datei behauptet eine bezahlte GPU-Buchung."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
TAG = "PAUSIERT (Eigentümerentscheidung 19.12.2026"

KETTE = ("heartbeat", "collect", "research-controller", "upstream-history", "loop-watch", "router-collect", "training-window")
SPUR = ("office-next",)  # läuft nur noch nach einem von Hand gestarteten Bewertungslauf; der Herzschlag ruft sie nicht mehr auf
COLAB = ("colab-probe", "train-colab")
LOKAL = ("tests-platform", "windows-mixload", "windows-server", "acceptance-kit", "vyvy-beta-windows", "product-lifecycle", "product-real-platforms", "bench-windows", "messtag-abbild")


def _text(name: str) -> str:
    return (WF / f"{name}.yml").read_text(encoding="utf-8")


def _auslöser(text: str) -> str:
    """Der Block `on:` bis zum nächsten Schlüssel der obersten Ebene."""
    return re.search(r"(?ms)^on:\n(.*?)(?=^\S)", text).group(1)


def test_jede_betroffene_datei_traegt_die_marke_und_den_weg_zurueck():
    for name in KETTE + SPUR + COLAB + LOKAL:
        t = _text(name)
        assert TAG in t and "git log -p" in t, name


def test_die_bot_kette_hat_weder_zeitplan_noch_folgeausloeser():
    for name in KETTE:
        block = _auslöser(_text(name))
        assert "schedule" not in block and "cron" not in block, name
        assert "workflow_run" not in block, name
        if name != "heartbeat":
            assert not re.search(r"(?m)^  push:", block), name
        assert "workflow_dispatch" in block, name  # von Hand startbar


def test_der_herzschlag_startet_nichts_mehr_und_ruft_sich_nicht_selbst_auf():
    t = _text("heartbeat")
    assert re.search(r"(?m)^  beat:\n    if: \$\{\{ false \}\}", t)


def test_die_colab_laeufe_sind_abgeschaltet_ohne_geloescht_zu_sein():
    for name in COLAB:
        t = _text(name)
        assert re.search(r"(?m)^    if: \$\{\{ false \}\}", t), name
        assert not re.search(r"(?m)^  (push|schedule):", _auslöser(t)), name
        assert "colab" in t.lower() and "tools/colab_probe.py" in _text("colab-probe") or name != "colab-probe"


def test_kein_gpu_start_ohne_schalter_ausser_dem_von_hand_gestarteten_forschungs_abschnitt():
    """Automatische Kaggle-Läufe sind aus: kein Arbeitsablauf mit Kaggle-Zugang hat einen Zeitplan."""
    for p in WF.glob("*.yml"):
        t = p.read_text(encoding="utf-8")
        if "KAGGLE_" in t or "kaggle" in p.name:
            assert "schedule" not in _auslöser(t), p.name


def test_c06_bis_c09_und_c13_warten_auf_die_zielinfrastruktur_ohne_status_oder_belege_zu_verlieren():
    reg = json.loads((ROOT / "core" / "release_readiness_cloud_v1.json").read_text(encoding="utf-8"))
    wartend = {i["id"] for i in reg["items"] if i.get("wartet_auf") == "Ziel-Infrastruktur"}
    assert wartend == {"C06", "C07", "C08", "C09", "C13"}
    for i in reg["items"]:
        assert i["status"] in {"OPEN", "PARTIAL", "BLOCKED"}  # nichts wurde durch die Marke verifiziert oder entwertet
        if i["id"] in wartend:
            assert i["gap"].strip() and i["wartet_auf_seit"] == "19.12.2026"
    assert next(i for i in reg["items"] if i["id"] == "C08")["evidence"], "bestehender Beleg bleibt"


def test_der_messtag_plan_und_die_ueberholte_vorlage_tragen_ihr_banner():
    assert json.loads((ROOT / "research" / "gpu_messtag_plan.json").read_text(encoding="utf-8"))["status"].startswith("AUSGESETZT")
    assert (ROOT / "research" / "reports" / "MESSTAG_L40S_RUNBOOK.md").read_text(encoding="utf-8").startswith("> **AUSGESETZT")
    assert (ROOT / "research" / "ENTSCHEIDUNG_2027-01-01.md").read_text(encoding="utf-8").startswith("> **ÜBERHOLT")


def test_der_forschungsregler_bleibt_auf_stop():
    assert json.loads((ROOT / "research" / "control.json").read_text(encoding="utf-8"))["stop"] is True


def test_der_einstieg_nennt_nicht_mehr_den_ueberholten_freeze():
    t = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "Modellbasis ist bis zum Release Candidate eingefroren" not in t and "gegenstandslos" in t
