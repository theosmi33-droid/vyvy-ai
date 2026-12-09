"""Test defaults. The deterministic fast path (VYVY_FAST) is on in the product; the existing engine tests describe the MODEL path (what the engine does with a model's route, failure and refusal), so they run with
the fast path off. The fast path has its own tests (tests/test_fast_path.py) and is measured over all case sets by tools/fast_path_coverage.py and in the qualification runs."""

import os

os.environ.setdefault("VYVY_FAST", "0")
