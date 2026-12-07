"""Adaptive image reading: a fast OCR path for printed documents, a deep path with the multimodal model, chosen by the task, with on-demand model activation under one memory budget.

Measured reason (research/DECISIONS.md, 07.12.2026): the multimodal model needs about 5 GiB and about 50 s per image on 4 CPU cores; a classical OCR engine plus field rules should read
a printed invoice in a fraction of both. So:
  - `choose_path` sends tasks about text and fields to the OCR path first, and tasks that need looking (photo, chart, handwriting, layout, description) straight to the deep path;
  - the OCR result is accepted only if every required field was found, the strict checks hold and the arithmetic is consistent; otherwise the deep path reads the image too;
  - when both paths ran and disagree on a critical field the result is `conflict`, shown to the person with both readings, never resolved silently;
  - `ModelHost` loads a model only when needed, unloads least recently used idle models until the next one fits the total AI memory budget (weights, caches and buffers all counted), and
    refuses with the numbers when one model alone does not fit; the text model and the vision model are never forced into the same budget when they do not fit together;
  - verified extractions are stored in the tenant cache (cache.py), keyed by image hash and pipeline version, and reused through it.
Strict amount check stays: a figure counts as verified only in the exact written form (thousands dot, decimal comma, two decimals). A looser reading is reported as `needs_confirmation`
and can never turn into `verified` by itself; a loose check must not hide a format deviation of a critical number.
"""

from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator, Protocol

from .auth import Identity
from .cache import TenantCache

STRICT_AMOUNT = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}|\d{1,3},\d{2}")
DATE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
LOOKING_TASKS = {"photo", "chart", "handwriting", "layout", "describe", "diagram"}
TEXT_TASKS = {"invoice", "fields", "read_text", "table", "letter"}
CRITICAL = ("brutto", "netto", "ust", "datum", "rechnungsnummer")


class ResourceRefused(RuntimeError):
    pass


@dataclass
class ModelSpec:
    name: str
    bytes_needed: int  # weights + context memory + compute buffers while it is loaded
    load: Callable[[], None]
    unload: Callable[[], None]


class ModelHost:
    """Activation on demand under one budget. `acquire(name)` is a context manager: the model cannot be evicted while it is in use."""

    def __init__(self, budget_bytes: int, specs: list[ModelSpec], base_bytes: int = 0) -> None:
        self.budget, self.base = budget_bytes, base_bytes  # base: memory that stays reserved for components that are always loaded (outside this host)
        self.specs = {s.name: s for s in specs}
        self.loaded: list[str] = []  # least recently used first
        self.in_use: dict[str, int] = {}
        self.events: list[tuple[str, str]] = []

    def used(self) -> int:
        return self.base + sum(self.specs[n].bytes_needed for n in self.loaded)

    @contextmanager
    def acquire(self, name: str) -> Iterator[None]:
        spec = self.specs[name]
        if self.base + spec.bytes_needed > self.budget:
            raise ResourceRefused(f"{name} needs {spec.bytes_needed} bytes, only {self.budget - self.base} of the budget {self.budget} are free for it")
        if name in self.loaded:
            self.loaded.remove(name)
        else:
            for victim in [n for n in self.loaded if not self.in_use.get(n)]:
                if self.used() + spec.bytes_needed <= self.budget:
                    break
                self.specs[victim].unload()
                self.loaded.remove(victim)
                self.events.append(("unload", victim))
            if self.used() + spec.bytes_needed > self.budget:
                raise ResourceRefused(f"{name} does not fit next to models in use ({self.used()} + {spec.bytes_needed} > {self.budget})")
            spec.load()
            self.events.append(("load", name))
        self.loaded.append(name)
        self.in_use[name] = self.in_use.get(name, 0) + 1
        try:
            yield
        finally:
            self.in_use[name] -= 1


class OcrEngine(Protocol):
    def read(self, image: bytes) -> tuple[dict, float]: ...  # (fields found by rule, mean confidence 0..1)


class VisionModel(Protocol):
    def read(self, image: bytes, fields: tuple[str, ...]) -> dict: ...


@dataclass
class ImageTask:
    kind: str
    image: bytes
    required: tuple[str, ...] = ("rechnungsnummer", "datum", "brutto")


@dataclass
class ReadResult:
    status: str  # verified | needs_confirmation | conflict | missing | refused
    fields: dict = field(default_factory=dict)
    path: str = ""  # ocr | vision | both | cache
    notes: list[str] = field(default_factory=list)
    readings: dict = field(default_factory=dict)  # per path, kept when they disagree


def choose_path(kind: str) -> str:
    return "vision" if kind in LOOKING_TASKS else "ocr"


def strict_check(fields: dict) -> list[str]:
    """Format deviations of critical fields; an empty list means all present critical fields are in the exact written form."""
    bad = []
    for k in ("brutto", "netto", "ust"):
        v = fields.get(k)
        if v is not None and not STRICT_AMOUNT.fullmatch(str(v)):
            bad.append(f"{k}: '{v}' is not in the exact form (thousands dot, decimal comma, two decimals)")
    if fields.get("datum") is not None and not DATE.fullmatch(str(fields["datum"])):
        bad.append(f"datum: '{fields['datum']}' is not TT.MM.JJJJ")
    return bad


def _num(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def arithmetic(fields: dict) -> bool | None:
    try:
        n, u, b = _num(fields["netto"]), _num(fields["ust"]), _num(fields["brutto"])
    except (KeyError, ValueError, TypeError):
        return None
    return abs(n + u - b) < 0.015


def _judge(fields: dict, required: tuple[str, ...]) -> tuple[str, list[str]]:
    notes = []
    missing = [k for k in required if not fields.get(k)]
    if missing:
        return "missing", [f"not found: {', '.join(missing)}"]
    deviations = strict_check(fields)
    if deviations:
        return "needs_confirmation", deviations
    ok = arithmetic(fields)
    if ok is False:
        return "needs_confirmation", ["net + VAT does not equal gross"]
    if ok is None:
        notes.append("arithmetic not checkable (net or VAT missing)")
    return "verified", notes


def read_document(task: ImageTask, who: Identity, *, ocr: OcrEngine, vision: VisionModel, host: ModelHost, cache: TenantCache | None = None, pipeline: str = "ocr+vision-1",
                  min_confidence: float = 0.80, roles: frozenset[str] = frozenset(), objects: frozenset[str] = frozenset()) -> ReadResult:
    key = hashlib.sha256(task.image).hexdigest()
    if cache is not None:
        hit = cache.get(who, key, source_hash=key, pipeline=pipeline)
        if hit is not None:
            return ReadResult("verified", dict(hit), "cache", ["served from the tenant cache"])
    readings: dict[str, dict] = {}
    notes: list[str] = []
    if choose_path(task.kind) == "ocr":
        try:
            with host.acquire("ocr"):
                fields, confidence = ocr.read(task.image)
        except ResourceRefused as e:
            return ReadResult("refused", {}, "ocr", [str(e)])
        readings["ocr"] = fields
        status, why = _judge(fields, task.required)
        notes += why
        if status == "verified" and confidence >= min_confidence:
            return _finish(ReadResult("verified", fields, "ocr", notes), cache, who, key, pipeline, roles, objects)
        if status == "verified":
            notes.append(f"OCR confidence {confidence:.2f} below {min_confidence:.2f}: read again with the vision model")
    try:
        with host.acquire("vision"):
            deep = vision.read(task.image, task.required)
    except ResourceRefused as e:
        return ReadResult("refused" if "ocr" not in readings else "needs_confirmation", readings.get("ocr", {}), "ocr" if "ocr" in readings else "vision", notes + [str(e)], readings)
    readings["vision"] = deep
    if "ocr" in readings:
        clash = [k for k in CRITICAL if readings["ocr"].get(k) and deep.get(k) and readings["ocr"][k] != deep[k]]
        if clash:
            return ReadResult("conflict", {}, "both", notes + [f"the two readings differ in: {', '.join(clash)}"], readings)
        merged = {**readings["ocr"], **{k: v for k, v in deep.items() if v}}
        status, why = _judge(merged, task.required)
        res = ReadResult(status, merged, "both", notes + why, readings)
    else:
        status, why = _judge(deep, task.required) if task.kind in TEXT_TASKS else ("needs_confirmation", ["free description: no fields to check"])
        res = ReadResult(status, deep, "vision", notes + why, readings)
    return _finish(res, cache, who, key, pipeline, roles, objects) if res.status == "verified" else res


def _finish(res: ReadResult, cache: TenantCache | None, who: Identity, key: str, pipeline: str, roles: frozenset[str], objects: frozenset[str]) -> ReadResult:
    if cache is not None:
        cache.put(who, key, dict(res.fields), source_hash=key, pipeline=pipeline, verified=True, roles=roles, objects=objects)
    return res
