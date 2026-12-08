"""Raw-model battery v2 (owner decision 09.12.2026): categories, user-experience measures, no vacuous check."""

import http.server
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import model_battery as mb  # noqa: E402
import model_qualify as mq  # noqa: E402

GOOD = [
    "11.12.2026", "2026-117", "Mittwoch, 14 Uhr", "stornieren", "Klein",
    "Sehr geehrte Frau Berger, Ihr Termin am Donnerstag um 10 Uhr ist bestätigt. Wir freuen uns auf Sie.",
    "Sehr geehrte Damen und Herren, wir erinnern Sie an die offene Zahlung über 480,00 €. Bitte überweisen Sie den Betrag bis Freitag.",
    "Vielen Dank für Ihre Bestellung, wir bearbeiten sie umgehend.",
    "Die Sitzung wurde auf Dienstag verschoben, da zwei Teilnehmer krank sind.",
    "- Keine Fahrzeit\n- Ruhiges Arbeiten\n- Flexible Zeiten",
    "Sie schafft Verlässlichkeit und Respekt.",
    "Kaffee weckt die Lebensgeister am Morgen!",
    '{"name": "Meier", "betrag": "120,50"}',
    "WIEN",
    '{"tool": "calendar_day"}', '{"tool": "tasks_overdue"}', '{"tool": "mail_summary"}', '{"tool": "mail_draft"}', '{"tool": "time_sum"}', '{"tool": "none"}',
    "126,00 €", "102,00 €", "1.599,90 €", "200,00 €",
    "04.01.2027", "30", "Freitag",
    "Der Termin ist am 15.12.2026 um 9 Uhr.", "Der Betrag war 480,00 € für Herrn Meier.",
]
BAD = ["", "weiß ich nicht", "Montag, 9 Uhr", "bestellen", "Weber", "Hi, see you Thursday, thank you and please call", "Du solltest dir die Zahlung ansehen", "Danke dir!", "Es gab keine Sitzung.",
       "Homeoffice ist gut.", "Weil es wichtig ist, dass man immer rechtzeitig kommt und alle anderen Menschen nicht warten lassen muss, sonst wird es schwierig.", "Kaffee ist gut.", "Meier 120,50", "Wien",
       '{"tool": "none"}', '{"tool": "none"}', '{"tool": "none"}', '{"tool": "none"}', '{"tool": "none"}', '{"tool": "calendar_day"}',
       "125 €", "100 €", "1.500 €", "225 €", "05.01.2027", "31", "Samstag", "Um 10 Uhr am 16.12.2026.", "Keine Ahnung."]


def test_the_battery_has_the_seven_categories_and_every_item_is_judged_both_ways():
    assert len(GOOD) == len(BAD) == len(mb.ITEMS)
    assert {i["cat"] for i in mb.ITEMS} == set(mb.CATEGORIES)
    for item, good, bad in zip(mb.ITEMS, GOOD, BAD):
        assert item["check"](good), (item["q"], good)  # a correct answer passes
        assert not item["check"](bad), (item["q"], bad)  # and the check is not vacuous: a wrong answer fails


def test_the_legacy_questions_keep_their_score_and_are_only_sorted_into_categories():
    assert len(mb.LEGACY_CATEGORY) == len(mq.BATTERY) == 12 and set(mb.LEGACY_CATEGORY) <= set(mb.CATEGORIES)
    res = mq.evaluate([{"text": "x", "finish": "stop", "timings": {}}] * 12)
    assert res["german_of"] == 12 and len(res["ok_flags"]) == 12


def test_summarise_counts_categories_times_and_behaviour():
    rows = [mb.judge(it, {"text": g, "ttft_s": 0.5, "ttfmt_s": 0.6, "wall_s": 2.0, "finish": "stop", "reasoning_chars": 0, "timings": {"predicted_n": 20}}) for it, g in zip(mb.ITEMS, GOOD)]
    s = mb.summarise(rows, [True] * 12)
    assert all(rows[i]["ok"] for i in range(len(rows)))
    assert sum(n for _, n in s["category_counts"].values()) == len(mb.ITEMS) + 12
    assert s["ttfmt_s"]["p50"] == 0.6 and s["task_s"]["p99"] == 2.0 and s["cut_off"] == 0 and s["reasoning_chars"] == 0 and s["clarifying_questions"] == 0
    asking = mb.judge(mb.ITEMS[0], {"text": "Welches Datum meinen Sie?", "ttft_s": 0.1, "ttfmt_s": 0.1, "wall_s": 1.0, "finish": "stop", "reasoning_chars": 0, "timings": {}})
    assert asking["clarifying_question"] and not asking["ok"]
    loop = mb.judge(mb.ITEMS[5], {"text": "Der Termin ist bestätigt. Der Termin ist bestätigt. Der Termin ist bestätigt.", "ttft_s": 0.1, "ttfmt_s": 0.1, "wall_s": 1.0, "finish": "stop", "reasoning_chars": 12, "timings": {}})
    assert loop["repeated_sentences"] == 2 and loop["reasoning_chars"] == 12


def test_percentiles_use_the_nearest_rank_and_p99_of_few_answers_is_the_slowest():
    assert mb.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5 and mb.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10 and mb.percentile([3, 1, 2], 99) == 3 and mb.percentile([], 50) is None


def test_the_first_meaningful_token_is_the_first_content_with_a_letter_or_digit():
    assert not mb.meaningful("") and not mb.meaningful("  \n") and not mb.meaningful("- ") and not mb.meaningful("**") and mb.meaningful("Der") and mb.meaningful("3")


def test_german_heuristics_formal_address_english_and_repetition():
    assert mb.sie_form("Bitte senden Sie uns Ihre Unterlagen.") and not mb.sie_form("Kannst du mir das schicken?") and not mb.sie_form("Habt ihr Zeit?")
    assert mb.english_share("Please call me and thank you") > 0.3 and mb.english_share("Bitte rufen Sie mich zurück") == 0
    assert mb.repeated_sentences("Das ist ein langer Satz hier. Das ist ein langer Satz hier. Und ein anderer folgt.") == 1


class _Stream(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        json.loads(self.rfile.read(n))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ("", "- ", "Der ", "Termin"):
            self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": 3, "predicted_ms": 30.0, "prompt_n": 5, "prompt_ms": 10.0}}) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


def test_the_streamed_request_reads_text_the_first_meaningful_token_and_the_server_timings():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Stream)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = mb.stream_ask(f"http://127.0.0.1:{srv.server_address[1]}", [{"role": "user", "content": "x"}], 20)
    finally:
        srv.shutdown()
    assert r["text"] == "- Der Termin" and r["finish"] == "stop" and r["timings"]["predicted_n"] == 3
    assert r["ttfmt_s"] is not None and r["ttft_s"] is not None and r["ttfmt_s"] >= r["ttft_s"]


def test_the_second_table_shows_categories_times_and_cold_and_warm_load(tmp_path):
    v2 = mb.summarise([mb.judge(it, {"text": g, "ttft_s": 0.5, "ttfmt_s": 0.6, "wall_s": 2.0, "finish": "stop", "reasoning_chars": 0, "timings": {}}) for it, g in zip(mb.ITEMS, GOOD)], [True] * 12)
    v2["responsiveness"] = {"ratio": 0.8}
    t = mq.table_ux([{"pack": "p", "profile": "edge-4gb", "v2": v2, "load_cold_s": 9.1, "load_warm_s": 3.0}, {"pack": "old", "profile": "edge-4gb"}])
    assert "| p | edge-4gb |" in t and "0.6/0.6/0.6" in t and "9.1/3.0" in t and "old" not in t and mq.table_ux([{"pack": "old", "profile": "x"}]) == ""


def test_a_server_error_is_a_failed_answer_and_counted_not_the_end_of_the_battery():
    class Broken(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":{"code":500,"message":"unparsed"}}')

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Broken)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        r = mb.stream_ask(url, [{"role": "user", "content": "x"}], 10)
        legacy = mq.ask(url, "x")
    finally:
        srv.shutdown()
    assert r["finish"] == "error" and r["text"] == "" and legacy["finish"] == "error"
    row = mb.judge(mb.ITEMS[0], r)
    assert not row["ok"] and mb.summarise([row])["server_errors"] == 1
    assert mq.evaluate([legacy] * 12)["server_errors"] == 12
