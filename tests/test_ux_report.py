import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ux_report as ux  # noqa: E402


def doc():
    t = lambda tool, s, calls=1, ttft=1.0: {"tool": tool, "seconds": s, "telemetry": {"calls": [{}] * calls, "ttft_s": ttft}}  # noqa: E731
    return {"H01-000": [{"turns": [t("calendar_day", 3.0), t("calendar_day", 6.0, 0, None)]}], "A04-001": [{"turns": [t("mail_summary", 7.0), t("mail_draft", 13.0)]}], "D05-000": [{"turns": [t("mail_summary", 14.0), t("mail_draft", 20.0)]}]}


def test_turns_are_sorted_into_the_target_classes_and_the_share_under_target_is_counted():
    r = ux.report([doc()])
    c = r["classes"]
    assert r["turns"] == 6 and r["turns_without_model_call"] == 1
    assert c["kurze Büroaufgabe"]["n"] == 2 and c["kurze Büroaufgabe"]["under_target"] == 0.5
    assert c["E-Mail-Zusammenfassung"]["n"] == 1 and c["E-Mail-Zusammenfassung"]["under_target"] == 1.0
    assert c["E-Mail-Entwurf"]["under_target"] == 0.0
    assert c["lange Mailkette"]["n"] == 2 and c["lange Mailkette"]["p50"] == 14.0 and c["lange Mailkette"]["under_target"] == 0.5


def test_a_class_without_turns_shows_no_value_and_the_markdown_says_so():
    r = ux.report([{"H01-000": [{"turns": [{"tool": "calendar_day", "seconds": 2.0, "telemetry": {"calls": [{}]}}]}]}])
    assert r["classes"]["E-Mail-Entwurf"]["p50"] is None and "| E-Mail-Entwurf | 12 | 0 | - |" in ux.markdown(r)
