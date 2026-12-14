"""Intake gate for further free models: a model file is admitted for TESTING only if its origin, licence, hash and structure check out. Admission is not activation and not a release.

Defensive purpose (protection against hostile or damaged model files): the llama.cpp parser reads sizes and offsets from the file itself; a file with invented counts, lengths or offsets is a classic attack
surface. Before any such file reaches the runtime, this module reads it with an INDEPENDENT, bounded parser (no allocation by a size taken from the file, every count and length capped, every tensor inside
the file) and compares origin, licence and hash with the provenance record of research/provenance/. Order of the checks: record, licence, size, hash, structure. Nothing here starts a model.

Hard rules: no model enters as main model through this gate (the frozen main models and the registered fallbacks stay what they are); a licence outside the allowlist, a missing record, a hash that differs, a
structure that is out of bounds or an unknown architecture refuses the file; the run of an admitted file happens in the confined group of the product start path like any other.
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

ALLOWED_LICENCES = {"apache-2.0", "mit", "bsd-3-clause", "bsd-2-clause"}
ALLOWED_ARCH = frozenset(json.loads((Path(__file__).resolve().parent.parent / "core" / "intake_architectures.json").read_text(encoding="utf-8"))["architectures"])
MAX_TENSORS, MAX_KV, MAX_STRING, MAX_ARRAY, MAX_DIMS = 100_000, 10_000, 1 << 20, 4_000_000, 4
MAX_FILE = 80 * 10**9
SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


@dataclass
class Verdict:
    admitted: bool
    reasons: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)


class _Bounded:
    def __init__(self, f, size: int):
        self.f, self.size = f, size

    def take(self, n: int) -> bytes:
        if n < 0 or n > self.size - self.f.tell():
            raise ValueError(f"Länge {n} liegt außerhalb der Datei")
        b = self.f.read(n)
        if len(b) != n:
            raise ValueError("Datei endet vor der Angabe")
        return b

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.take(8))[0]

    def string(self) -> str:
        n = self.u64()
        if n > MAX_STRING:
            raise ValueError(f"Zeichenkette von {n} Byte")
        return self.take(n).decode("utf-8", "replace")

    def value(self, t: int, depth: int = 0):
        if t in SCALARS:
            fmt = SCALARS[t]
            return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]
        if t == 8:
            return self.string()
        if t == 9:
            if depth >= 1:
                raise ValueError("verschachteltes Feld")
            et, n = self.u32(), self.u64()
            if n > MAX_ARRAY:
                raise ValueError(f"Feld mit {n} Einträgen")
            if et in SCALARS:  # skip a scalar array in one step, never allocate by the size from the file
                self.take(n * struct.calcsize(SCALARS[et]))
                return f"<{n} Werte>"
            for _ in range(n):
                self.value(et, depth + 1)
            return f"<{n} Einträge>"
        raise ValueError(f"unbekannter Werttyp {t}")


def check_structure(path: Path) -> tuple[list[str], dict]:
    reasons: list[str] = []
    facts: dict = {}
    size = path.stat().st_size
    if size > MAX_FILE:
        return [f"Datei mit {size} Byte über der Grenze"], facts
    with open(path, "rb") as f:
        r = _Bounded(f, size)
        try:
            if r.take(4) != b"GGUF":
                return ["keine GGUF-Datei (Kennung)"], facts
            version, n_tensors, n_kv = r.u32(), r.u64(), r.u64()
            facts.update({"version": version, "tensors": n_tensors, "kv": n_kv})
            if version not in (2, 3):
                reasons.append(f"Version {version} nicht unterstützt")
            if n_tensors > MAX_TENSORS or n_kv > MAX_KV:
                return reasons + [f"Anzahl außerhalb der Grenzen (Tensoren {n_tensors}, Schlüssel {n_kv})"], facts
            meta: dict = {}
            for _ in range(n_kv):
                key = r.string()
                t = r.u32()
                val = r.value(t)
                if key in ("general.architecture", "general.alignment", "general.name", "general.license") or key.endswith(".context_length"):
                    meta[key] = val
            facts["architecture"] = meta.get("general.architecture")
            if meta.get("general.architecture") not in ALLOWED_ARCH:
                reasons.append(f"Architektur {meta.get('general.architecture')!r} nicht in der Liste")
            align = int(meta.get("general.alignment", 32))
            if align <= 0 or align & (align - 1) or align > 1 << 16:
                reasons.append(f"Ausrichtung {align} unzulässig")
                align = 32
            offsets = []
            for _ in range(n_tensors):
                name = r.string()
                nd = r.u32()
                if not 1 <= nd <= MAX_DIMS or len(name) > 256:
                    reasons.append(f"Tensor {name[:40]!r}: {nd} Dimensionen oder zu langer Name")
                    break
                prod = 1
                for _d in range(nd):
                    d = r.u64()
                    prod *= max(d, 1)
                    if d == 0 or prod > 1 << 42:
                        reasons.append(f"Tensor {name[:40]!r}: Größe der Dimensionen unzulässig")
                        break
                r.u32()
                offsets.append(r.u64())
            data_start = (f.tell() + align - 1) // align * align
            facts["data_start"] = data_start
            if data_start > size:
                reasons.append("Tensordaten beginnen hinter dem Dateiende")
            else:
                bad = [o for o in offsets if o % align or data_start + o > size]
                if bad:
                    reasons.append(f"{len(bad)} Tensor(en) mit Versatz außerhalb der Datei oder falsch ausgerichtet")
        except (ValueError, struct.error) as e:
            reasons.append(f"Struktur: {e}")
    return reasons, facts


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def admit(path: Path, record: dict | None, expected_sha256: str | None) -> Verdict:
    """`record` is the provenance record of the origin of the file, `expected_sha256` the hash that the record or the model registry names for exactly this file."""
    reasons: list[str] = []
    facts: dict = {}
    if not record:
        return Verdict(False, ["keine Herkunftsakte (research/provenance)"], facts)
    lic = str(record.get("license") or "").lower()
    facts["license"], facts["repo"], facts["revision"] = lic, record.get("repo"), record.get("revision")
    if lic not in ALLOWED_LICENCES:
        reasons.append(f"Lizenz {lic!r} nicht in der Liste {sorted(ALLOWED_LICENCES)}")
    if not record.get("revision") or len(str(record["revision"])) != 40:
        reasons.append("keine feste Revision in der Herkunftsakte")
    if record.get("gated"):
        reasons.append("Modell ist nur nach Zustimmung verfügbar (gated)")
    if not expected_sha256 or len(expected_sha256) != 64:
        reasons.append("kein erwarteter Hash für diese Datei")
    elif sha256(path) != expected_sha256:
        reasons.append("Hash der Datei weicht von der Akte ab")
    s_reasons, s_facts = check_structure(path)
    reasons += s_reasons
    facts.update(s_facts)
    return Verdict(not reasons, reasons, facts)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--record", type=Path, required=True, help="research/provenance/<name>.json")
    ap.add_argument("--sha256", required=True)
    a = ap.parse_args(argv)
    v = admit(a.file, json.loads(a.record.read_text(encoding="utf-8")), a.sha256)
    print(json.dumps({"admitted": v.admitted, "reasons": v.reasons, "facts": v.facts}, ensure_ascii=False, indent=1))
    return 0 if v.admitted else 1


if __name__ == "__main__":
    import sys

    sys.exit(main())
