"""Baut das 8-Bit-Modell der Zusatz-Maske (vyvy_core/maske.py) aus dem Original und schreibt das Manifest dazu. Quellen mit Stand und Prüfsumme: core/maske_modell.json.

    python tools/live/maske_bauen.py --ziel DIR [--arbeit DIR]

Braucht zum Bauen die Pakete unter "bau" (torch, gliner, onnx), zum Laufen nur die unter "laufzeit". Die Gewichte der Matrixmultiplikationen werden auf 8 Bit gebracht (die Rechnung bleibt in Gleitkomma),
die Worttabelle auch. Das Ergebnis gehört nicht in Git, Cache oder Artefakt."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from vyvy_core import maske as M  # noqa: E402

QUELLEN = ROOT / "core" / "maske_modell.json"


def quellen() -> dict:
    return json.loads(QUELLEN.read_text(encoding="utf-8"))


def _summe(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def laden(q: dict, ziel: Path) -> None:
    """Die Dateien eines Modells am festen Stand; eine abweichende Prüfsumme bricht ab."""
    for name, summe in q["dateien"].items():
        pfad = ziel / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"https://huggingface.co/{q['repo']}/resolve/{q['revision']}/{name}", timeout=120) as r, pfad.open("wb") as f:
            shutil.copyfileobj(r, f, 1 << 22)
        if summe and _summe(pfad) != summe:
            pfad.unlink()
            raise SystemExit(f"Prüfsumme passt nicht: {name}")


def bauen(ziel: Path, arbeit: Path) -> None:
    from gliner import GLiNER
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer

    k = quellen()
    quelle, basis, roh = arbeit / "quelle", arbeit / "basis", arbeit / "export"
    laden(k["modell"], quelle)
    laden(k["grundmodell"], basis)
    einstellung = json.loads((quelle / "gliner_config.json").read_text(encoding="utf-8"))
    einstellung["model_name"] = str(basis)  # Tokenizer und Aufbau des Grundmodells vom festen Stand, nicht vom jeweils neuesten
    (quelle / "gliner_config.json").write_text(json.dumps(einstellung), encoding="utf-8")
    GLiNER.from_pretrained(str(quelle), local_files_only=True).export_to_onnx(str(roh), onnx_filename="fp32.onnx")

    datei = ziel / M.MODELLDATEI
    datei.parent.mkdir(parents=True, exist_ok=True)
    for name in M.DATEIEN[1:]:
        shutil.copy(roh / name, ziel / name)
    zwischen = arbeit / "worttabelle.onnx"
    quantize_dynamic(roh / "fp32.onnx", zwischen, op_types_to_quantize=["Gather"], weight_type=QuantType.QUInt8)
    q = MatMulNBitsQuantizer(str(zwischen), bits=k["bits"], block_size=32, is_symmetric=True, accuracy_level=4)
    q.process()
    q.model.save_model_to_file(str(datei), False)
    manifest = {"modell": {x: k["modell"][x] for x in ("repo", "revision", "lizenz")}, "bits": k["bits"], "dateien": {name: _summe(ziel / name) for name in M.DATEIEN}}
    (ziel / M.MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"ziel": str(ziel), "bytes": datei.stat().st_size, "dateien": manifest["dateien"]}))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ziel", type=Path, required=True)
    ap.add_argument("--arbeit", type=Path, default=None, help="Zwischenablage für Original und Export; ohne Angabe eine vorübergehende, die danach gelöscht wird")
    a = ap.parse_args(argv)
    if a.arbeit is not None:
        bauen(a.ziel.resolve(), a.arbeit.resolve())
        return 0
    with tempfile.TemporaryDirectory() as t:
        bauen(a.ziel.resolve(), Path(t))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
