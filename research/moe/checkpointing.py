"""Provider-independent training checkpoints of a MicroMoE run (Kaggle, Colab, any CPU or GPU): a lost session no longer costs the whole run.

What is saved (everything on the CPU, no device or provider in it): the trainable tensors (router and experts) and the best weights so far as safetensors; the
optimiser, the scheduler, the loss scaler, the step, the epoch, the position inside the epoch, the random generators and the epoch-start state of the data shuffle,
the history, and the time already used, as a tensor-only file that is loaded with weights_only (no pickled code). `checkpoint.json` lists the sha256 of every file and
the identity of the run (base, revision, settings, training-data hash). A checkpoint is written into a temporary folder, renamed, read back and verified, and only then
are older ones deleted. A checkpoint of another run (other base, revision, settings or data) is never resumed.

Not claimed: bit-identical results between different hardware (a resume on the same kind of device in float32 on the CPU is compared in tests/test_checkpointing.py).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

FORMAT = 1
TENSORS, BEST, STATE, DOC = "trainable.safetensors", "best.safetensors", "train_state.pt", "checkpoint.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(folder: Path) -> tuple[bool, str]:
    """Complete and unchanged: the document exists, lists the files, and every file has the recorded size and sha256."""
    try:
        doc = json.loads((folder / DOC).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"no readable {DOC}: {type(exc).__name__}"
    if doc.get("format") != FORMAT or not isinstance(doc.get("files"), dict) or STATE not in doc["files"] or TENSORS not in doc["files"]:
        return False, "unknown format or missing files in the document"
    for name, rec in doc["files"].items():
        f = folder / name
        if not f.is_file() or f.stat().st_size != rec["bytes"] or sha256_file(f) != rec["sha256"]:
            return False, f"{name} is missing or differs from its record"
    return True, "ok"


class Checkpointer:
    def __init__(self, directory: Path, identity: dict, *, every_s: float = 480.0, info: dict | None = None, clock=time.monotonic, resume: bool = True) -> None:
        self.dir = Path(directory)
        self.identity, self.info = identity, info or {}
        self.every_s, self.clock, self.resume_allowed = float(every_s), clock, resume
        self.last_at = clock()
        self.last_save_s = 0.0
        self.saves = 0
        self.dir.mkdir(parents=True, exist_ok=True)

    def due(self) -> bool:
        """Every `every_s`, and never more often than twenty times the time one save took (a lane with five gigabytes of state must not spend its time saving)."""
        return self.clock() - self.last_at >= max(self.every_s, 20.0 * self.last_save_s)

    def folders(self) -> list[Path]:
        return sorted((p for p in self.dir.glob("ckpt-*") if p.is_dir()), key=lambda p: int(p.name.split("-")[1]), reverse=True)

    def save(self, *, tensors: dict, best: dict | None, state: dict, step: int) -> Path:
        import torch
        from safetensors.torch import save_file

        t0 = self.clock()
        tmp = self.dir / f".tmp-{step}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        save_file({k: v.detach().cpu().contiguous() for k, v in tensors.items()}, str(tmp / TENSORS))
        if best:
            save_file({k: v.detach().cpu().contiguous() for k, v in best.items()}, str(tmp / BEST))
        torch.save(state, tmp / STATE)
        files = {f.name: {"bytes": f.stat().st_size, "sha256": sha256_file(f)} for f in sorted(tmp.iterdir())}
        doc = {"format": FORMAT, "step": step, "identity": self.identity, "info": self.info, "files": files}
        (tmp / DOC).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        final = self.dir / f"ckpt-{step}"
        shutil.rmtree(final, ignore_errors=True)
        tmp.rename(final)
        ok, why = verify(final)
        if not ok:  # an incomplete checkpoint never replaces a good one
            shutil.rmtree(final, ignore_errors=True)
            raise RuntimeError(f"checkpoint {final.name} did not verify after writing: {why}")
        for old in self.folders()[1:]:
            shutil.rmtree(old, ignore_errors=True)
        (self.dir / "LATEST").write_text(final.name + "\n", encoding="utf-8")
        self.saves += 1
        self.last_at = self.clock()
        self.last_save_s = self.last_at - t0
        return final

    def latest(self) -> Path | None:
        """The newest checkpoint that verifies AND belongs to this run; a verified checkpoint of another run is an error, not a silent restart."""
        for folder in self.folders():
            ok, why = verify(folder)
            if not ok:
                print(f"checkpoint {folder.name} skipped: {why}", flush=True)
                continue
            doc = json.loads((folder / DOC).read_text(encoding="utf-8"))
            if doc["identity"] != self.identity:
                diff = sorted(k for k in set(doc["identity"]) | set(self.identity) if doc["identity"].get(k) != self.identity.get(k))
                raise SystemExit(f"checkpoint {folder.name} belongs to another run (differs in: {', '.join(diff)}); not resumed")
            return folder
        return None

    def load(self, folder: Path) -> tuple[dict, dict | None, dict]:
        import torch
        from safetensors.torch import load_file

        tensors = load_file(str(folder / TENSORS))
        best = load_file(str(folder / BEST)) if (folder / BEST).is_file() else None
        return tensors, best, torch.load(folder / STATE, map_location="cpu", weights_only=True)

    def clear(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
