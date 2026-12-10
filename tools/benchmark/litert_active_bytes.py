#!/usr/bin/env python3
"""Bytes one decode step reads from a LiteRT-LM model, from the model's own graph (never transferred from a GGUF of the same model: another container, another quantisation, another packing). The `.litertlm`
file is unpacked (`litert-lm unpack`) into TFLite models; for each model every constant weight tensor is classified by the operator that uses it:

  read in full per step  weights of FULLY_CONNECTED, BATCH_MATMUL, CONV_2D, DEPTHWISE_CONV_2D, TRANSPOSE_CONV, and every other operator that is not a lookup
  one row per step       tables of GATHER, EMBEDDING_LOOKUP (only the looked-up row is read)

Sizes are the stored byte lengths of the buffers (packed int4 counts half a byte per value), so the figure is the weight traffic of one token without the KV cache. A tensor used by several operators is
counted once per operator that reads it in full. Needs the `tflite` package (flatbuffer bindings); development only.

    python tools/benchmark/litert_active_bytes.py <folder with .tflite files> [--out active.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

LOOKUP_OPS = {"GATHER", "EMBEDDING_LOOKUP", "GATHER_ND"}


def analyse(path: Path) -> dict:
    import tflite  # type: ignore

    data = path.read_bytes()
    model = tflite.Model.GetRootAsModel(data, 0)
    opcodes = []
    for i in range(model.OperatorCodesLength()):
        oc = model.OperatorCodes(i)
        code = max(oc.BuiltinCode(), oc.DeprecatedBuiltinCode())
        opcodes.append(next((n for n, v in vars(tflite.BuiltinOperator).items() if v == code and not n.startswith("_")), str(code)))
    out = {"file": path.name, "bytes_on_disk": len(data), "subgraphs": []}
    for s in range(model.SubgraphsLength()):
        sg = model.Subgraphs(s)
        buf_len = {}
        tensors = {}
        for t in range(sg.TensorsLength()):
            tn = sg.Tensors(t)
            b = model.Buffers(tn.Buffer())
            n = b.DataLength() if b is not None else 0
            if n:
                tensors[t] = {"bytes": n, "type": tn.Type(), "shape": [tn.Shape(i) for i in range(tn.ShapeLength())], "name": (tn.Name() or b"").decode("utf-8", "replace")}
        read_full: Counter = Counter()
        lookup_total = lookup_row = 0
        by_op: dict[str, int] = defaultdict(int)
        for o in range(sg.OperatorsLength()):
            op = sg.Operators(o)
            name = opcodes[op.OpcodeIndex()]
            for k in range(op.InputsLength()):
                ti = op.Inputs(k)
                if ti in tensors:
                    tb = tensors[ti]["bytes"]
                    if name in LOOKUP_OPS:
                        rows = max(tensors[ti]["shape"] or [1])
                        lookup_total += tb
                        lookup_row += tb // max(rows, 1)
                    else:
                        read_full[ti] += 1
                        by_op[name] += tb
        full = sum(tensors[t]["bytes"] * c for t, c in read_full.items())
        types = Counter()
        for t in read_full:
            types[str(tensors[t]["type"])] += tensors[t]["bytes"]
        out["subgraphs"].append({"index": s, "constant_bytes": sum(v["bytes"] for v in tensors.values()), "read_in_full_bytes": full, "lookup_table_bytes": lookup_total, "lookup_row_bytes": lookup_row,
                                 "bytes_read_per_step": full + lookup_row, "by_operator": dict(by_op), "bytes_by_tensor_type": dict(types), "operators": sg.OperatorsLength()})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    res = [analyse(p) for p in sorted(a.folder.rglob("*.tflite"))]
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
