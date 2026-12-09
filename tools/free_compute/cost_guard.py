"""The zero-cost rule as code (research/ZERO_COST_POLICY.md). Nothing starts when it could cost money: a provider that needs billing or a payment card is blocked, a GitHub runner label is accepted only when
it is on the list of standard runners of a PUBLIC repository (every larger runner, GPU runner or runner group is billed and is refused), a job with a cost other than 0 EUR is refused, and a provider
without a verified statement about its free conditions is not used. The guard decides; it never starts anything itself.
"""

from __future__ import annotations

import re

#: standard GitHub-hosted runners that are free for a public repository (statement and date of verification: research/FREE_COMPUTE_REGISTRY.md). Anything else is refused.
GITHUB_FREE_LABELS = frozenset({
    "ubuntu-latest", "ubuntu-24.04", "ubuntu-22.04", "ubuntu-26.04", "ubuntu-24.04-arm", "ubuntu-22.04-arm", "ubuntu-26.04-arm", "ubuntu-slim",
    "windows-latest", "windows-2025", "windows-2022", "windows-11-arm",
    "macos-latest", "macos-26", "macos-15", "macos-26-intel", "macos-15-intel",
})
#: a label that names a larger (billed) runner, a GPU or a group, whatever else it looks like
_BILLED_MARK = re.compile(r"(?i)(?:\d+-?cores?|-xlarge|-large|-xl\b|-gpu|gpu-|\bgroup:|self-hosted|larger|metal)")


class CostRefused(Exception):
    """The job or the provider could cost money, or its free conditions are not verified."""


def check_runner_label(label: str) -> str:
    """The label itself when it is a free standard runner, else CostRefused."""
    if not isinstance(label, str) or _BILLED_MARK.search(label):
        raise CostRefused(f"Runner-Bezeichnung kann Kosten verursachen: {label!r}")
    if label not in GITHUB_FREE_LABELS:
        raise CostRefused(f"Runner {label!r} steht nicht auf der Liste kostenloser Standardrunner")
    return label


def check_provider(entry: dict) -> dict:
    """The registry entry of a provider when it may be used. Billing or a payment card required, an unverified entry or a status other than `verfuegbar` refuse it."""
    name = entry.get("name", "?")
    if entry.get("billing_required") is not False:
        raise CostRefused(f"{name}: Billing nicht ausgeschlossen (billing_required={entry.get('billing_required')!r})")
    if entry.get("credit_card_required") is not False:
        raise CostRefused(f"{name}: Kreditkarte nicht ausgeschlossen")
    if not entry.get("verified_on"):
        raise CostRefused(f"{name}: freie Bedingungen nicht verifiziert")
    if entry.get("status") != "verfuegbar":
        raise CostRefused(f"{name}: Status {entry.get('status')!r}")
    return entry


def check_job(job: dict, registry: dict[str, dict]) -> dict:
    """The job when provider, runner and cost are acceptable. `job` needs `provider`; a GitHub job lists the runner labels it uses in `runners`; `cost_eur` must be absent or exactly 0."""
    if job.get("cost_eur", 0) != 0:
        raise CostRefused("Job mit Kosten ungleich 0 EUR")
    prov = job.get("provider")
    if prov not in registry:
        raise CostRefused(f"Anbieter {prov!r} nicht im Verzeichnis")
    check_provider(registry[prov])
    if prov == "github-actions":
        for label in job.get("runners") or ([job["runner"]] if job.get("runner") else []):  # the labels the job names itself; the workflow file's own matrix is checked by `guard.py` in the workflow
            check_runner_label(label)
    return job
