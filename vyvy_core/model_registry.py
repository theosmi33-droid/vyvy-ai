"""Vyvy Model Registry: roles instead of model names (owner decision 09.12.2026).

The engine asks for a ROLE per hardware class and gets a package and a profile of core/model_packs.json; it never names a model. STABLE is only ever filled by `promote` with the id of an INDEPENDENT acceptance:
an evaluation on development data is no basis for it. The fallback is the last compatible release (or, before the first acceptance, the reference package, said so in the answer). Every change is appended to
`history`, nothing is overwritten, and `rollback` restores the fallback as STABLE. The registry is a file that travels with the model package; nothing here needs a server.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "core" / "model_registry.json"
ROLES = ("stable", "candidate", "challenger", "fallback", "archived")


def load(path: Path = PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _ref(x) -> tuple[str, str] | None:
    return (x["pack"], x["profile"]) if isinstance(x, dict) and x.get("pack") else None


def freeze_problems(reg: dict, today: dt.date | None = None) -> list[str]:
    """While the development freeze is active (`freeze.until`), the roles of the registry must still match the frozen base: MAIN (candidate) and FALLBACK per class as decided, no challenger. A change of the base
    is a decision of the owner: it needs the freeze entry to be changed on purpose (and DECISIONS.md to say why), never a side effect of a measurement or a market report."""
    fz = reg.get("freeze")
    if not fz or fz.get("superseded"):  # owner decision 19.12.2026: the frozen base is void (strategy change to the EU cloud); `until` and `base` stay as history
        return []
    today = today or dt.date.today()
    if today > dt.date.fromisoformat(fz["until"]):
        return []
    bad = []
    for cls, base in fz["base"].items():
        roles = reg["classes"].get(cls, {})
        cand = (roles.get("candidate") or {}).get("pack")
        stable = (roles.get("stable") or {}).get("pack")
        fb = (roles.get("fallback") or {}).get("pack")
        if (stable or cand) != base["main"]:
            bad.append(f"{cls}: MAIN {stable or cand!r} weicht vom Entwicklungsfreeze ab ({base['main']!r}, bis {fz['until']})")
        if stable is None and fb != base["fallback"]:
            bad.append(f"{cls}: FALLBACK {fb!r} weicht vom Entwicklungsfreeze ab ({base['fallback']!r})")
        if roles.get("challenger"):
            bad.append(f"{cls}: Herausforderer im Entwicklungsfreeze (nur mit begründeter Ausnahme in DECISIONS.md und geändertem Freeze-Eintrag)")
    return bad


def validate(reg: dict, packs: dict) -> list[str]:
    """Every referenced package exists and has a file for its profile; the fallback and the stable entry are fully pinned; no package is in two roles of one class; a stable entry names its acceptance."""
    bad = []
    for cls, roles in reg["classes"].items():
        if roles.get("planned"):  # a planned cloud class has no roles before the first EU GPU run: filling one is a decision with a measurement, not a side effect
            bad += [f"{cls}: geplante Klasse darf noch keine Rolle {role} tragen" for role in ROLES if roles.get(role)]
            continue
        seen: dict[tuple, str] = {}
        for role in ROLES:
            val = roles.get(role)
            items = val if isinstance(val, list) else ([val] if val else [])
            for it in items:
                r = _ref(it)
                if r is None:
                    bad.append(f"{cls}/{role}: Eintrag ohne Paket")
                    continue
                pk = packs.get(r[0])
                if pk is None or r[1] not in pk.files:
                    bad.append(f"{cls}/{role}: {r[0]}/{r[1]} nicht in den Modellpaketen")
                    continue
                if not profile_of(cls, r[1]):
                    bad.append(f"{cls}/{role}: Profil {r[1]} gehört nicht zur Klasse")
                if r in seen and role != "archived" and seen[r] != "archived":
                    bad.append(f"{cls}: {r[0]}/{r[1]} in zwei Rollen ({seen[r]}, {role})")
                seen.setdefault(r, role)
                if role in ("stable", "fallback") and (len(pk.revision) != 40 or len(pk.runtime.get("commit", "")) != 40):
                    bad.append(f"{cls}/{role}: {r[0]} ist nicht vollständig festgelegt (Revision der Gewichte und Laufzeit-Commit)")
        st = roles.get("stable")
        if st and not st.get("acceptance"):
            bad.append(f"{cls}/stable: ohne Kennung der unabhängigen Abnahme")
        if not roles.get("fallback") and not roles.get("stable"):
            bad.append(f"{cls}: kein Rückfall")
    return bad + freeze_problems(reg)


def profile_of(cls: str, profile: str) -> bool:
    """A profile belongs to a class when it is the class name or starts with it plus a variant suffix (`edge-4gb`, `edge-4gb-q8_0`)."""
    return profile == cls or profile.startswith(cls + "-")


def active(reg: dict, cls: str) -> dict:
    """What the product runs in this class: STABLE when there is one, otherwise the FALLBACK, and then `accepted` is False (development state, said in every answer)."""
    roles = reg["classes"][cls]
    if roles.get("planned"):
        raise ValueError(f"{cls}: geplante Cloud-Klasse ohne Rollen (erst nach dem ersten EU-GPU-Lauf)")
    if roles.get("stable"):
        return {**roles["stable"], "role": "stable", "accepted": True}
    return {**roles["fallback"], "role": "fallback", "accepted": False}


def _take(roles: dict, role: str) -> dict:
    val = roles.get(role)
    if isinstance(val, list):
        if not val:
            raise ValueError(f"{role}: leer")
        return val[0]
    if not val:
        raise ValueError(f"{role}: leer")
    return val


def _clear(roles: dict, role: str, entry: dict) -> None:
    if isinstance(roles.get(role), list):
        roles[role] = [x for x in roles[role] if not (x["pack"] == entry["pack"] and x["profile"] == entry["profile"])]
    else:
        roles[role] = None


def promote(reg: dict, cls: str, source_role: str, target_role: str, *, acceptance: str | None = None, evidence: str = "", today: dt.date | None = None) -> dict:
    """A new registry in which the package of `source_role` stands in `target_role` (returns a copy). STABLE needs the id of an independent acceptance; the former STABLE becomes FALLBACK (keeping its
    acceptance), the former FALLBACK is archived."""
    if target_role not in ROLES or source_role not in ROLES or target_role == "archived":
        raise ValueError("unbekannte oder nicht erlaubte Rolle")
    if target_role == "stable" and not acceptance:
        raise ValueError("STABLE braucht die Kennung einer unabhängigen Abnahme: Entwicklungsdaten genügen nie")
    day = (today or dt.date.today()).isoformat()
    new = copy.deepcopy(reg)
    roles = new["classes"][cls]
    entry = {k: v for k, v in _take(roles, source_role).items() if k not in ("blocked", "state")}
    _clear(roles, source_role, entry)
    if target_role == "stable":
        if roles.get("fallback"):
            roles.setdefault("archived", []).append({**roles["fallback"], "reason": f"als Rückfall ersetzt am {day}"})
        if roles.get("stable"):
            roles["fallback"] = dict(roles["stable"])
        roles["stable"] = {**entry, "acceptance": acceptance}
    elif target_role == "challenger":
        roles.setdefault("challenger", []).append(entry)
    else:
        roles[target_role] = entry
    new["version"] = reg["version"] + 1
    new["history"].append({"version": new["version"], "date": day, "class": cls, "from": source_role, "to": target_role, "package": f"{entry['pack']}/{entry['profile']}", "acceptance": acceptance, "evidence": evidence})
    return new


def rollback(reg: dict, cls: str, *, reason: str, today: dt.date | None = None) -> dict:
    """The fallback becomes STABLE again with the acceptance it had; the failed STABLE is archived with the reason. A fallback without an acceptance cannot become STABLE (the product then simply runs on it, unaccepted)."""
    roles = reg["classes"][cls]
    if not roles.get("stable"):
        raise ValueError("kein STABLE: nichts zurückzunehmen (das Produkt läuft schon auf dem Rückfall)")
    fb = roles.get("fallback") or {}
    if not fb.get("acceptance"):
        raise ValueError("der Rückfall hat keine eigene Abnahme: Rücknahme würde eine ungeprüfte Version zu STABLE machen")
    new = copy.deepcopy(reg)
    r = new["classes"][cls]
    failed = r["stable"]
    r.setdefault("archived", []).append({**failed, "reason": f"zurückgenommen: {reason}"})
    r["stable"], r["fallback"] = dict(fb), None
    new["version"] = reg["version"] + 1
    new["history"].append({"version": new["version"], "date": (today or dt.date.today()).isoformat(), "class": cls, "from": "stable", "to": "rollback", "package": f"{failed['pack']}/{failed['profile']}", "reason": reason})
    return new
