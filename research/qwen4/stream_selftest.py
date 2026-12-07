#!/usr/bin/env python3
"""Self-test of the layer-streamed Qwen4 reference on a tiny random model of the same architecture: the streamed forward must equal the stock transformers forward.

Builds a small Qwen4MoeForCausalLM from the original config (sizes shrunk), writes it with save_pretrained (so the n-gram table is stored in its sharded layout),
and compares the last hidden state of the stock model with the streamed one (layers built one at a time from the files, PLE rows read from the files by byte
range, router and PLE hooks installed but inactive). Then checks the hooks: a mask that keeps all experts changes nothing, a mask that keeps fewer does, and
PLE off changes the result.

    python research/qwen4/stream_selftest.py --config DIR_WITH_config.json --out report.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import torch
import transformers

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stream_eval as se  # noqa: E402


def tiny_config(src: Path):
    cfg = transformers.AutoConfig.from_pretrained(src)
    tc = cfg.text_config
    for k, v in dict(hidden_size=64, num_hidden_layers=4, num_attention_heads=4, num_key_value_heads=2, head_dim=16, linear_key_head_dim=16, linear_value_head_dim=16,
                     linear_num_key_heads=2, linear_num_value_heads=4, num_experts=8, num_experts_per_tok=2, moe_intermediate_size=32, shared_expert_intermediate_size=32,
                     vocab_size=1024, hc_lowrank=16, ple_embed_dim=64, ngram_vocab_size_base=5000, split_ngram_parts=4).items():
        setattr(tc, k, v)
    tc.layer_types = list(tc.layer_types[:4])
    tc.ple_layer_ids = [1]
    for k, v in dict(indexer_n_heads=2, indexer_head_dim=16, indexer_budget=8, indexer_compress_ratio=2).items():
        if hasattr(tc, k):
            setattr(tc, k, v)
    return cfg


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    torch.manual_seed(0)
    cfg = tiny_config(a.config)
    model = transformers.AutoModelForCausalLM.from_config(cfg).float().eval()
    with torch.no_grad():
        for prm in model.parameters():
            prm.normal_(0, 0.15)
    tmp = Path(tempfile.mkdtemp())
    # Weights as the original stores them: bf16, fused expert tensors, the n-gram table in equal shards (save_pretrained would write the older per-expert layout).
    with torch.no_grad():
        for prm in model.parameters():
            prm.copy_(prm.to(torch.bfloat16).float())  # the stock model and the files hold the same rounded numbers
    from safetensors.torch import save_file  # noqa: PLC0415
    sd = {k: v.detach().clone() for k, v in model.state_dict().items()}
    for k in [k for k in sd if k.endswith("ngram_embedding.weight")]:
        table = sd.pop(k)
        parts = 4
        step = table.shape[0] // parts
        for j in range(parts):
            sd[f"{k[:-len('.weight')]}.shard_{j}.weight"] = table[j * step:(j + 1) * step].contiguous()
    sd = {k: (v.to(torch.bfloat16) if v.is_floating_point() else v).contiguous() for k, v in sd.items()}
    save_file(sd, str(tmp / "model.safetensors"))
    wm = {k: "model.safetensors" for k in sd}
    ck = se.Checkpoint(wm, str(tmp))
    shard_names = sorted(n for n in wm if "ngram_embedding.shard_" in n)
    rep: dict = {"ngram_shards": len(shard_names), "sample_keys": list(wm)[:6]}
    prefix = "model."
    fetcher = None
    if shard_names:
        h, _ = ck.header(wm[shard_names[0]])
        rows, dim = h[shard_names[0]]["shape"]
        fetcher = se.RowFetcher(ck, shard_names[0].rsplit(".shard_", 1)[0], len(shard_names), rows, dim, threads=4)
    ids = torch.randint(1, 1000, (2, 24))
    with torch.no_grad():
        ref = model.model(ids).last_hidden_state
    s = se.Streamed(cfg, ck, prefix, fetcher)

    def stream(flag=None, mask=None):
        st = s.prepare(ids)
        se.State.ple_flag = flag
        se.State.masks = {}
        for i in range(s.n_layers):
            layer = s.layer_module(i)
            se.State.layer = i
            if mask is not None:
                se.State.masks = {i: mask}
            s.run_layer(layer, st)
        se.State.ple_flag, se.State.masks = None, {}
        return s.final_hidden(st)

    full = stream()
    rep["parity_max_abs_diff"] = float((full - ref).abs().max())
    rep["parity_ok"] = bool(torch.allclose(full, ref, atol=2e-3, rtol=2e-3))
    keep_all = torch.ones(2, cfg.text_config.num_experts, dtype=torch.bool)
    rep["mask_all_equals_original"] = bool(torch.allclose(stream(mask=keep_all), full, atol=1e-6))
    few = keep_all.clone()
    few[:, 2:] = False
    rep["pruned_differs"] = float((stream(mask=few) - full).abs().max())
    rep["ple_off_differs"] = float((stream(flag=torch.zeros(2, 1, 1)) - full).abs().max())
    rep["ple_buffers_match"] = s.ple_check
    rep["ple_rows_fetched"] = fetcher.requests if fetcher else 0
    rep["ok"] = rep["parity_ok"] and rep["mask_all_equals_original"] and rep["pruned_differs"] > 1e-4 and rep["ple_off_differs"] > 1e-4 and all(s.ple_check.values())
    a.out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(rep, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
