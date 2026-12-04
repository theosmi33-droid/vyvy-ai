"""Versioned document schema with source references (schema 1).

A document is a list of blocks. Every block carries where it came from (`source`), so any statement Vyvy makes can be traced to a page, a cell, a
rectangle on an image or a time range in a recording. Values are marked as `extracted` (read from the source as it stands) or `derived` (computed or
concluded by Vyvy): a derived value lists the extracted values it rests on, and an extracted value never carries an inference.

Plain dictionaries in and out (JSON), checked by `validate`; there is no dependency. Unknown block kinds and unknown schema versions are refused, not guessed.
"""

from __future__ import annotations

import re
from typing import Any

SCHEMA_VERSION = 1
BLOCK_KINDS = ("heading", "paragraph", "table", "image", "field", "transcript_segment", "list_item")
ORIGINS = ("extracted", "derived")
LOCALES = ("de-DE", "de-AT", "de-CH")
_ID = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")


def source(document: str, *, page: int | None = None, cell: str | None = None, bbox: tuple[float, float, float, float] | None = None,
           time: tuple[float, float] | None = None, sheet: str | None = None, paragraph: int | None = None) -> dict:
    """Where a block comes from. `cell` is A1 style (with `sheet` for workbooks), `bbox` is (x0, y0, x1, y1) in page fractions 0..1,
    `time` is (start, end) seconds, `paragraph` counts the paragraphs of a flow document (Word, text) from 1."""
    out: dict[str, Any] = {"document": document}
    if sheet is not None:
        out["sheet"] = sheet
    if paragraph is not None:
        out["paragraph"] = paragraph
    if page is not None:
        out["page"] = page
    if cell is not None:
        out["cell"] = cell
    if bbox is not None:
        out["bbox"] = list(bbox)
    if time is not None:
        out["time"] = list(time)
    return out


def document(doc_id: str, *, media_type: str, locale: str, blocks: list[dict], sha256: str | None = None, title: str | None = None,
             ocr_used: bool = False) -> dict:
    return {"schema": SCHEMA_VERSION, "id": doc_id, "media_type": media_type, "locale": locale, "sha256": sha256, "title": title,
            "ocr_used": ocr_used, "blocks": blocks}


def block(block_id: str, kind: str, source_ref: dict, *, text: str | None = None, origin: str = "extracted", based_on: list[str] | None = None,
          **extra: Any) -> dict:
    out: dict[str, Any] = {"id": block_id, "kind": kind, "origin": origin, "source": source_ref}
    if text is not None:
        out["text"] = text
    if based_on:
        out["based_on"] = list(based_on)
    out.update(extra)
    return out


def validate(doc: dict) -> list[str]:
    """All problems of a document, empty when it is valid. Checks structure, references and the extracted/derived rule."""
    errs: list[str] = []
    if not isinstance(doc, dict):
        return ["document is not an object"]
    if doc.get("schema") != SCHEMA_VERSION:
        return [f"schema version {doc.get('schema')!r} is not supported (this reads {SCHEMA_VERSION})"]
    if not isinstance(doc.get("id"), str) or not _ID.match(doc["id"]):
        errs.append("id missing or not a plain identifier")
    if doc.get("locale") not in LOCALES:
        errs.append(f"locale must be one of {LOCALES}")
    if not isinstance(doc.get("media_type"), str) or "/" not in doc["media_type"]:
        errs.append("media_type missing")
    blocks = doc.get("blocks")
    if not isinstance(blocks, list):
        return errs + ["blocks must be a list"]
    ids: dict[str, dict] = {}
    for i, b in enumerate(blocks):
        where = f"blocks[{i}]"
        if not isinstance(b, dict):
            errs.append(f"{where} is not an object")
            continue
        bid = b.get("id")
        if not isinstance(bid, str) or not _ID.match(bid):
            errs.append(f"{where}: id missing or not a plain identifier")
        elif bid in ids:
            errs.append(f"{where}: id {bid!r} is used twice")
        else:
            ids[bid] = b
        if b.get("kind") not in BLOCK_KINDS:
            errs.append(f"{where}: unknown kind {b.get('kind')!r}")
        if b.get("origin") not in ORIGINS:
            errs.append(f"{where}: origin must be extracted or derived")
        errs += [f"{where}: {e}" for e in _check_source(b.get("source"), doc.get("id"))]
        if b.get("origin") == "extracted" and b.get("based_on"):
            errs.append(f"{where}: an extracted block cannot be based on other blocks")
        if b.get("kind") == "table":
            errs += [f"{where}: {e}" for e in _check_table(b)]
    for bid, b in ids.items():
        if b.get("origin") == "derived":
            deps = b.get("based_on") or []
            if not deps:
                errs.append(f"block {bid!r} is derived but names nothing it rests on")
            for d in deps:
                if d not in ids:
                    errs.append(f"block {bid!r} rests on {d!r}, which does not exist")
                elif ids[d].get("origin") != "extracted":
                    errs.append(f"block {bid!r} rests on {d!r}, which is itself derived (name the extracted blocks)")
    return errs


def _check_source(src: Any, doc_id: Any) -> list[str]:
    if not isinstance(src, dict) or not src.get("document"):
        return ["source.document missing"]
    errs = []
    if src["document"] != doc_id:
        errs.append("source.document is another document")
    if "page" in src and not (isinstance(src["page"], int) and src["page"] >= 1):
        errs.append("source.page must be an integer from 1")
    if "paragraph" in src and not (isinstance(src["paragraph"], int) and src["paragraph"] >= 1):
        errs.append("source.paragraph must be an integer from 1")
    if "sheet" in src and not (isinstance(src["sheet"], str) and 0 < len(src["sheet"]) <= 100):
        errs.append("source.sheet must be a sheet name")
    if "cell" in src and not re.match(r"^[A-Z]{1,3}[0-9]{1,7}(:[A-Z]{1,3}[0-9]{1,7})?$", str(src["cell"])):
        errs.append("source.cell must look like B7 or B7:D9")
    if "bbox" in src:
        bb = src["bbox"]
        if not (isinstance(bb, list) and len(bb) == 4 and all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in bb) and bb[0] < bb[2] and bb[1] < bb[3]):
            errs.append("source.bbox must be [x0, y0, x1, y1] in 0..1 with x0 < x1 and y0 < y1")
    if "time" in src:
        t = src["time"]
        if not (isinstance(t, list) and len(t) == 2 and all(isinstance(x, (int, float)) and x >= 0 for x in t) and t[0] <= t[1]):
            errs.append("source.time must be [start, end] in seconds with start <= end")
    return errs


def _check_table(b: dict) -> list[str]:
    rows = b.get("rows")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, list) for r in rows):
        return ["table needs rows (a list of lists)"]
    width = len(rows[0])
    return [] if all(len(r) == width for r in rows) else ["table rows have different lengths"]
