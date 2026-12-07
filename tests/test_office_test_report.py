import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import office_test_report as o  # noqa: E402


def row(t, a, g, modus, sec, solved="ja", err="", corr="0", wait="3", src="nein"):
    return {"teilnehmer": t, "aufgabe": a, "gruppe": g, "modus": modus, "sekunden_bis_fertig": sec, "wartezeit_auf_assistent_sekunden": wait, "vollständig_gelöst": solved, "manuelle_korrekturen": corr, "fehler_art": err, "quellenfehler": src}


def test_saved_time_is_paired_per_task_and_critical_errors_get_an_upper_bound():
    rows = [row("p1", "a1", "mail", "ohne", "300"), row("p1", "a1", "mail", "mit", "120"), row("p2", "a2", "mail", "ohne", "200"), row("p2", "a2", "mail", "mit", "260", solved="nein", err="erfunden", corr="2"),
            row("p3", "a3", "tabelle", "mit", "60", err="ablehnung_unnötig", src="ja")]
    r = o.report(rows)
    assert r["groups"]["mail"]["saved_seconds_median"] == (180 + -60) / 2 and r["groups"]["mail"]["solved"] == "1/2"
    assert r["critical"]["observed"] == 1 and r["critical"]["of"] == 3 and r["critical"]["upper_95"] > 0.3
    assert r["groups"]["tabelle"]["unnecessary_refusals"] == 1 and r["groups"]["tabelle"]["source_errors"] == 1
    assert "nicht möglich" in r["groups"]["mail"]["statement_on_high_reliability"]
