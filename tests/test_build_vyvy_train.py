"""Der Trainingsbestand des Vyvy-Adapters: nur, was der echte Kern ohne Korrektur annimmt; Mengen nach Vorlage getrennt; keine Überlappung mit den Entwicklungssätzen."""
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build_vyvy_train as B  # noqa: E402


def test_jede_familie_wird_vom_echten_kern_angenommen(tmp_path):
    for familie, fabrik, varianten, _ in B.FAMILIEN:
        for v in range(varianten):
            r = random.Random(f"t|{familie}|{v}")
            vorgang = fabrik(v)(r)
            beispiele, grund = B.spiele(vorgang)
            assert not grund, (familie, v, grund)
            assert beispiele and all(b["messages"][-1]["role"] == "assistant" and b["messages"][0]["role"] == "system" for b in beispiele)
            for b in beispiele:
                json.loads(b["messages"][-1]["content"])  # jeder Zielschritt ist ein Schritt im Format des Kerns


def test_mengen_sind_nach_vorlage_getrennt_und_stabil():
    zuordnung = {(f, v): B.menge(f, v) for f, _, n, _ in B.FAMILIEN for v in range(n)}
    assert {"train", "val", "test"} <= set(zuordnung.values())
    assert zuordnung == {(f, v): B.menge(f, v) for f, _, n, _ in B.FAMILIEN for v in range(n)}


def test_die_sollzahl_prueft_ganze_betraege_ohne_nachkommanullen():
    assert B._steht("660,00", "Ein Monitor kostet brutto 660 Euro.") and not B._steht("66,00", "kostet 660 Euro") and B._steht("1.250,50", "sind 1.250,50 Euro")


def test_gramme_der_entwicklungssaetze_werden_erkannt():
    fremd = B.fremde_saetze()
    assert fremd and B.gramme("Position 1: 4 Stück zu 120 Euro, Position 2: 12 Stück zu 35 Euro") & fremd
    assert not B.gramme("Die Rechnung von Kanzlei Sommer lautet auf 1.200 Euro netto") & fremd


def test_tokenisierung_maskiert_alles_ausser_dem_zielschritt():
    import vyvy_adapter_train as V

    class Tok:
        def apply_chat_template(self, messages, add_generation_prompt=False, tokenize=False):
            t = "".join(f"<{m['role']}>{m['content']}<ende>" for m in messages)
            return t + ("<assistant>" if add_generation_prompt else "")

        def __call__(self, text, add_special_tokens=False):
            return {"input_ids": [ord(c) for c in text]}

    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "Frage"}, {"role": "assistant", "content": '{"aktion":"antwort"}'}]
    class Tok1(Tok):
        def apply_chat_template(self, messages, add_generation_prompt=False, tokenize=False):
            if add_generation_prompt:
                return "".join(f"<{m['role']}>{m['content']}<ende>" for m in messages) + "<assistant>"
            return "".join(f"<{m['role']}>{m['content']}<ende>" for m in messages[:-1]) + f"<model>{messages[-1]['content']}<ende>"

    assert V.tokenisiere(Tok1(), msgs, 400) is None  # die Vorlage schreibt das Rollenwort beim vollen Text anders als beim Prompt: Maske unsicher, Beispiel verworfen

    class Tok2(Tok):
        def apply_chat_template(self, messages, add_generation_prompt=False, tokenize=False):
            if add_generation_prompt:
                return "".join(f"<{m['role']}>{m['content']}<ende>" for m in messages) + "<assistant>"
            return "".join(f"<{m['role']}>{m['content']}<ende>" for m in messages[:-1]) + f"<assistant>{messages[-1]['content']}<ende>"

    t = V.tokenisiere(Tok2(), msgs, 400)
    aktiv = "".join(chr(i) for i, l in zip(t["input_ids"], t["labels"]) if l != -100)
    assert aktiv == '{"aktion":"antwort"}<ende>' and V.tokenisiere(Tok2(), msgs, 20) is None


def test_zielmodule_nur_textdecoder():
    torch = pytest.importorskip("torch")

    import vyvy_adapter_train as V

    class M(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.language_model = torch.nn.ModuleDict({"layers": torch.nn.ModuleDict({"0": torch.nn.ModuleDict({"q_proj": torch.nn.Linear(2, 2), "norm": torch.nn.LayerNorm(2)})})})
            self.vision_tower = torch.nn.ModuleDict({"layers": torch.nn.ModuleDict({"0": torch.nn.ModuleDict({"q_proj": torch.nn.Linear(2, 2)})})})
    assert V.zielmodule(M()) == ["language_model.layers.0.q_proj"]


def test_antwortbereich_haelt_nur_die_logits_der_antwort():
    import vyvy_adapter_train as V

    assert V.antwortbereich([-100, -100, -100, 7, 8, 9]) == (3, 4)  # die Logits an den Stellen 2 bis 5 sagen die Zielzeichen 3 bis 5 voraus
    with pytest.raises(ValueError):
        V.antwortbereich([-100, 5, -100, 6])
