"""clone_isolation: Auswertungshilfen (die Messung selbst läuft in der Cloud mit dem echten Modell)."""

from __future__ import annotations

from tools.benchmark import clone_isolation as C


def test_the_verdict_names_every_scenario_that_differs_from_the_fresh_reference():
    v = C.verdict("51", {"B": "51", "E": "fünfzig", "F": "51"})
    assert v == {"B": "gleich", "E": "ABWEICHEND", "F": "gleich"}


def test_the_digest_is_stable_and_different_for_different_texts():
    assert C.digest("a") == C.digest("a") and C.digest("a") != C.digest("b") and len(C.digest("a")) == 12
