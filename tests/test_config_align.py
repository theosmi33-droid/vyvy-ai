"""config_align: Architekturschlüssel der Basis gelten nach dem Training; Buchhaltungsschlüssel bleiben wie gespeichert; ein Schlüssel nur im Gespeicherten bleibt."""

from __future__ import annotations

from tools.router_train import config_align as C

BASE = {"architectures": ["GraniteMoeHybridForCausalLM"], "layer_types": ["attention"] * 3, "hidden_size": 1024, "dtype": "bfloat16", "transformers_version": "4.56.0"}


def test_a_lost_layer_description_is_restored_from_the_base_and_bookkeeping_stays():
    saved = {"architectures": ["GraniteMoeHybridForCausalLM"], "hidden_size": 1024, "dtype": "float32", "transformers_version": "5.27.0", "extra_new_key": 1}
    merged, changed = C.align(BASE, saved)
    assert merged["layer_types"] == ["attention"] * 3 and changed == ["layer_types"]
    assert merged["dtype"] == "float32" and merged["transformers_version"] == "5.27.0" and merged["extra_new_key"] == 1


def test_a_changed_architecture_value_is_taken_from_the_base_and_an_identical_config_changes_nothing():
    merged, changed = C.align(BASE, {**BASE, "hidden_size": 512})
    assert merged["hidden_size"] == 1024 and changed == ["hidden_size"]
    assert C.align(BASE, dict(BASE)) == (BASE, [])
