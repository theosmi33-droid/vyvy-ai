"""The teacher synthesis stops by itself inside its kernel limit: rounds of 736 requests ran out of the 240 minutes twice and delivered nothing."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))

import synthesize  # noqa: E402


class Clock:
    def __init__(self, step: float) -> None:
        self.t, self.step = 0.0, step

    def __call__(self) -> float:
        now = self.t
        self.t += self.step
        return now


def test_every_batch_runs_when_there_is_time_and_the_loop_ends_at_the_first_batch_after_the_deadline():
    reqs = list(range(50))
    assert [s for s, _ in synthesize.batches_within(reqs, 12, until=1e12)] == [0, 12, 24, 36, 48]
    started = list(synthesize.batches_within(reqs, 12, until=2.5, clock=Clock(1.0)))  # clock reads 0, 1, 2, then 3 >= 2.5
    assert [s for s, _ in started] == [0, 12, 24] and started[-1][1] == reqs[24:36]
    assert list(synthesize.batches_within(reqs, 12, until=0.0, clock=Clock(1.0))) == []


def test_the_budget_leaves_room_for_the_blind_check_inside_the_240_minute_kernel():
    assert synthesize.DEFAULT_BUDGET_MIN + 10 <= 240  # models load inside the budget; ten minutes for the kernel's own start and the upload
    assert synthesize.CHECK_RESERVE_MIN >= 15
    assert synthesize.DEFAULT_BUDGET_MIN - synthesize.CHECK_RESERVE_MIN > 120, "generation must keep most of the budget"


def test_the_measured_rate_shows_why_a_full_round_could_not_fit():
    # 736 Qwen requests at the measured 12 requests per 245 s need more than the 240 minutes alone (issues 32 and 34: killed at 492 and 528 requests)
    assert 736 / 12 * 245 / 60 > 240 - 10
