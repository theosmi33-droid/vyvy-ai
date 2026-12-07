import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import spec_bench as sb  # noqa: E402


def row(text, n, ms, drafted=None, accepted=None):
    return {"text": text, "predicted_n": n, "predicted_ms": ms, "prompt_n": 50, "prompt_ms": 1000.0, "draft_n": drafted, "draft_accepted": accepted, "wall_s": ms / 1000 + 1}


def test_only_emitted_tokens_are_counted_and_rejected_drafts_never_add_speed():
    base = [row("abc", 100, 10000)]  # 10 tokens/s
    spec = [row("abc", 100, 5000, drafted=180, accepted=70)]  # 100 emitted tokens in 5 s, although 180 were drafted
    r = sb.compare(base, spec)
    assert r["base"]["emitted_tokens_per_s"] == 10.0 and r["spec"]["emitted_tokens_per_s"] == 20.0 and r["speedup_emitted_tps"] == 2.0
    assert r["spec"]["acceptance_rate"] == round(70 / 180, 3) and r["identical_answers"] == "1/1"


def test_parity_differences_are_listed_not_hidden():
    r = sb.compare([row("Guten Tag", 10, 1000), row("Hallo", 10, 1000)], [row("Guten Tag", 10, 500), row("Hallo Welt", 10, 500)])
    assert r["identical_answers"] == "1/2" and r["differences"][0]["prompt_index"] == 1
