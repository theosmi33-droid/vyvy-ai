"""Wandelt gliner_multi_pii-v1 selbst aus dem Original um, auch quantisiert. Nur in einem Prüflauf auf GitHub; die Dateien bleiben auf dem Läufer.

    pii_umwandeln.py --variante fp32|q8|q4 --ziel DIR --arbeit DIR

fp32: unverändert exportiert. q8 und q4: Gewichte der Matrixmultiplikationen auf 8 oder 4 Bit (die Rechnung bleibt in Gleitkomma), die Worttabelle auf 8 Bit. Die Quellen stehen mit Stand und Prüfsumme in
tools/live/pii_modelle.json; Werkzeuge (torch, gliner, onnx) gehören nur zur Umwandlung, nicht zur Laufzeit."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import pii_bench as P  # noqa: E402

VARIANTEN = {"fp32": None, "q8": 8, "q4": 4}


def umwandeln(variante: str, ziel: Path, arbeit: Path) -> Path:
    quelle, basis, roh = arbeit / "quelle", arbeit / "basis", arbeit / "export"
    P.laden("gliner-multi-original", quelle)  # prüft Ort (nur Prüflauf) und Prüfsummen
    P.laden("mdeberta-basis", basis)
    einstellung = json.loads((quelle / "gliner_config.json").read_text(encoding="utf-8"))
    einstellung["model_name"] = str(basis)  # Tokenizer und Aufbau des Grundmodells vom festen Stand, nicht vom jeweils neuesten
    (quelle / "gliner_config.json").write_text(json.dumps(einstellung), encoding="utf-8")
    from gliner import GLiNER

    GLiNER.from_pretrained(str(quelle), local_files_only=True).export_to_onnx(str(roh), onnx_filename="fp32.onnx")
    (ziel / "onnx").mkdir(parents=True, exist_ok=True)
    for name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "added_tokens.json", "spm.model", "gliner_config.json"):
        if (roh / name).is_file():
            shutil.copy(roh / name, ziel / name)
    datei = ziel / "onnx" / f"{variante}.onnx"
    if VARIANTEN[variante] is None:
        shutil.move(roh / "fp32.onnx", datei)
    else:
        from onnxruntime.quantization import QuantType, quantize_dynamic
        from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer

        zwischen = arbeit / "worttabelle.onnx"
        quantize_dynamic(roh / "fp32.onnx", zwischen, op_types_to_quantize=["Gather"], weight_type=QuantType.QUInt8)
        q = MatMulNBitsQuantizer(str(zwischen), bits=VARIANTEN[variante], block_size=32, is_symmetric=True, accuracy_level=4)
        q.process()
        q.model.save_model_to_file(str(datei), False)
    print(json.dumps({"variante": variante, "bytes": datei.stat().st_size, "fp32_bytes": (ziel / "onnx" / "fp32.onnx").stat().st_size if variante == "fp32" else None}))
    return datei


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variante", choices=sorted(VARIANTEN), required=True)
    ap.add_argument("--ziel", type=Path, required=True)
    ap.add_argument("--arbeit", type=Path, required=True)
    a = ap.parse_args(argv)
    umwandeln(a.variante, a.ziel.resolve(), a.arbeit.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
