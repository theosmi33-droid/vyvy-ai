"""find_leaks skips a pair by an upper bound; it must give the verdict of comparing every pair."""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_holdout_leak as lock  # noqa: E402

WORDS = ("termin", "morgen", "heute", "mail", "aufgabe", "neue", "offen", "was", "hab", "ich", "noch", "bitte",
         "mal", "doch", "eigentlich", "kalender", "zeig", "mir", "alle", "frau", "lindner", "projekt", "ziel")


def brute(train: list[tuple[str, str]], holdout: list[dict], threshold: float) -> set[tuple[str, str]]:
    found = set()
    for where, text in train:
        t = lock.normalise(text)
        for h in holdout:
            n = lock.normalise(h["text"])
            chars, words = lock.similarity(t, n)
            if max(chars, words) >= threshold or lock.without_fillers(t) == lock.without_fillers(n):
                found.add((where, h["id"]))
    return found


def sentence(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(0, 7)))


def test_the_bound_gives_the_verdict_of_comparing_every_pair() -> None:
    rng = random.Random(20261203)
    holdout = [{"id": f"h{i}", "text": sentence(rng)} for i in range(40)]
    train = [(f"t:{i}", sentence(rng)) for i in range(160)]
    # near copies in both directions and with fillers, so the set is not only far pairs
    for i in range(20):
        base = holdout[i]["text"]
        train.append((f"c:{i}", base + " bitte"))
        train.append((f"d:{i}", base[: max(1, len(base) - 3)]))
    for threshold in (0.6, 0.8, 0.9):
        got = {(x["train"], x["holdout"]) for x in lock.find_leaks(train, holdout, threshold)}
        assert got == brute(train, holdout, threshold), threshold
        assert got, "the set must contain leaks, or the comparison proves nothing"


def test_two_empty_sentences_are_the_same_sentence() -> None:
    assert lock.find_leaks([("t", "?!")], [{"id": "h", "text": "..."}], 0.8)
