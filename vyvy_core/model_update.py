"""Model updates independent of the Vyvy core (owner decision 09.12.2026): signed manifest, integrity check, compatibility check, atomic activation, rollback, safe unloading. Offline: a package is a directory
that can travel on any medium; nothing here needs a network, a vendor service or a server.

Sequence of an update (`install` then `switch`):
  1. the manifest is verified against the maker's public key (Ed25519 over the canonical JSON without the signature field); an unsigned or altered manifest stops here
  2. compatibility: the core API version lies in the manifest's range, the class matches the machine's class, the memory profile fits the class limit
  3. every file is copied into a STAGING directory and hashed while copying (SHA-256 against the manifest); one wrong byte removes the staging directory and nothing else changes
  4. the staging directory is renamed to its final place (one atomic rename on the same file system); only then `active.json` is replaced (write a temporary file, then `os.replace`: a power cut leaves the old
     pointer or the new one, never half of one); the previous pointer is kept as `previous`
  5. `switch` stops the running model BEFORE the new one starts (one large model in memory on a low-hardware machine), starts the new one, checks its health, and on any failure returns to the previous package
     and starts that one: the update is visible as failed, the product keeps working
Weights are never changed silently: an installed package is addressed by its revision and hash, `verify_store` compares the files with the manifest on request, `prune` keeps exactly the active and the previous package.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Callable

CANONICAL = {"sort_keys": True, "separators": (",", ":"), "ensure_ascii": False}


class UpdateError(Exception):
    pass


def canonical(manifest: dict) -> bytes:
    body = {k: v for k, v in manifest.items() if k != "signature"}
    return json.dumps(body, **CANONICAL).encode("utf-8")


def _ed25519():
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError as e:  # pragma: no cover - the product ships the library
        raise UpdateError("Signaturbibliothek (cryptography) fehlt: ohne sie wird kein Modell aktualisiert") from e
    return ed25519


def sign(manifest: dict, private_key: bytes) -> dict:
    """The manifest with `signature` = base64 of the Ed25519 signature over the canonical JSON (the signer is the maker's build step, never the customer's machine)."""
    key = _ed25519().Ed25519PrivateKey.from_private_bytes(private_key)
    return {**{k: v for k, v in manifest.items() if k != "signature"}, "signature": base64.b64encode(key.sign(canonical(manifest))).decode("ascii")}


def verify(manifest: dict, public_key: bytes) -> None:
    from cryptography.exceptions import InvalidSignature

    sig = manifest.get("signature")
    if not sig:
        raise UpdateError("Manifest ist nicht signiert")
    try:
        _ed25519().Ed25519PublicKey.from_public_bytes(public_key).verify(base64.b64decode(sig), canonical(manifest))
    except (InvalidSignature, ValueError) as e:
        raise UpdateError("Signatur des Manifests ungültig") from e


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 22):
            h.update(block)
    return h.hexdigest()


REQUIRED = ["package", "revision", "files", "core_api", "class", "memory_limit_mb", "runtime", "license"]


def license_problems(manifest: dict) -> list[str]:
    """LI-02 (Apache-2.0 §4): a package that carries a model carries the license text and a NOTICE, both as hashed files of the signed manifest. What the NOTICE says (base model, modification) is the
    publisher's text; here it is only required that both files exist, are not empty and are covered by the signature."""
    names = {Path(str(f.get("file", ""))).name.upper().split(".")[0]: f for f in manifest.get("files", []) if isinstance(f, dict)}
    out = []
    for need in ("LICENSE", "NOTICE"):
        hit = next((f for n, f in names.items() if n == need or n.startswith(need + "-")), None)
        if hit is None:
            out.append(f"{need}-Datei fehlt im Paket")
        elif not hit.get("bytes"):
            out.append(f"{need}-Datei ist leer")
    return out


def add_license_files(source: Path, license_text: str, notice_text: str) -> list[dict]:
    """Write LICENSE and NOTICE into the package folder and return their entries for the manifest `files` (bytes and SHA-256)."""
    entries = []
    for name, text in (("LICENSE", license_text), ("NOTICE", notice_text)):
        if not text.strip():
            raise UpdateError(f"{name}: kein Text")
        path = source / name
        path.write_text(text, encoding="utf-8")
        entries.append({"file": name, "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return entries


def check_compatibility(manifest: dict, core_api: int, machine_class: str, memory_limit_mb: int) -> None:
    missing = [k for k in REQUIRED if k not in manifest]
    if missing:
        raise UpdateError("Manifest unvollständig: " + ", ".join(missing))
    lo, hi = manifest["core_api"]
    if not lo <= core_api <= hi:
        raise UpdateError(f"Kern-Schnittstelle {core_api} außerhalb des Bereichs {lo} bis {hi} des Pakets")
    if manifest["class"] != machine_class:
        raise UpdateError(f"Paket für die Klasse {manifest['class']}, dieser Rechner ist {machine_class}")
    if manifest["memory_limit_mb"] > memory_limit_mb:
        raise UpdateError(f"Speicherprofil {manifest['memory_limit_mb']} MB über der Grenze {memory_limit_mb} MB")


def freshness_problems(manifest: dict, store: Path, now: str | None = None) -> list[str]:
    """Two protections taken from the concepts of The Update Framework, optional fields of the SIGNED manifest (so a package without them still installs; a maker that sets them gets the protection):
    `expires` (UTC date or time, ISO 8601): an old, validly signed package cannot be offered for ever (freeze attack); `sequence` (an integer that only grows per package): a validly signed OLDER package cannot
    replace a newer one by installing it again (rollback attack). A deliberate return to the previous package is `rollback`, which does not install anything and is not affected."""
    import datetime as dt

    out = []
    exp = manifest.get("expires")
    if exp is not None:
        try:
            limit = dt.datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
            current = dt.datetime.fromisoformat(now.replace("Z", "+00:00")) if now else dt.datetime.now(dt.timezone.utc)
            if limit.tzinfo is None:
                limit = limit.replace(tzinfo=dt.timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=dt.timezone.utc)
            if current > limit:
                out.append(f"Paket abgelaufen am {exp}")
        except ValueError:
            out.append("expires ist kein gültiges Datum")
    seq = manifest.get("sequence")
    if seq is not None:
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
            out.append("sequence ist keine Zahl")
        else:
            for mf in store.glob(f"{manifest['package'].replace('/', '__')}/*/manifest.json"):
                try:
                    other = json.loads(mf.read_text(encoding="utf-8")).get("sequence")
                except (OSError, ValueError):
                    continue
                if isinstance(other, int) and other >= seq:
                    out.append(f"sequence {seq} nicht höher als die installierte {other} (Rückfallangriff)")
                    break
    return out


def install(manifest: dict, source: Path, store: Path, public_key: bytes, core_api: int, machine_class: str, memory_limit_mb: int, now: str | None = None) -> Path:
    """Verify, check, copy with hashing into staging, rename. Returns the final directory; `active.json` is NOT touched (activation is `switch`)."""
    verify(manifest, public_key)
    check_compatibility(manifest, core_api, machine_class, memory_limit_mb)
    if (fresh := freshness_problems(manifest, store, now)):
        raise UpdateError("Aktualität: " + "; ".join(fresh))
    if (lp := license_problems(manifest)):
        raise UpdateError("Lizenzunterlagen fehlen: " + "; ".join(lp))
    final = store / manifest["package"].replace("/", "__") / manifest["revision"][:40]
    if final.exists():
        raise UpdateError("diese Revision ist bereits installiert")
    staging = final.with_name(final.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        for f in manifest["files"]:
            src = source / f["file"]
            if not src.exists():
                raise UpdateError(f"Datei fehlt: {f['file']}")
            h = hashlib.sha256()
            with src.open("rb") as i, (staging / f["file"]).open("wb") as o:
                while block := i.read(1 << 22):
                    h.update(block)
                    o.write(block)
            if h.hexdigest() != f["sha256"]:
                raise UpdateError(f"SHA-256 weicht ab: {f['file']}")
        (staging / "manifest.json").write_text(json.dumps(manifest, **{"ensure_ascii": False, "indent": 1}), encoding="utf-8")
        os.rename(staging, final)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final


def read_active(store: Path) -> dict:
    p = store / "active.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"active": None, "previous": None}


def write_active(store: Path, active: str | None, previous: str | None) -> None:
    tmp = store / "active.json.tmp"
    tmp.write_text(json.dumps({"active": active, "previous": previous}), encoding="utf-8")
    os.replace(tmp, store / "active.json")


def switch(store: Path, new_dir: Path, *, stop: Callable[[str | None], None], start: Callable[[str], None], healthy: Callable[[str], bool]) -> dict:
    """Stop the running model, start the new one, check it; on any failure go back to the previous one and start it. Returns {"active", "previous", "ok", "reason"}. The pointer changes only after the new model
    is healthy, so a crash in between leaves the pointer on the old, working package."""
    cur = read_active(store)
    old = cur["active"]
    new = str(new_dir.relative_to(store))
    stop(old)
    try:
        start(new)
        if not healthy(new):
            raise UpdateError("Gesundheitsprüfung des neuen Modells fehlgeschlagen")
    except Exception as e:  # noqa: BLE001 - every failure of the new model returns to the old one
        stop(new)
        if old:
            start(old)
        return {"active": old, "previous": cur["previous"], "ok": False, "reason": str(e)}
    write_active(store, new, old)
    return {"active": new, "previous": old, "ok": True, "reason": ""}


def rollback(store: Path, *, stop: Callable[[str | None], None], start: Callable[[str], None], healthy: Callable[[str], bool]) -> dict:
    cur = read_active(store)
    if not cur["previous"]:
        raise UpdateError("kein vorheriges Paket")
    return switch(store, store / cur["previous"], stop=stop, start=start, healthy=healthy)


def verify_store(store: Path, deep: bool = False) -> list[str]:
    """Problems of the installed packages: missing file, wrong size, (deep) wrong hash. A silent change of weights shows here."""
    bad = []
    for mf in store.glob("*/*/manifest.json"):
        m = json.loads(mf.read_text(encoding="utf-8"))
        for f in m["files"]:
            p = mf.parent / f["file"]
            if not p.exists():
                bad.append(f"{mf.parent.relative_to(store)}: {f['file']} fehlt")
            elif f.get("bytes") is not None and p.stat().st_size != f["bytes"]:
                bad.append(f"{mf.parent.relative_to(store)}: {f['file']} hat eine andere Größe")
            elif deep and sha256_file(p) != f["sha256"]:
                bad.append(f"{mf.parent.relative_to(store)}: {f['file']} SHA-256 weicht ab")
    return bad


def prune(store: Path) -> list[str]:
    """Remove every installed package except the active and the previous one (one large model on disk is enough for the rollback; more only costs space on a low-hardware machine)."""
    cur = read_active(store)
    keep = {cur["active"], cur["previous"]} - {None}
    removed = []
    for mf in store.glob("*/*/manifest.json"):
        rel = str(mf.parent.relative_to(store))
        if rel not in keep:
            shutil.rmtree(mf.parent)
            removed.append(rel)
    return removed
