"""Anordnung der Nachrichten im Layout static (konstante Systemnachricht): Variante a (Standard) bleibt bytegleich, b und c verschieben nur die frühere Anfrage; die Systemnachricht ist in allen gleich."""

from __future__ import annotations

from vyvy_core.router import ROUTE_PROMPT_COMPACT, compact_messages

LIST = "mails: m1 (Hoffmann)"
EARLIER = "\nVorher fragte die Person: „Was will Hoffmann?“ (Werkzeug mail_summary)."


def user(layout, monkeypatch, earlier=EARLIER):
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", layout)
    m = compact_messages("Formuliere eine Antwort", LIST, earlier, True)
    assert m[0] == {"role": "system", "content": ROUTE_PROMPT_COMPACT}  # the constant prefix never changes
    return m[1]["content"]


def test_layout_a_is_the_unchanged_default(monkeypatch):
    monkeypatch.delenv("VYVY_STATIC_LAYOUT", raising=False)
    default = compact_messages("Formuliere eine Antwort", LIST, EARLIER, True)[1]["content"]
    assert default == "Verfügbar für diese Person:\n" + LIST + EARLIER + "\n\nAnfrage der Person: Formuliere eine Antwort" == user("a", monkeypatch)


def test_b_puts_the_earlier_request_first_and_c_after_the_request(monkeypatch):
    b, c = user("b", monkeypatch), user("c", monkeypatch)
    assert b.index("Vorher fragte") < b.index("Verfügbar") < b.index("Anfrage der Person")
    assert c.index("Verfügbar") < c.index("Anfrage der Person") < c.index("Vorher fragte")


def test_without_an_earlier_request_all_layouts_are_the_same(monkeypatch):
    assert user("a", monkeypatch, "") == user("b", monkeypatch, "") == user("c", monkeypatch, "")


def test_e_uses_the_qualified_layout_for_follow_ups_and_the_static_one_otherwise(monkeypatch):
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", "e")
    follow = compact_messages("Formuliere eine Antwort", LIST, EARLIER, True)
    assert follow == compact_messages("Formuliere eine Antwort", LIST, EARLIER, False)  # the same bytes as the default layout without the switch
    first = compact_messages("Was will Hoffmann?", LIST, "", True)
    assert first[0] == {"role": "system", "content": ROUTE_PROMPT_COMPACT} and first[1]["content"].startswith("Verfügbar für diese Person:")


def test_f_marks_the_request_as_possibly_without_a_concern_and_keeps_the_rest_of_layout_a(monkeypatch):
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", "f")
    f = compact_messages("Sag mal", LIST, EARLIER, True)
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", "a")
    a = compact_messages("Sag mal", LIST, EARLIER, True)
    assert f[0] == a[0] and f[1]["content"] == a[1]["content"].replace("Anfrage der Person: ", "Anfrage der Person (ohne erkennbares Anliegen: none): ")


def test_g_adds_the_hint_only_to_a_short_fragment(monkeypatch):
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", "g")
    short = compact_messages("Sag mal", LIST, "", True)[1]["content"]
    long = compact_messages("Sag mal hab ich heute was vor äh", LIST, "", True)[1]["content"]
    assert "ohne erkennbares Anliegen" in short and "ohne erkennbares Anliegen" not in long
    monkeypatch.setenv("VYVY_STATIC_LAYOUT", "a")
    assert long == compact_messages("Sag mal hab ich heute was vor äh", LIST, "", True)[1]["content"]  # a long request is exactly layout a
