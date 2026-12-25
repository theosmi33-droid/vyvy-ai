"""Zeichencodes im Text des Modells (vyvy_core/llm.py): Die Person sieht Umlaute, nie „\\u00f6“."""

import json

import pytest

from vyvy_core.llm import ohne_zeichencodes

B = chr(92)  # ein Rückstrich


@pytest.mark.parametrize("roh,soll", [("m" + B + "u00f6glich", "möglich"), ("Gr" + B * 2 + "u00fc" + B * 2 + "u00dfe", "Grüße"), (B + "u201eJa" + B + "u201c " + B + "u2013 5 " + B + "u20ac", "„Ja“ – 5 €")])
def test_codes_werden_zeichen(roh, soll):
    assert ohne_zeichencodes(roh, [{"role": "user", "content": "schreib ihr"}]) == soll


def test_ascii_codes_und_ein_json_bleiben_gueltig():
    roh = '{"text": "a ' + B + 'u0022b' + B + 'u0022 Haselb' + B + 'u00f6ck"}'
    aus = ohne_zeichencodes(roh, [])
    assert B + "u0022" in aus and json.loads(aus)["text"] == 'a "b" Haselböck'


def test_wer_selbst_nach_codes_fragt_bekommt_sie():
    roh = "Das ist " + B + "u00f6."
    assert ohne_zeichencodes(roh, [{"role": "user", "content": "Was bedeutet " + B + "u00f6?"}]) == roh
