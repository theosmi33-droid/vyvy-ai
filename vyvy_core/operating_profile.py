"""Versioned operating profiles: ONE record per qualified way of running ONE model on ONE hardware class, and automatic tuning that stays inside it.

A profile (core/operating_profiles.json) names everything that decides the quality, the speed and the memory of a run, taken from the model packs, the manifests and the qualification runs and
checked against them (`validate`): model revision and file hash, quantisation, runtime commit, chat template and its parameters, context limits, key-value cache format, prompt-cache limits,
the thread and batch values that were QUALIFIED, the measured resource need, operating-system compatibility and the evidence of quality. Nothing in a profile is a guess: what was not measured
says `UNBELEGT` and blocks the release.

Autotuning (`autotune`) chooses ONLY among the qualified values of the profile (threads, micro-batch) for the cores of the machine; every other parameter is fixed. `compose_argv` builds the server command
from the profile and the tuning, `quality_flags` extracts what is quality-relevant from any command line, and `unchanged` compares the two: a command that differs from its profile in a quality-relevant
parameter (quantised file, context, KV cache format, template, reasoning switch, cache limits) is a silent change and is refused (`assert_unchanged`).

Status: `entwicklung` (measured, not accepted), `referenz` (the reference/fallback, measured), `freigegeben` (an independent acceptance exists; needs `acceptance`, a measured Linux compatibility,
the class context target reached and no `UNBELEGT`). This module never sets `freigegeben`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "core" / "operating_profiles.json"
UNBELEGT = "UNBELEGT"
STATUS = ("entwicklung", "referenz", "freigegeben")
REQUIRED = ("id", "class", "role", "status", "model", "quantisation", "runtime", "chat_template", "context", "kv_cache", "prompt_cache", "tuning", "resources", "os_compatibility", "quality_evidence", "acceptance")
TUNABLE = ("-t", "-ub")  # the only values autotuning may change


def load(path: Path = FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _mentions_unknown(x) -> bool:
    return UNBELEGT in json.dumps(x, ensure_ascii=False)


def validate(doc: dict, packs: dict, root: Path = ROOT) -> list[str]:
    """Problems of the profile file: missing fields, a value that contradicts the model pack, the manifest or the profile classes, a release without its preconditions."""
    bad: list[str] = []
    classes = json.loads((root / "core" / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    ids: set[str] = set()
    for p in doc.get("profiles", []):
        i = p.get("id", "?")
        if i in ids:
            bad.append(f"{i}: doppelte Kennung")
        ids.add(i)
        bad += [f"{i}: Feld {k} fehlt" for k in REQUIRED if k not in p]
        if p.get("status") not in STATUS:
            bad.append(f"{i}: Status unzulässig")
        if p.get("class") not in classes:
            bad.append(f"{i}: Klasse {p.get('class')!r} unbekannt")
        m, rt, tn = p.get("model", {}), p.get("runtime", {}), p.get("tuning", {})
        pack = packs.get(m.get("pack", ""))
        if pack is None:
            bad.append(f"{i}: Modellpaket {m.get('pack')!r} unbekannt")
        else:
            if rt.get("commit") != pack.runtime.get("commit") or not re.fullmatch(r"[0-9a-f]{40}", rt.get("commit", "")):
                bad.append(f"{i}: Laufzeit-Commit weicht vom Modellpaket ab oder ist kein unveränderlicher Commit")
            if p.get("chat_template", {}).get("kwargs") != dict(pack.template_kwargs):
                bad.append(f"{i}: Vorlagenparameter weichen vom Modellpaket ab")
            if m.get("source_revision") != pack.revision:
                bad.append(f"{i}: Quellrevision weicht vom Modellpaket ab")
            words = " ".join(rt.get("fixed_flags", [])).split()
            if "--slot-save-path" not in words or "--reasoning" not in words:
                bad.append(f"{i}: feste Flags enthalten --slot-save-path und --reasoning nicht (Cache-Trennung, kein Denken)")
        if not re.fullmatch(r"[0-9a-f]{64}", str(m.get("sha256", ""))):
            bad.append(f"{i}: Dateiprüfsumme (SHA-256) fehlt")
        for k in ("threads", "ubatch"):
            t = tn.get(k, {})
            if not t.get("qualified") or t.get("default") not in t.get("qualified", []):
                bad.append(f"{i}: tuning.{k} braucht qualifizierte Werte und einen Standard daraus")
        if any(w in ("-t", "-ub", "--cache-ram", "--ctx-checkpoints", "-c") for f in rt.get("fixed_flags", []) for w in f.split()):
            bad.append(f"{i}: feste Flags dürfen abstimmbare Werte und Cache- oder Kontextgrenzen nicht enthalten (sie stehen in tuning, prompt_cache und context)")
        cls = classes.get(p.get("class", ""), {})
        if p.get("status") == "freigegeben":
            if not p.get("acceptance"):
                bad.append(f"{i}: freigegeben ohne Kennung der unabhängigen Abnahme")
            if _mentions_unknown(p):
                bad.append(f"{i}: freigegeben mit UNBELEGT")
            if p.get("os_compatibility", {}).get("linux", {}).get("verified") is not True:
                bad.append(f"{i}: freigegeben ohne gemessene Linux-Verträglichkeit")
            if p.get("context", {}).get("qualified_tokens", 0) < cls.get("context_tokens", 0):
                bad.append(f"{i}: freigegeben, aber der Kontext der Klasse ({cls.get('context_tokens')}) ist nicht qualifiziert")
            if p.get("resources", {}).get("server_peak_rss_mb", 1e9) > cls.get("ai_budget_gb", 0) * 1000:
                bad.append(f"{i}: freigegeben über dem Speicherbudget der Klasse")
        if p.get("role") == "main" and p.get("status") == "referenz":
            bad.append(f"{i}: Referenz kann nicht MAIN sein")
    for cls in {p.get("class") for p in doc.get("profiles", [])}:
        if sum(1 for p in doc["profiles"] if p.get("class") == cls and p.get("role") == "main") > 1:
            bad.append(f"{cls}: mehr als ein MAIN")  # one main per class
        if sum(1 for p in doc["profiles"] if p.get("class") == cls and p.get("role") == "fallback") > 1:
            bad.append(f"{cls}: mehr als ein FALLBACK")
    return bad


def autotune(profile: dict, physical_cores: int | None, logical_cores: int | None = None) -> dict:
    """Threads and micro-batch from the QUALIFIED values only. The largest qualified thread count that the machine's cores can carry, else the smallest qualified one (said so); the batch is the profile's default
    (it changes speed, never the answer, and only qualified values exist)."""
    t = profile["tuning"]["threads"]
    cores = physical_cores or logical_cores or 0
    fit = [v for v in t["qualified"] if v <= max(cores, 1)]
    threads = max(fit) if fit else min(t["qualified"])
    note = "" if fit else f"weniger Kerne ({cores}) als der kleinste qualifizierte Wert ({threads}): qualifizierter Wert bleibt, Tempo auf dieser Maschine ungemessen"
    return {"threads": threads, "ubatch": profile["tuning"]["ubatch"]["default"], "note": note}


def compose_argv(profile: dict, tune: dict, server: str, model_path: str, port: int = 8080) -> list[str]:
    """The server command line of a profile with its tuning. The loopback address only; the quality-relevant parts come from the profile alone."""
    if tune["threads"] not in profile["tuning"]["threads"]["qualified"] or tune["ubatch"] not in profile["tuning"]["ubatch"]["qualified"]:
        raise ValueError("Abstimmung außerhalb der qualifizierten Werte")
    rt, c, pc = profile["runtime"], profile["context"], profile["prompt_cache"]
    argv = [server, "-m", model_path, "--host", "127.0.0.1", "--port", str(port), "-c", str(c["tokens"]), "-t", str(tune["threads"]), "-ub", str(tune["ubatch"]), "--jinja", "--no-warmup",
            "--cache-ram", str(pc["cache_ram_mb"]), "--ctx-checkpoints", str(pc["ctx_checkpoints"]), "--lazy-mode", "off"]
    if profile["kv_cache"].get("type_k"):
        argv += ["-ctk", profile["kv_cache"]["type_k"], "-ctv", profile["kv_cache"]["type_v"]]
    for f in rt["fixed_flags"]:
        argv += f.split()
    return argv


def quality_flags(argv: list[str]) -> dict[str, str]:
    """EVERY parameter of a server command line except the tunable ones (-t, -ub), the program and the loopback address and port (flag -> value; a flag without a value maps to ''), `-m` reduced to the
    file name. Whitelisting by exclusion on purpose: a parameter nobody thought of (a sampling default, a rope setting) counts as a change, not as harmless."""
    out: dict[str, str] = {}
    i = 1  # argv[0] is the program
    while i < len(argv):
        a = argv[i]
        if not a.startswith("-"):
            i += 1
            continue
        nxt = argv[i + 1] if i + 1 < len(argv) and not (argv[i + 1].startswith("-") and not re.fullmatch(r"-\d+(\.\d+)?", argv[i + 1])) else ""
        if a not in TUNABLE and a not in ("--host", "--port"):
            out[a] = Path(nxt).name if a == "-m" else nxt
        i += 2 if nxt else 1
    return out


def unchanged(profile: dict, argv: list[str], model_path: str) -> list[str]:
    """Differences between a command line and what the profile prescribes (empty = no silent change)."""
    expected = quality_flags(compose_argv(profile, {"threads": profile["tuning"]["threads"]["default"], "ubatch": profile["tuning"]["ubatch"]["default"]}, "x", model_path))
    got = quality_flags(argv)
    return [f"{k}: {got.get(k)!r} statt {v!r}" for k, v in expected.items() if got.get(k) != v] + [f"{k}: {v!r} nicht im Profil" for k, v in got.items() if k not in expected]


def assert_unchanged(profile: dict, argv: list[str], model_path: str) -> None:
    diff = unchanged(profile, argv, model_path)
    if diff:
        raise ValueError("stille Änderung qualitätsrelevanter Parameter gegenüber dem Betriebsprofil " + profile["id"] + ": " + "; ".join(diff))
