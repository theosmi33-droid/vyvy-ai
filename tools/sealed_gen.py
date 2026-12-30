#!/usr/bin/env python3
"""Sealed blind set from a grammar: frames x word lists x a secret seed.

Every question is built from a frame whose intent is fixed, so the label is
known by construction and cannot be wrong. The same grammar and seed always
give the same set; a new seed gives a new sealed set when the old one is spent.

The grammar file and the seed stay outside this public repository: with both
public, training data could be written to fit them. The output is refused
inside the repository for the same reason.

Each generated question is checked against every training, holdout and probe
sentence (character similarity and word overlap, as tools/check_holdout_leak.py)
and the teacher's example sentences; near copies are dropped, and a frame whose
fillings are often near copies refuses the whole grammar (frame_check).

Private folder (default ~/.vyvy-sealed, or $VYVY_SEALED_DIR), never in the repository:

    grammar.json         frames and word lists (written by the user, kept private)
    seed.txt             random seed, created by --init, readable by the user only
    sealed_<version>.json  the generated set

The repository records only fingerprints in data/sealed_sets.json (version, n,
frames, sha256 of grammar and of the questions), so a set can be shown unchanged
later without making it public.

    python tools/sealed_gen.py --init                     # private folder, seed, empty grammar
    # write frames and words into ~/.vyvy-sealed/grammar.json
    python tools/sealed_gen.py --version v1 --n 1000      # build, check, write sealed_v1.json
    python tools/sealed_gen.py --version v1 --n 1000 --record   # also add the fingerprint to the repository

Grammar: {"schema": 1, "words": {"TAG_HEUTE": ["heute", "heid", ...], ...},
          "frames": [{"intent": "appointments_today", "text": "Was hab ich {TAG_HEUTE} an Terminen?"}, ...]}
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import difflib
import glob
import hashlib
import json
import math
import os
import random
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import check_holdout_leak as leak  # noqa: E402
from vyvy_core.betriebssystem import nur_ich, privater_ordner  # noqa: E402

SLOT = re.compile(r"\{([A-Z_]+)\}")
THRESHOLD = 0.8


def reference_sentences(root: Path = ROOT) -> list[str]:
    texts = [json.loads(line)["text"] for f in sorted((root / "data" / "train").glob("*.jsonl"))
             for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    for f in sorted(glob.glob(str(root / "data" / "holdout_*.json")) + glob.glob(str(root / "data" / "probe_*.json"))):
        data = json.loads(Path(f).read_text(encoding="utf-8"))
        texts += [i["text"] for i in (data["items"] if isinstance(data, dict) else data)]
    return texts


class Near:
    """Near-copy test, exact against tools/check_holdout_leak.py at the same threshold.

    Characters: difflib's ratio is at most 2*min(la, lb)/(la + lb), so only texts in a
    length window around the query can reach the threshold; those are filtered by
    quick_ratio (another upper bound) before the full ratio. Words: Jaccard over the
    texts that share a word (no shared word gives 0).
    """

    def __init__(self, texts: list[str], threshold: float = THRESHOLD) -> None:
        self.threshold = threshold
        self.items: list[tuple[str, set[str]]] = []
        self.by_len: dict[int, list[int]] = collections.defaultdict(list)
        self.by_word: dict[str, list[int]] = collections.defaultdict(list)
        for t in texts:
            self.add(t)

    def add(self, text: str) -> None:
        n = leak.normalise(text)
        words = set(n.split())
        k = len(self.items)
        self.items.append((n, words))
        self.by_len[len(n)].append(k)
        for w in words:
            self.by_word[w].append(k)

    def hit(self, text: str) -> bool:
        n = leak.normalise(text)
        words = set(n.split())
        t = self.threshold
        for k in {k for w in words for k in self.by_word.get(w, ())}:
            owords = self.items[k][1]
            if len(words & owords) / len(words | owords) >= t:
                return True
        la = len(n)
        lo, hi = math.ceil(la * t / (2 - t)), math.floor(la * (2 - t) / t)
        m = difflib.SequenceMatcher(None, autojunk=False)
        m.set_seq2(n)
        for length in range(lo, hi + 1):
            for k in self.by_len.get(length, ()):
                m.set_seq1(self.items[k][0])
                if m.quick_ratio() >= t and m.ratio() >= t:
                    return True
        return False


def check_grammar(grammar: dict) -> None:
    if grammar.get("schema") != 1:
        raise ValueError("schema must be 1")
    for k, f in enumerate(grammar["frames"], 1):
        missing = set(SLOT.findall(f["text"])) - set(grammar["words"])
        if missing:
            raise ValueError(f"frame {k}: no word list for {sorted(missing)}")


def pattern_sentences(root: Path = ROOT) -> list[str]:
    """Example sentences the teacher sees: RULES of the synthesis and training/patterns.py."""
    texts = [t for _, t in leak.load_prompt_examples(root / "training" / "synthesize.py")]
    sys.path.insert(0, str(root / "training"))
    import patterns  # noqa: E402
    return texts + [e for p in patterns.PATTERNS.values() for e in p["examples"]]


def fill(frame: dict, words: dict[str, list[str]], rng: random.Random) -> str:
    text = SLOT.sub(lambda m: rng.choice(words[m.group(1)]), frame["text"])
    return text[0].upper() + text[1:]


def frame_check(grammar: dict, near: Near, samples: int = 20, limit: float = 0.2) -> list[str]:
    """Frames whose filled sentences are near copies of training, holdout or teacher sentences.

    A seed hides which sentences are drawn, not the frames: a frame that the training
    data already covers would test what was trained. More than `limit` of `samples`
    fillings near a known sentence refuses the frame.
    """
    rng = random.Random(0)
    bad = []
    for k, f in enumerate(grammar["frames"], 1):
        share = sum(near.hit(fill(f, grammar["words"], rng)) for _ in range(samples)) / samples
        if share > limit:
            bad.append(f"frame {k} ({f['intent']}): {share:.0%} of {samples} fillings are near known sentences")
    return bad


def generate(grammar: dict, seed: str, n: int, references: list[str], frame_limit: float = 0.2) -> list[dict]:
    """n questions, evenly over the intents, deterministic for (grammar, seed).

    Sentences of one frame are alike by construction, so within the set only exact
    repeats are dropped; against references the near-copy threshold applies. The
    questions of one frame are not independent: confidence bounds should count frames
    (see "frame" in each item), not questions.
    """
    check_grammar(grammar)
    near = Near(references)
    bad = frame_check(grammar, near, limit=frame_limit)
    if bad:
        raise SystemExit("frames too close to known sentences: " + "; ".join(bad))
    rng = random.Random(hashlib.sha256(seed.encode()).digest())
    frames: dict[str, list[tuple[int, dict]]] = collections.defaultdict(list)
    for k, f in enumerate(grammar["frames"], 1):
        frames[f["intent"]].append((k, f))
    intents = sorted(frames)
    seen: set[str] = set()
    out: list[dict] = []
    tries = 0
    while len(out) < n and tries < n * 20:
        tries += 1
        intent = intents[len(out) % len(intents)]
        k, frame = rng.choice(frames[intent])
        text = fill(frame, grammar["words"], rng)
        key = leak.normalise(text)
        if key in seen or near.hit(text):
            continue
        seen.add(key)
        out.append({"id": f"sealed-{len(out) + 1:04d}", "text": text, "expected": intent, "frame": k})
    if len(out) < n:
        got = collections.Counter(x["expected"] for x in out)
        raise SystemExit(f"only {len(out)} of {n} questions; too few combinations for "
                         + ", ".join(f"{i} ({got[i]})" for i in intents if got[i] == min(got.values())))
    return out


PRIVATE = Path(os.environ.get("VYVY_SEALED_DIR", Path.home() / ".vyvy-sealed"))
RECORD = ROOT / "data" / "sealed_sets.json"
MIN_SEED = 16


def init(folder: Path) -> str:
    """Create the private folder with a random seed and an empty grammar; never overwrites."""
    if ROOT == folder.resolve() or ROOT in folder.resolve().parents:
        raise SystemExit("the private folder stays outside the public repository")
    privater_ordner(folder)
    seed = folder / "seed.txt"
    if not seed.exists():
        seed.write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
        nur_ich(seed)
    grammar = folder / "grammar.json"
    if not grammar.exists():
        grammar.write_text(json.dumps({"schema": 1, "words": {}, "frames": []}, indent=1) + "\n", encoding="utf-8")
        nur_ich(grammar)
    return f"private folder {folder}: seed.txt and grammar.json ready"


def fingerprint(version: str, grammar_bytes: bytes, items: list[dict]) -> dict:
    return {"version": version, "n": len(items), "frames": len({x["frame"] for x in items}),
            "grammar_sha256": hashlib.sha256(grammar_bytes).hexdigest(),
            "items_sha256": hashlib.sha256(json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}


def record(entry: dict, path: Path = RECORD) -> None:
    rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if any(r["version"] == entry["version"] for r in rows):
        raise SystemExit(f"version {entry['version']} is recorded already; a new set gets a new version")
    path.write_text(json.dumps(rows + [entry], indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build a sealed blind set from a private grammar and seed")
    p.add_argument("--dir", type=Path, default=PRIVATE, help="private folder outside the repository")
    p.add_argument("--init", action="store_true", help="create the private folder, seed and an empty grammar")
    p.add_argument("--version", help="name of the set, e.g. v1")
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--frame-limit", type=float, default=0.2, help="share of near fillings that refuses a frame")
    p.add_argument("--record", action="store_true", help="add the fingerprint to data/sealed_sets.json")
    args = p.parse_args(argv)
    if args.init:
        print(init(args.dir))
        return 0
    if not args.version:
        raise SystemExit("--version is needed")
    folder = args.dir.resolve()
    if ROOT == folder or ROOT in folder.parents:
        raise SystemExit("grammar and sealed set stay outside the public repository")
    seed = (folder / "seed.txt").read_text(encoding="utf-8").strip()
    if len(seed) < MIN_SEED:
        raise SystemExit(f"the seed needs at least {MIN_SEED} characters (python tools/sealed_gen.py --init)")
    grammar_bytes = (folder / "grammar.json").read_bytes()
    items = generate(json.loads(grammar_bytes), seed, args.n, reference_sentences() + pattern_sentences(),
                     args.frame_limit)
    entry = dict(fingerprint(args.version, grammar_bytes, items),
                 created=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"))
    out = folder / f"sealed_{args.version}.json"
    out.write_text(json.dumps({"name": f"sealed blind set {args.version}", **entry, "items": items},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    nur_ich(out)
    if args.record:
        record(entry)
    print(f"{len(items)} questions from {entry['frames']} frames in {out}: " + ", ".join(
        f"{i} {k}" for i, k in sorted(collections.Counter(x['expected'] for x in items).items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
