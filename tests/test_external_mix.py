"""Externe Trainingsmischung: nur in die Trainingszeilen, nie in die Validierung; Zeilen der Abnahmesuiten fallen heraus; Katalog und Zielzeile sind vollständig."""

from __future__ import annotations

import json

from tools.router_train import generate as G
from tools.router_train import train as T


def mix_file(tmp_path, utts):
    f = tmp_path / "mix.jsonl"
    f.write_text("\n".join(json.dumps({"utterance": u, "target": "decline|nicht_unterstuetzt", "group": "ext_massive_unsupported_action"}) for u in utts) + "\n", encoding="utf-8")
    return f


def test_external_rows_get_a_catalog_and_the_acceptance_utterances_are_dropped(tmp_path):
    f = mix_file(tmp_path, ["lösche mein geschäftstreffen am mittwoch", "stand up am freitag entfernen"])
    rows = G.external_samples(f, 1, exclude={G.normalise("stand up am freitag entfernen")})
    assert len(rows) == 1 and rows[0]["target"] == "decline|nicht_unterstuetzt" and rows[0]["catalog"] and rows[0]["split"] == "train" and rows[0]["earlier"] == ""


def test_the_mix_goes_into_train_only_and_the_validation_rows_stay_the_same(tmp_path):
    f = mix_file(tmp_path, [f"lösche termin nummer {i}" for i in range(7)])
    tr0, va0, _ = T.build_datasets(30, 10, 1)
    tr1, va1, h1 = T.build_datasets(30, 10, 1, str(f))
    assert len(tr1) == len(tr0) + 7 and va1 == va0
    assert h1["train"]["samples"] == len(tr1)


def test_the_kernel_script_carries_the_external_path_and_refuses_a_path_outside_research_data(tmp_path):
    from tools.router_train import kaggle_job as K

    sha = "a" * 40
    K.write(tmp_path / "j", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0, "research/data/massive_de_train_mix_v1.jsonl")
    text = (tmp_path / "j" / "script.py").read_text(encoding="utf-8")
    assert '"research/data/massive_de_train_mix_v1.jsonl"' in text and '"--external", SRC + "/" + EXTERNAL' in text
    for bad in ("../secret.jsonl", "/etc/passwd", "research/data/x.json", "research/data/../x.jsonl"):
        try:
            K.write(tmp_path / "k", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0, bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    K.write(tmp_path / "e", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0, "")
    e = (tmp_path / "e" / "script.py").read_text(encoding="utf-8")
    assert 'EXTERNAL, OPTIM, PRECISION = ' in e and '"--optim", OPTIM' in e and '"adamw_torch"' in e
    assert '"--precision", PRECISION' in e and '"fp16"' in e


def test_the_precision_is_fp16_or_fp32(tmp_path):
    import pytest
    from tools.router_train import kaggle_job as K
    sha = "a" * 40
    K.write(tmp_path / "p", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0, "", "adamw_torch", "fp32")
    assert '"fp32"' in (tmp_path / "p" / "script.py").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        K.write(tmp_path / "q", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0, "", "adamw_torch", "bf16")


def test_the_optimizer_is_one_of_two_known_names(tmp_path):
    from tools.router_train import kaggle_job as K

    sha = "a" * 40
    K.write(tmp_path / "a", "owner", "o/r", sha, "Qwen/Qwen3-0.6B", sha, "vyvy-test", 100, 1.0, "", "adafactor")
    assert '"adafactor"' in (tmp_path / "a" / "script.py").read_text(encoding="utf-8")
    try:
        K.write(tmp_path / "b", "owner", "o/r", sha, "Qwen/Qwen3-0.6B", sha, "vyvy-test", 100, 1.0, "", "sgd; rm")
    except ValueError:
        return
    raise AssertionError("unbekannter Optimierer angenommen")


def test_the_kernel_script_uses_one_gpu(tmp_path):
    from tools.router_train import kaggle_job as K

    sha = "a" * 40
    K.write(tmp_path / "g", "owner", "o/r", sha, "ibm-granite/granite-4.0-350m", sha, "vyvy-test", 100, 1.0)
    text = (tmp_path / "g" / "script.py").read_text(encoding="utf-8")
    assert text.index('CUDA_VISIBLE_DEVICES"] = "0"') < text.index("subprocess") + 400 and text.index('CUDA_VISIBLE_DEVICES"] = "0"') < text.index("train.py")  # set before anything imports torch
