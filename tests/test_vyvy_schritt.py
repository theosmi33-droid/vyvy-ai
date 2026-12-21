"""Der Schritt des Modells als pydantic-Modell: dasselbe Ergebnis wie die frühere handgeschriebene Auslese, nur ohne Absturz bei einem Schritt, der kein Objekt ist."""

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vyvy_core import kern as K


def frueher(raw: str, lauf):
    """Die Auslese vor der Umstellung, unverändert, als Vergleich."""
    plan = json.loads(raw)
    weitere = []
    for w in plan.get("weitere") or []:  # nur die ersten zwei gültigen Einträge werden gelesen; ein kaputter dritter Eintrag wird nie angesehen (die frühere Liste las alle und stürzte dort ab)
        if len(weitere) == 2:
            break
        if isinstance(w, dict) and w.get("aktion"):
            weitere.append((str(w["aktion"]), [str(x) for x in (w.get("args") or [])]))
    art = str(plan.get("art") or ("daten" if K.echte_funde(lauf) else "wissen"))
    return str(plan["aktion"]), [str(x) for x in (plan.get("args") or [])], weitere, art if art in ("wissen", "daten", "rechnung") else "daten", str(plan.get("text") or "")


LAUF = K.Lauf("Frage", "2026-12-19")
WERT = st.recursive(st.none() | st.booleans() | st.integers(-5, 5) | st.floats(allow_nan=False, allow_infinity=False, width=32) | st.text(max_size=8),
                    lambda k: st.lists(k, max_size=3) | st.dictionaries(st.sampled_from(["aktion", "args", "text"]), k, max_size=3), max_leaves=6)
SCHRITT = st.fixed_dictionaries({"aktion": st.text(min_size=1, max_size=8) | st.integers(0, 9)},
                                optional={"args": WERT, "weitere": st.lists(WERT, max_size=4), "art": st.sampled_from(["wissen", "daten", "rechnung", "x", "", None]), "text": WERT, "fremd": WERT})


@settings(max_examples=300, deadline=None)
@given(SCHRITT)
def test_die_auslese_gleicht_der_fruheren_bei_jedem_schritt_der_ein_objekt_mit_aktion_ist(schritt):
    raw = json.dumps(schritt)
    try:
        erwartet = frueher(raw, LAUF)
    except (TypeError, ValueError, AttributeError):  # die Schleife fängt TypeError, ValueError und KeyError und bricht dann ab
        with pytest.raises((TypeError, ValueError)):
            K._plan(raw, LAUF)
        return
    assert K._plan(raw, LAUF) == erwartet


def test_ein_schritt_der_kein_objekt_ist_oder_keine_aktion_hat_bricht_die_schleife_nicht_den_prozess():
    for raw in ('["antwort"]', '"antwort"', "7", "null", "{}", '{"args": []}', "{kaputt", ""):
        with pytest.raises(ValueError):
            K._plan(raw, LAUF)


def test_nativer_aufruf_und_hoechstens_zwei_weitere():
    raw = json.dumps({"aktion": "rechne", "args": [1, "2"], "weitere": [{"aktion": "zeit", "args": ["09:00"]}, "x", {"aktion": ""}, {"aktion": "datum"}, {"aktion": "prozent", "args": [5]}], "art": "daten", "text": ""})
    assert K._plan(raw, LAUF) == ("rechne", ["1", "2"], [("zeit", ["09:00"]), ("datum", [])], "daten", "")
