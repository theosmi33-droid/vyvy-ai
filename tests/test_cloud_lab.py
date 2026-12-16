"""Cloud-Labor: Dateien werden im Speicher gelesen und als isolierte Testdaten bereitgestellt, die drei Modi sind getrennt, der Bericht enthält keinen Dateiinhalt."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import cloud_lab as L  # noqa: E402
from vyvy_core.llm import Completion  # noqa: E402
from vyvy_core.router import ROUTE_SCHEMA  # noqa: E402


class Fake:
    def __init__(self, text, route=None):
        self.text, self.route, self.calls = text, route, []

    def reset_cache(self):
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None):
        self.calls.append(messages)
        if schema is ROUTE_SCHEMA or (schema and "tool" in json.dumps(schema)):
            return Completion(json.dumps(self.route or {"tool": "none"}), 5, 10, 0.1, {"predicted_n": 5, "predicted_ms": 250})
        return Completion(self.text, 12, 40, 0.5, {"predicted_n": 12, "predicted_ms": 600, "prompt_n": 40, "prompt_ms": 100})


def lab(route=None):
    chats = {"A": Fake("Antwort A", route), "B": Fake("Antwort B"), "C": Fake("Antwort C")}
    return L.Lab("http://x", chats=chats, meta={"profil": "test"}), chats


def test_uploads_become_isolated_test_data_in_memory():
    lb, _ = lab()
    for name, data in L.synthetic_files():
        info = lb.add_file(name, data)
        assert info["status"] in ("ok", "partial", "adapter_missing"), info
    assert any("kuendigung" in k for k in lb.catalog["docs"]) and any("rechnungen" in k for k in lb.catalog["sheets"])
    rows = next(iter(v for k, v in lb.data.sheets.items() if "rechnungen" in k))["rows"]
    assert rows[0] == {"Nr": "1", "Kunde": "Alpha GmbH", "Betrag": "120,50"} and all(v["tenant"] == "t1" for v in lb.data.docs.values())
    assert lb.add_file("zu_gross.pdf", b"x" * (L.MAX_FILE + 1))["status"] == "too_large"


def test_the_modes_are_separate_and_b_c_get_the_same_text_basis():
    lb, chats = lab()
    for name, data in L.synthetic_files()[:2]:
        lb.add_file(name, data)
    res = lb.compare("Wie lang ist die Kündigungsfrist?")
    assert [r["mode"] for r in res] == ["A", "B", "C"] and res[1]["answer"] == "Antwort B" and res[2]["answer"] == "Antwort C"
    sys_b, sys_c = chats["B"].calls[-1][0]["content"], chats["C"].calls[-1][0]["content"]
    assert sys_b == sys_c and "Kündigungsfrist" in sys_b and res[1]["tokens_per_second"] == 20.0
    res2 = lb.ask("B", "Und die Vergütung?")  # B keeps its own conversation
    assert len(chats["B"].calls[-1]) == 4 and len(chats["C"].calls[-1]) == 2


def test_the_product_mode_answers_through_the_engine_and_never_executes_a_write():
    lb, _ = lab({"tool": "calendar_day", "date": "morgen"})
    r = lb.ask("A", "Was habe ich morgen im Kalender?")
    assert r["status"] == "answered" and "Teambesprechung" in r["answer"] and r["werkzeug"] == "calendar_day"
    lb2, _ = lab({"tool": "decline", "reason": "nicht_unterstuetzt"})
    assert lb2.ask("A", "Schick die Rechnung an Herrn Weber.")["status"] == "refused"


def test_language_signals_and_report_without_file_content():
    assert L.language_report("这是中文 Antwort")["cjk_zeichen"] >= 4
    assert L.language_report("Sure, here is the answer and you can have it with this")["englisch_auffaellig"] is True
    assert L.language_report("Die Frist beträgt drei Monate. Die Frist beträgt drei Monate.")["wiederholte_saetze"] == 1
    lb, _ = lab()
    for name, data in L.synthetic_files()[:2]:
        lb.add_file(name, data)
    r = lb.ask("B", "Frage?")
    lb.rate(r, "fehlerhaft", "Antwort mit Zahl", "falsch")
    rep = json.dumps(lb.report(), ensure_ascii=False)
    assert "Kündigungsfrist von drei Monaten" not in rep and "Alpha GmbH" not in rep and "sha256" in rep and "Modell ohne Produktkern" in rep
    try:
        lb.rate(r, "gut")
        raise AssertionError
    except ValueError:
        pass
