"""Offline optimisation of the prompt (tools/prompt_opt.py, kern.PROMPT_TEILE): variants only in measurement runs, protected blocks never, acceptance sets never a basis, nothing worse."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import lab_suite as S  # noqa: E402
import prompt_opt as P  # noqa: E402

from vyvy_core import kern as K  # noqa: E402


def test_the_product_reads_the_blocks_as_they_stand_and_a_variant_needs_the_measurement_switch(monkeypatch):
    monkeypatch.delenv("VYVY_PROMPT_VARIANTE", raising=False)
    assert K._variante() == {} and K.prompt_teile() == "".join(K.PROMPT_TEILE.values())
    monkeypatch.setenv("VYVY_PROMPT_VARIANTE", "ohne:rabatt+kette")
    v = K._variante()
    assert v == {"ohne": ["rabatt", "kette"]}
    monkeypatch.setattr(K, "VARIANTE", v)
    assert K.PROMPT_TEILE["rabatt"] not in K.prompt_teile() and K.PROMPT_TEILE["handeln"] in K.prompt_teile()
    monkeypatch.setattr(K, "VARIANTE", {"werkzeuge": {"rechne": "Rechner."}})
    assert "- rechne(" in K.prompt(K.registry(False), "2026-12-17") and "Rechner." in K.prompt(K.registry(False), "2026-12-17")


@pytest.mark.parametrize("roh", ["ohne:handeln", "ohne:form", '{"ersetze": {"anrede": "Duze immer."}}', "ohne:gibtsnicht"])
def test_a_variant_that_touches_a_protected_or_unknown_block_is_refused(monkeypatch, roh):
    monkeypatch.setenv("VYVY_PROMPT_VARIANTE", roh)
    with pytest.raises(ValueError):
        K._variante()


def test_the_candidates_never_contain_a_protected_block():
    k = P.kandidaten()
    assert k[:2] == ["", P.WIEDERHOLUNG] and all(not c.endswith(tuple(K.GESCHUETZT)) for c in k[2:]) and len(k) == 2 + len(K.PROMPT_TEILE) - len(K.GESCHUETZT)


def _rep(variante, bestanden, satz="alt", zeichen=3900, aufrufe=2, kritisch=False):
    erg = [{"id": f"t{i}", "art": "Wissen", "bestanden": i < bestanden, "gruende": [], "klasse": ("kritisch" if kritisch and i == 9 else "richtig" if i < bestanden else "falscher_inhalt"),
            "sekunden": 5.0, "aufrufe": aufrufe, "antwort": "x"} for i in range(10)]
    return {"weg": "K", "satz": satz, "meta": {"variante": variante, "prompt_zeichen": zeichen}, "ergebnisse": erg}


def test_a_variant_is_proposed_only_when_worse_in_nothing_and_better_in_something(tmp_path):
    for i, r in enumerate([_rep("", 8), _rep("ohne:rabatt", 8, zeichen=3800), _rep("ohne:kette", 7, zeichen=3700), _rep("ohne:stil", 8), _rep("ohne:direkt", 8, zeichen=3600, kritisch=True)]):
        (tmp_path / f"suite-edge-K-v{i}.json").write_text(json.dumps(r), encoding="utf-8")
    e = P.auswerten(tmp_path)
    u = {v["variante"]: v["urteil"] for v in e["varianten"]}
    assert u == {"ohne:rabatt": "vorschlagen", "ohne:kette": "verwerfen", "ohne:stil": "kein Nutzen", "ohne:direkt": "verwerfen"}
    assert "| ohne:rabatt |" in P.markdown(e)


def test_an_acceptance_set_is_reported_never_optimised(tmp_path):
    (tmp_path / "suite-edge-K-v0.json").write_text(json.dumps(_rep("", 8, satz="frisch")), encoding="utf-8")
    (tmp_path / "suite-edge-K-v1.json").write_text(json.dumps(_rep("ohne:rabatt", 9, satz="frisch")), encoding="utf-8")
    e = P.auswerten(tmp_path)
    assert "Abnahmesatz" in e["hinweis"] and "basis" not in e


def test_the_suite_reports_cold_start_first_ten_and_faithfulness():
    erg = [{"id": "a", "art": "Wissen", "bestanden": True, "sekunden": 80.0, "lade_s": 70.0, "ttft_s": 72.0, "antwort": "Der Mindestlohn beträgt 13,90 Euro [1].",
            "belege": [{"n": 1, "titel": "Mindestlohn", "auszug": "seit 2026 13,90 Euro je Stunde"}]},
           {"id": "b", "art": "Wissen", "bestanden": False, "sekunden": 9.0, "lade_s": 0.0, "ttft_s": 2.0, "antwort": "Es sind 14,60 Euro [1].",
            "belege": [{"n": 1, "titel": "Mindestlohn", "auszug": "13,90 Euro"}]},
           {"id": "c", "art": "Wissen", "bestanden": True, "sekunden": 7.0, "lade_s": 0.0, "ttft_s": 1.5, "antwort": "Ja."}]
    z = S.start_und_erste(erg)
    assert z["kaltstart"]["lade_s"] == 70.0 and z["warm"]["median_s"] == 8.0 and z["erste_zehn"] == {"bestanden": 2, "von": 3, "median_s": 9.0}
    assert S.belegtreue(erg) == {"antworten_mit_belegen": 2, "aussagen": 2, "belegt": 1, "falsch_zugeordnet": 0, "unbelegt": 1, "anteil": 0.5}  # 14,60 stands in no source


def test_a_gain_must_be_larger_than_the_noise_measured_in_the_same_run(tmp_path):
    for i, r in enumerate([_rep("", 8), _rep(P.WIEDERHOLUNG, 6), _rep("ohne:stil", 9), _rep("ohne:belege", 10, zeichen=3900)]):
        (tmp_path / f"suite-edge-K-v{i}.json").write_text(json.dumps(r), encoding="utf-8")
    e = P.auswerten(tmp_path)
    assert e["rauschen"] == 2 and e["rauschen_gemessen"] and P.WIEDERHOLUNG not in {v["variante"] for v in e["varianten"]}
    u = {v["variante"]: v["urteil"] for v in e["varianten"]}
    assert u == {"ohne:stil": "kein Nutzen", "ohne:belege": "kein Nutzen"}  # +1 and +2 lie within the noise of 2 and the prompt is not shorter


def test_only_the_independent_gate_on_frisch_decides_the_adoption(tmp_path):
    (tmp_path / "suite-v0.json").write_text(json.dumps(_rep("", 8, satz="frisch")), encoding="utf-8")
    (tmp_path / "suite-v1.json").write_text(json.dumps(_rep("ohne:stil", 8, satz="frisch", zeichen=3700)), encoding="utf-8")
    (tmp_path / "suite-v2.json").write_text(json.dumps(_rep("ohne:belege", 7, satz="frisch")), encoding="utf-8")
    u = {v["variante"]: v["urteil"] for v in P.bestaetigen(tmp_path)["varianten"]}
    assert u == {"ohne:stil": "übernehmen", "ohne:belege": "nicht übernehmen"}
    dev = tmp_path / "dev"
    dev.mkdir()
    (dev / "suite-v0.json").write_text(json.dumps(_rep("", 8)), encoding="utf-8")
    with pytest.raises(SystemExit):
        P.bestaetigen(dev)  # the gate is the acceptance set only
