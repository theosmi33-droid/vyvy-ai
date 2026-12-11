"""w3_trace: der Mitschnitt reicht Aufrufe unverändert durch und zeichnet Nachrichten und Antwort auf (die Messung selbst braucht das Modell)."""

from __future__ import annotations

from tools.benchmark import w3_trace as W


class Fake:
    closed = False

    def complete(self, messages, **kw):
        class Out:
            text = "mail_draft|m1"

        return Out()

    def other(self):
        return 7


def test_the_tracer_records_messages_and_answer_and_passes_everything_else_through():
    t = W.Tracer(Fake())
    out = t.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "U"}], schema=None, max_tokens=40)
    assert out.text == "mail_draft|m1" and t.other() == 7
    assert t.calls == [{"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}], "kw": {"schema": None, "max_tokens": 40}, "text": "mail_draft|m1"}]


def test_the_three_configurations_differ_only_in_the_two_layout_switches():
    assert set(W.CONFIGS) == {"current", "static_a", "static_e", "static_f", "static_g"}
    assert all(set(v) == {"VYVY_STATIC_SYSTEM", "VYVY_STATIC_LAYOUT"} for v in W.CONFIGS.values())
