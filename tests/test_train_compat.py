"""Die Warm-up-Einstellung des Trainings folgt der Version von Transformers (Befund der Cloud-Vorprüfung: warmup_ratio ist in Transformers 5 entfernt)."""

from __future__ import annotations

from tools.router_train import train as T


def test_the_ratio_goes_to_the_name_the_installed_version_knows():
    assert T.warmup_kwargs({"warmup_ratio", "warmup_steps", "learning_rate"}) == {"warmup_ratio": 0.05}
    assert T.warmup_kwargs({"warmup_steps", "learning_rate"}) == {"warmup_steps": 0.05}
