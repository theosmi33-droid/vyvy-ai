"""Conditions of a plan, decided by code.

A step of a plan may carry a guard (`when`): a reference to an earlier result, a comparison and a number. The model says WHICH step depends on WHICH result; the code reads the result and decides whether
the step runs. The model therefore may name both branches of "if yes, A, otherwise B" in one plan and does not have to decide anything about the result.

No expression language and no `eval`: a guard is data of exactly three fields, the operators are a closed list, the operand is a number read from the full result of an earlier step (a list counts as its length).
A guard that cannot be evaluated (the step it refers to is missing or failed, the value is not a number) is not "false": it is reported as unresolved and goes back to the plan.
"""

from __future__ import annotations

import json
import operator
import re
from decimal import Decimal, InvalidOperation

OPS = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le, "eq": operator.eq, "ne": operator.ne}
REF = re.compile(r"^\$s(\d{1,2})\.([a-z_]{1,20})$")
COUNT_WORDS = {"count", "anzahl", "total", "length", "size", "n"}
_NUMBER = re.compile(r"^-?\d{1,12}([.,]\d{1,4})?$")

TRUE, FALSE, UNRESOLVED = "true", "false", "unresolved"
NEGATED = {"gt": "lte", "gte": "lt", "lt": "gte", "lte": "gt", "eq": "ne", "ne": "eq"}


def branch_defects(branch) -> list[str]:
    """Structural defects of a branch that need no knowledge of the goal: the same call in both groups (it would run in every case, so the condition decides nothing for it), or a branch without any step."""
    if not isinstance(branch, dict):
        return []
    key = lambda x: json.dumps([x.get("name"), x.get("args") or {}], sort_keys=True) if isinstance(x, dict) else ""  # noqa: E731
    yes, no = [key(x) for x in branch.get("yes") or []], [key(x) for x in branch.get("no") or []]
    out = []
    if set(yes) & set(no) - {""}:
        out.append("same_step_in_both_groups")
    if not yes and not no:
        out.append("no_step_in_any_group")
    return out


def compile_branch(branch, steps: list) -> list | None:
    """The plan form for "if yes, A, otherwise B": {"on": "$sN.key", "op", "value", "yes": [steps], "no": [steps]}. The model names the result, the comparison and the two groups of steps once; the code turns it into steps with
    guards (the `no` group gets the negated comparison). Returns the steps to run (the probe steps first, then the guarded ones) or None when the branch is not well formed."""
    if not isinstance(branch, dict):
        return None
    when = {"ref": branch.get("on"), "op": branch.get("op"), "value": branch.get("value")}
    if check_shape(when):
        return None
    m = REF.match(when["ref"].strip())
    probes = int(m.group(1))  # the steps up to the one the comparison reads stay as they are
    groups = [x for k in ("yes", "no") for x in (branch.get(k) or []) if isinstance(x, dict)]

    def covered(x: dict) -> bool:
        """The step is a group step said again: same tool, and its arguments are the group's or fewer (measured: run 48978236173, `time_sum` without a period in steps and with one in yes)."""
        a = x.get("args") or {}
        return any(g.get("name") == x.get("name") and all(g.get("args", {}).get(k) == v for k, v in a.items()) for g in groups)

    out = [x for i, x in enumerate(steps) if i < probes or not covered(x)]
    for key, op in (("yes", when["op"]), ("no", NEGATED[when["op"]])):
        for x in branch.get(key) or []:
            if isinstance(x, dict):
                out.append({**{k: v for k, v in x.items() if k != "when"}, "when": {**when, "op": op}})
    return out


def _number(v) -> Decimal | None:
    if isinstance(v, bool):
        return Decimal(int(v))
    if isinstance(v, (list, tuple, dict)):
        return Decimal(len(v))
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    if isinstance(v, str) and _NUMBER.match(v.strip()):
        return Decimal(v.strip().replace(",", "."))
    return None


def operand(ref: str, results: dict) -> Decimal | None:
    """The number the reference `$sN.key` stands for. `key_count` also reads a list `key` (the planner sees `tasks_count` in the digest, the full result holds `tasks`)."""
    m = REF.match((ref or "").strip())
    if not m:
        return None
    res = results.get(int(m.group(1)))
    if res is None:
        return None
    data = res.data or {}
    if (not res.ok or res.abstain) and not data:  # a search without a hit says "nothing found" WITH an empty list (a count of 0); an abstention for a missing detail carries no data and decides nothing
        return None
    key = m.group(2)
    if key in data:
        return _number(data[key])
    if key.endswith("_count") and key[:-6] in data:
        return _number(data[key[:-6]])
    if key in COUNT_WORDS or key.endswith("_count"):  # a count under a name the tool does not use ("count", "overdue_count"): the result's one list says what is meant; two lists or none: unresolved
        lists = [v for v in data.values() if isinstance(v, (list, tuple))]
        if len(lists) == 1:
            return Decimal(len(lists[0]))
    return None


def refers_forward(when, own_index: int) -> bool:
    """A guard may only refer to an EARLIER step; a step that points at itself or at a later one cannot be decided."""
    m = REF.match(str((when or {}).get("ref", "")).strip()) if isinstance(when, dict) else None
    return bool(m) and int(m.group(1)) >= own_index


def check_shape(when) -> str:
    """"" when the guard has the shape {"ref": "$sN.key", "op": <operator>, "value": <number>}; otherwise a code."""
    if not isinstance(when, dict) or set(when) != {"ref", "op", "value"}:
        return "condition_invalid"
    if not isinstance(when["ref"], str) or not REF.match(when["ref"].strip()):
        return "condition_invalid"
    if when["op"] not in OPS or _number(when["value"]) is None:
        return "condition_invalid"
    return ""


def evaluate(when, results: dict) -> str:
    """TRUE, FALSE or UNRESOLVED; never raises."""
    if check_shape(when):
        return UNRESOLVED
    left, right = operand(when["ref"], results), _number(when["value"])
    if left is None or right is None:
        return UNRESOLVED
    try:
        return TRUE if OPS[when["op"]](left, right) else FALSE
    except InvalidOperation:  # pragma: no cover - Decimal comparison does not raise for finite numbers
        return UNRESOLVED
