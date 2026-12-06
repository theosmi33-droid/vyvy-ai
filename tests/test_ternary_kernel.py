"""The packed ternary kernel: layout, exact parity with NumPy, and the speed benchmark runs (needs gcc and NumPy; skipped otherwise)."""

import shutil
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
if shutil.which("gcc") is None:
    pytest.skip("no gcc", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research" / "kernels"))
import bench_ternary as bt  # noqa: E402


def test_the_packing_stores_two_bits_per_weight_and_round_trips():
    w = np.random.default_rng(1).integers(-1, 2, size=(3, 256), dtype=np.int8)
    packed = bt.pack(w)
    assert packed.shape == (3, 64) and packed.nbytes * 8 / w.size == 2.0
    g = packed.reshape(3, 2, 32)
    back = np.stack([(g >> (2 * k)) & 3 for k in range(4)], axis=2).reshape(3, 256).astype(np.int8) - 1
    assert np.array_equal(back, w)


def test_the_kernels_equal_numpys_exact_integer_product():
    res = bt.run([(64, 128), (130, 256), (896, 896)], repeats=1)
    assert all(r["parity_reference_equals_numpy"] for r in res["rows"])
    if res["avx2_built"]:
        assert all(r["parity_avx2_equals_numpy"] for r in res["rows"])
    assert all(r["bits_per_weight"] == 2.0 for r in res["rows"])
