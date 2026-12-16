"""Operating modes of the SAME model file: PERFORMANCE (repacked weights, the originals mapped next to them) and LOW_RAM (`-lm none`: no mapping of the file, the repacked weights alone, 1 to 2 GB less memory
and measured as fast: E-125, `--no-repack` was rejected, it costs a fifth of the speed). The product starts in the STANDARD mode: LOW_RAM wherever the profile has measured figures for it (the duplicate copy of the
weights is removed), PERFORMANCE otherwise; `auto` chooses by the host's memory and is for measurements.

The mode is chosen at the start or at a controlled restart, from what the host can give, never in the middle of a request and never on a guess: a mode without a measured memory figure for the profile is
never chosen automatically (the figures come from core/runtime_modes.json, measured in E-120). The conversation state lives in the application process, so a restart of the model server keeps what the person
said; only the server's prompt cache is lost. The base arguments of the operating profile stay checked by `operating_profile.assert_unchanged`; the mode only appends its own recorded flags.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "core" / "runtime_modes.json"
MB = 1_000_000


@dataclass(frozen=True)
class Choice:
    mode: str
    reason: str
    measured: bool


def load(path: Path = FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def flags(mode: str, path: Path = FILE) -> list[str]:
    modes = load(path)["modes"]
    if mode not in modes:
        raise ValueError(f"unbekannter Betriebsmodus {mode!r}")
    return list(modes[mode]["extra_flags"])


def standard(profile_id: str, path: Path = FILE) -> Choice:
    """The mode the product starts in: LOW_RAM when the profile has measured figures for both modes (no second copy of the weights, no measured loss of speed or quality), else PERFORMANCE."""
    if load(path)["measured_ai_total_mb"].get(profile_id):
        return Choice("low_ram", "Standard: keine zweite Kopie der Gewichte (gemessen gleich schnell, 1 bis 2 GB weniger Speicher)", True)
    return Choice("performance", "keine gemessenen Speicherwerte für dieses Profil: der Standardmodus bleibt", False)


def choose(profile_id: str, host_ram_bytes: int, available_bytes: int | None, ai_budget_bytes: int, target_system_ram_bytes: int, path: Path = FILE) -> Choice:
    """PERFORMANCE when the rest of the machine keeps its reserve with it; LOW_RAM when it does not and the profile has measured figures for both modes; otherwise PERFORMANCE with the reason, never a guess.
    reserve = what the class leaves to the system and the office software (target system memory minus AI budget, an assumption that is still to be measured on target hardware)."""
    doc = load(path)
    fig = doc["measured_ai_total_mb"].get(profile_id)
    reserve = target_system_ram_bytes - ai_budget_bytes
    if not fig:
        return Choice("performance", "keine gemessenen Speicherwerte für dieses Profil: der Standardmodus bleibt", False)
    perf, low = fig["performance"] * MB, fig["low_ram"] * MB
    rest_perf = host_ram_bytes - perf
    if rest_perf >= reserve and (available_bytes is None or available_bytes >= perf + 300 * MB):
        return Choice("performance", f"Rest {rest_perf // MB} MB bleibt über der Reserve {reserve // MB} MB", True)
    if host_ram_bytes - low > rest_perf:
        why = f"Rest mit PERFORMANCE nur {rest_perf // MB} MB (Reserve {reserve // MB} MB)" if rest_perf < reserve else f"verfügbarer Speicher {((available_bytes or 0) // MB)} MB reicht nicht für PERFORMANCE"
        return Choice("low_ram", why, True)
    return Choice("performance", "LOW_RAM brächte keinen Gewinn", True)
