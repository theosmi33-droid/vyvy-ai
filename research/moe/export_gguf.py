"""Export a MicroMoE (a Qwen2-layout decoder with experts behind a router) as a GGUF file that stock llama.cpp loads: architecture "llama" with experts.

Why this works without a change to llama.cpp. llama.cpp's "llama" architecture already runs experts (the Mixtral layout): a router
`ffn_gate_inp`, stacked expert tensors `ffn_gate_exps`, `ffn_up_exps`, `ffn_down_exps`, softmax over all experts, top-k, weights renormalised
to sum 1 - exactly what micromoe.py computes. What differs from a Qwen2 file, and how each point is handled:

  * Qwen2 rotates query and key in the "neox" pair layout, the "llama" architecture in the interleaved layout. The converter of
    llama.cpp permutes the rows of the query and key weights (and their biases) for exactly this; `permute` below is the same function.
  * Qwen2 has biases on query, key and value; the "llama" loader accepts them as optional tensors.
  * Every layer of the "llama" architecture is either dense or MoE (decided by the expert count). A layer that carries no experts here
    is written with all experts equal and a zero router: the softmax is uniform, any top-k of equal experts weighted 1/k sums to one
    expert, so the function is unchanged (the price is the memory of the copies; this is a compatibility file, not a compact one).
  * Delta experts (one shared MLP plus a low-rank change of the output of each expert) are materialised: with h the hidden activation of
    the shared MLP, expert e computes down(h) + (h a_e) b_e = (down + (a_e b_e)^T) h, an ordinary expert whose down projection is
    down + (a_e b_e)^T and whose gate and up projections are the shared ones. The compression of the delta form is NOT kept in this file.
  * The stock "qwen2moe" architecture would need a shared expert and does not normalise the top-k weights, which is why it is not used.

The tokenizer of a real model is copied from its published GGUF (`copy_tokenizer_from`); the self-test writes a tiny stand-in vocabulary,
because it compares logits for token ids only.

    python research/moe/export_gguf.py --base Qwen/Qwen2.5-0.5B-Instruct --micromoe DIR --tokenizer-from base.gguf --out model.gguf
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import micromoe  # noqa: E402


def permute(weights: np.ndarray, n_head: int) -> np.ndarray:
    """convert_hf_to_gguf.LlamaModel.permute: rows of the neox pair layout to the interleaved pair layout (weights and biases)."""
    return weights.reshape(n_head, 2, weights.shape[0] // n_head // 2, *weights.shape[1:]).swapaxes(1, 2).reshape(weights.shape)


def f32(t: torch.Tensor) -> np.ndarray:
    return t.detach().float().cpu().numpy().astype(np.float32, copy=False)


def layer_experts(mlp, experts: int, topk: int) -> dict[str, np.ndarray]:
    """Router and stacked expert tensors of one layer as numpy arrays in the llama.cpp layout (expert first)."""
    if isinstance(mlp, micromoe.MoEMLP):
        router = f32(mlp.router.weight)
        if mlp.kind == "full":
            gate = np.stack([f32(x.gate_proj.weight) for x in mlp.moe_experts])
            up = np.stack([f32(x.up_proj.weight) for x in mlp.moe_experts])
            down = np.stack([f32(x.down_proj.weight) for x in mlp.moe_experts])
        else:
            d = mlp.dense
            gate = np.stack([f32(d.gate_proj.weight)] * experts)
            up = np.stack([f32(d.up_proj.weight)] * experts)
            a, b = f32(mlp.a), f32(mlp.b)
            down = np.stack([f32(d.down_proj.weight) + (a[e] @ b[e]).T for e in range(experts)])
        return {"router": router, "gate": gate, "up": up, "down": down}
    gate = np.stack([f32(mlp.gate_proj.weight)] * experts)
    up = np.stack([f32(mlp.up_proj.weight)] * experts)
    down = np.stack([f32(mlp.down_proj.weight)] * experts)
    return {"router": np.zeros((experts, gate.shape[2]), dtype=np.float32), "gate": gate, "up": up, "down": down}


def dummy_vocabulary(n: int) -> dict:
    """A stand-in sentencepiece vocabulary of n entries (ids 0 unknown, 1 and 2 control, 3 the newline byte)."""
    tokens = ["<unk>", "<s>", "</s>", "<0x0A>"] + [f"tok{i}" for i in range(4, n)]
    types = [2, 3, 3, 6] + [1] * (n - 4)
    return {"model": "llama", "tokens": tokens, "scores": [0.0] * n, "types": types, "bos": 1, "eos": 2, "unk": 0}


def copy_tokenizer_from(gguf_path: Path) -> dict:
    """The tokenizer.* key-value pairs of a published GGUF of the same base model, as plain Python values."""
    import gguf

    reader = gguf.GGUFReader(str(gguf_path))
    out = {}
    for key, field in reader.fields.items():
        if key.startswith("tokenizer."):
            out[key] = field.contents()
    if not out:
        raise ValueError(f"{gguf_path} has no tokenizer entries")
    return out


def export(model, out_path: Path, *, experts: int, topk: int, vocab: dict | None = None, tokenizer: dict | None = None, name: str = "vyvy-micromoe") -> dict:
    """Write the model (dense layers and MoE layers of a Qwen2-layout decoder) to out_path as a float32 GGUF, architecture llama."""
    import gguf

    cfg = model.config
    hidden, heads, kv_heads = cfg.hidden_size, cfg.num_attention_heads, cfg.num_key_value_heads
    head_dim = getattr(cfg, "head_dim", None) or hidden // heads
    if head_dim * heads != hidden:
        raise ValueError("the llama architecture needs hidden_size == heads x head_dim")
    theta = getattr(cfg, "rope_theta", None) or (getattr(cfg, "rope_parameters", None) or {}).get("rope_theta", 10000.0)
    n_vocab = model.get_input_embeddings().weight.shape[0]
    w = gguf.GGUFWriter(str(out_path), "llama")
    w.add_string("general.name", name)
    w.add_uint32("llama.context_length", int(cfg.max_position_embeddings))
    w.add_uint32("llama.embedding_length", hidden)
    w.add_uint32("llama.block_count", cfg.num_hidden_layers)
    w.add_uint32("llama.feed_forward_length", cfg.intermediate_size)
    w.add_uint32("llama.attention.head_count", heads)
    w.add_uint32("llama.attention.head_count_kv", kv_heads)
    w.add_float32("llama.attention.layer_norm_rms_epsilon", float(cfg.rms_norm_eps))
    w.add_float32("llama.rope.freq_base", float(theta))
    w.add_uint32("llama.rope.dimension_count", head_dim)
    w.add_uint32("llama.expert_count", experts)
    w.add_uint32("llama.expert_used_count", topk)
    w.add_uint32("llama.vocab_size", n_vocab)
    w.add_uint32("general.file_type", 0)
    if tokenizer is not None:
        for key, value in tokenizer.items():
            if isinstance(value, str):
                w.add_string(key, value)
            elif isinstance(value, bool):
                w.add_bool(key, value)
            elif isinstance(value, (int, np.integer)):
                w.add_uint32(key, int(value))
            else:
                w.add_array(key, list(value))
    else:
        v = vocab or dummy_vocabulary(n_vocab)
        w.add_string("tokenizer.ggml.model", v["model"])
        w.add_array("tokenizer.ggml.tokens", v["tokens"])
        w.add_array("tokenizer.ggml.scores", v["scores"])
        w.add_array("tokenizer.ggml.token_type", v["types"])
        w.add_uint32("tokenizer.ggml.bos_token_id", v["bos"])
        w.add_uint32("tokenizer.ggml.eos_token_id", v["eos"])
        w.add_uint32("tokenizer.ggml.unknown_token_id", v["unk"])

    w.add_tensor("token_embd.weight", f32(model.get_input_embeddings().weight))
    w.add_tensor("output_norm.weight", f32(model.model.norm.weight))
    if not cfg.tie_word_embeddings:
        w.add_tensor("output.weight", f32(model.lm_head.weight))
    for i, block in enumerate(model.model.layers):
        at, p = block.self_attn, f"blk.{i}"
        w.add_tensor(f"{p}.attn_norm.weight", f32(block.input_layernorm.weight))
        w.add_tensor(f"{p}.attn_q.weight", permute(f32(at.q_proj.weight), heads))
        w.add_tensor(f"{p}.attn_k.weight", permute(f32(at.k_proj.weight), kv_heads))
        w.add_tensor(f"{p}.attn_v.weight", f32(at.v_proj.weight))
        w.add_tensor(f"{p}.attn_output.weight", f32(at.o_proj.weight))
        if at.q_proj.bias is not None:
            w.add_tensor(f"{p}.attn_q.bias", permute(f32(at.q_proj.bias), heads))
            w.add_tensor(f"{p}.attn_k.bias", permute(f32(at.k_proj.bias), kv_heads))
            w.add_tensor(f"{p}.attn_v.bias", f32(at.v_proj.bias))
        w.add_tensor(f"{p}.ffn_norm.weight", f32(block.post_attention_layernorm.weight))
        e = layer_experts(block.mlp, experts, topk)
        w.add_tensor(f"{p}.ffn_gate_inp.weight", e["router"])
        w.add_tensor(f"{p}.ffn_gate_exps.weight", e["gate"])
        w.add_tensor(f"{p}.ffn_up_exps.weight", e["up"])
        w.add_tensor(f"{p}.ffn_down_exps.weight", e["down"])
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file(progress=False)
    w.close()
    return {"path": str(out_path), "bytes": out_path.stat().st_size, "architecture": "llama", "experts": experts, "expert_used": topk,
            "layers": cfg.num_hidden_layers, "dtype": "F32", "tokenizer": "copied" if tokenizer is not None else "stand-in"}


def main(argv: list[str] | None = None) -> int:
    from transformers import AutoModelForCausalLM

    import upcycle_moe

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base", required=True)
    p.add_argument("--micromoe", type=Path, required=True, help="directory written by upcycle_moe.py (weights, configuration, specification)")
    p.add_argument("--tokenizer-from", type=Path, required=True, help="a published GGUF of the same base model; its tokenizer entries are copied")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    from vsae.model import spec

    spec.verify(a.micromoe)  # refuses pickle files, changed weights, wrong tensor shapes
    model = AutoModelForCausalLM.from_pretrained(a.base, revision=upcycle_moe.pinned_revision(a.base), torch_dtype=torch.float32).eval()
    _, cfg = micromoe.load(model, a.micromoe)
    report = export(model, a.out, experts=cfg["experts"], topk=cfg["topk"], tokenizer=copy_tokenizer_from(a.tokenizer_from))
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
