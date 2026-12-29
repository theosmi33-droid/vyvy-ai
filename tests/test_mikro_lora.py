"""QLoRA-Rezept der Zeilenauswahl (tools/live/mikro_lora.py): alles, was ohne Grafikkarte prüfbar ist."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "live"))
import mikro_fundstelle as M  # noqa: E402
import mikro_lora as L  # noqa: E402


class Zeichen:
    """Ein Token je Zeichen: genug, um zu prüfen, was gelernt und was ausgeblendet wird."""

    def apply_chat_template(self, nachrichten, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and add_generation_prompt and enable_thinking is False
        return "".join(f"<{m['role']}>{m['content']}" for m in nachrichten) + "<assistant>"

    def __call__(self, text, add_special_tokens):
        assert add_special_tokens is False
        return {"input_ids": [ord(c) for c in text]}


def test_gelernt_wird_nur_die_antwort():
    beispiel = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "F"}, {"role": "assistant", "content": '{"a":1}'}]}
    k = L.kodiere(Zeichen(), beispiel)
    gelernt = "".join(chr(t) for t in k["labels"] if t != -100)
    assert gelernt == '{"a":1}<|im_end|>' and len(k["input_ids"]) == len(k["labels"])
    assert "".join(map(chr, k["input_ids"])) == "<system>S<user>F<assistant>" + gelernt


def test_stapel_fuellt_ohne_zu_lernen():
    b = L.stapel([{"input_ids": [1, 2, 3], "labels": [-100, 2, 3]}, {"input_ids": [4], "labels": [4]}], 0)
    assert b == {"input_ids": [[1, 2, 3], [4, 0, 0]], "labels": [[-100, 2, 3], [4, -100, -100]], "attention_mask": [[1, 1, 1], [1, 0, 0]]}


def test_nur_unveraendert_umwandelbare_schichten():
    ja = ("model.layers.0.mlp.gate_proj", "model.layers.3.self_attn.q_proj", "model.layers.31.self_attn.o_proj")
    nein = ("model.layers.0.linear_attn.out_proj", "model.layers.0.linear_attn.in_proj_qkv", "lm_head", "model.visual.blocks.0.mlp.linear_fc1", "model.layers.3.self_attn.q_norm")
    assert all(re.fullmatch(L.ZIELE, n) for n in ja) and not any(re.fullmatch(L.ZIELE, n) for n in nein)


def test_uebung_und_kontrolle_beruehren_die_pruefung_nicht():
    uebung, kontrolle = L.daten(30, 12)
    assert {x["teil"] for x in uebung + kontrolle} == {"uebung"}
    assert not {x["startwert"] for x in uebung} & {x["startwert"] for x in kontrolle}


def test_der_frische_satz_ueberschneidet_keinen_angesehenen():
    angesehen = {a["id"] for a in M.basis(0)[0]} | {a["id"] for a in M.basis()[0]}
    frisch = M.aufgaben("frisch")
    assert len(frisch) == M.BASIS_ANZAHL and not angesehen & {a["id"] for a in frisch}


@pytest.mark.parametrize("vorher,nachher,uebernehmen", [
    ({"a": "unnoetig_keine", "b": "erkannt"}, {"a": "richtig", "b": "erkannt"}, True),
    ({"a": "unnoetig_keine", "b": "erkannt"}, {"a": "richtig", "b": "falsch_genannt"}, False),  # ein neuer Fehlalarm wiegt den Gewinn auf
    ({"a": "unnoetig_keine", "b": "erkannt"}, {"a": "falsche_zeile", "b": "erkannt"}, False),
    ({"a": "richtig", "b": "erkannt"}, {"a": "richtig", "b": "erkannt"}, False),  # ohne Gewinn kein Adapter
])
def test_uebernahme_nur_mit_gewinn_ohne_neue_fehler(vorher, nachher, uebernehmen):
    assert L.vergleiche(vorher, nachher)["uebernehmen"] is uebernehmen


def test_ungleiche_aufgaben_werden_nicht_verglichen():
    with pytest.raises(ValueError):
        L.vergleiche({"a": "richtig"}, {"b": "richtig"})
