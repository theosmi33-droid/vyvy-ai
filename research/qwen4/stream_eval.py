#!/usr/bin/env python3
"""Qwen4 layer-streamed reference: the ORIGINAL model's behaviour without holding the model in memory, and every reduction measured against it.

One layer at a time is built from the checkpoint files (fp32 on CPU), applied to all samples, and freed. The n-gram (PLE) table of 20.5 B parameters is never
loaded: the needed rows (16 per token) are read by HTTP range request (or from a local file in the self-test), with the hashing of the original code.
Because the original runs layer by layer, the same pass yields

  - cross-entropy / perplexity / top-1 agreement / KL of the unchanged original on German text (the reference every reduction is measured against),
  - the same numbers for variants: PLE removed, and experts pruned to K per layer by different rules (the router of the removed experts is masked, which is
    exactly the softmax over the kept ones),
  - calibration statistics per expert from the unpruned model on DIFFERENT German text (routing frequency, router-weight mass, mean output norm, REAP score),
    so selections by weight norm, frequency, gate mass, activation norm and REAP can be compared on text they did not see.

Nothing here claims quality of a product model; it measures where the language ability of Qwen4 sits. Cloud runner only (CPU, fp32).
    python research/qwen4/stream_eval.py --ckpt DIR --index FILE --tokenizer DIR --texts texts.json --out report.json [--local-ple]
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import torch
import torch.nn.functional as F
import transformers
from torch import nn
from transformers.models.qwen4_moe import modeling_qwen4_moe as M

BF16 = torch.bfloat16
_ORIG_NGRAM = M.Qwen4MoeTextNGramEmbedding


# ------------------------------------------------------------------ checkpoint access


def bf16_bytes_to_tensor(raw: bytes, shape: list[int], dtype: str) -> torch.Tensor:
    if dtype == "BF16":
        return torch.frombuffer(bytearray(raw), dtype=torch.bfloat16).reshape(shape).to(torch.float32)
    if dtype == "F32":
        return torch.frombuffer(bytearray(raw), dtype=torch.float32).reshape(shape).clone()
    if dtype == "F16":
        return torch.frombuffer(bytearray(raw), dtype=torch.float16).reshape(shape).to(torch.float32)
    if dtype == "I64":
        return torch.frombuffer(bytearray(raw), dtype=torch.int64).reshape(shape).clone()
    raise ValueError(f"dtype {dtype}")


class Checkpoint:
    """weight_map (name -> file) plus a local directory and/or a URL base. A file that is not in the directory is read from the URL by byte range (the n-gram
    shards and the few tensors of shard 11 that never need to land on the runner's disk). Headers are read once per file; tensors and rows on demand."""

    def __init__(self, weight_map: dict[str, str], source: str, fallback_url: str = "") -> None:
        self.map, self.source, self.fallback = weight_map, source, fallback_url
        self.headers: dict[str, tuple[dict, int]] = {}
        self.resolved: dict[str, str] = {}

    def _read(self, file: str, start: int, n: int) -> bytes:
        local = Path(self.source) / file if self.source and not self.source.startswith("http") else None
        if local is not None and local.exists():
            with open(local, "rb") as f:
                f.seek(start)
                return f.read(n)
        base = self.source if self.source.startswith("http") else self.fallback
        if not base:
            raise FileNotFoundError(file)
        last = ""
        for attempt in range(8):
            url = self.resolved.get(file) or base + file
            req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{start + n - 1}"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = r.read()
                    if file not in self.resolved and r.geturl() != url:
                        self.resolved[file] = r.geturl()  # the CDN address behind the hub redirect: later ranges skip the hub (and its rate limit)
                if len(data) == n:
                    return data
                last = f"short read {len(data)} of {n}"
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code}"
                if e.code in (401, 403):
                    self.resolved.pop(file, None)  # signed address expired: resolve again through the hub
            except OSError as e:
                last = f"{type(e).__name__}: {e}"
            time.sleep(min(60, 2 ** attempt))
        raise RuntimeError(f"range read failed: {file} {start}+{n} ({last})")

    def header(self, file: str) -> tuple[dict, int]:
        if file not in self.headers:
            n = struct.unpack("<Q", self._read(file, 0, 8))[0]
            self.headers[file] = (json.loads(self._read(file, 8, n)), 8 + n)
        return self.headers[file]

    def tensor(self, name: str) -> torch.Tensor:
        file = self.map[name]
        h, base = self.header(file)
        m = h[name]
        a, b = m["data_offsets"]
        return bf16_bytes_to_tensor(self._read(file, base + a, b - a), m["shape"], m["dtype"])

    def row_bytes(self, name: str, row: int, width: int) -> bytes:
        file = self.map[name]
        h, base = self.header(file)
        m = h[name]
        return self._read(file, base + m["data_offsets"][0] + row * width, width)


class RowFetcher:
    """Rows of the concatenated n-gram table: global row r -> shard j = r // rows_per_shard, local row; 16 heads x 128 values per token."""

    def __init__(self, ck: Checkpoint, prefix: str, n_shards: int, rows_per_shard: int, dim: int, threads: int = 8) -> None:
        self.ck, self.prefix, self.n, self.rows, self.dim, self.threads = ck, prefix, n_shards, rows_per_shard, dim, threads
        self.cache: dict[int, torch.Tensor] = {}
        self.requests = 0

    def _name(self, j: int) -> str:
        return f"{self.prefix}.shard_{j}.weight"

    def _one(self, r: int) -> tuple[int, torch.Tensor]:
        j, local = divmod(r, self.rows)
        raw = self.ck.row_bytes(self._name(j), local, self.dim * 2)
        return r, bf16_bytes_to_tensor(raw, [self.dim], "BF16")

    def rows_for(self, ids: torch.Tensor) -> torch.Tensor:
        uniq = sorted({int(x) for x in ids.flatten().tolist()} - set(self.cache))
        for j in {u // self.rows for u in uniq}:  # headers first, single-threaded
            self.ck.header(self.ck.map[self._name(j)])
        if uniq:
            with ThreadPoolExecutor(self.threads) as ex:
                for r, t in ex.map(self._one, uniq):
                    self.cache[r] = t
            self.requests += len(uniq)
        flat = torch.stack([self.cache[int(x)] for x in ids.flatten().tolist()])
        return flat.reshape(*ids.shape, self.dim)


class FetchingNGram(nn.Module):
    """Same hashing as Qwen4MoeTextNGramEmbedding, rows come from the fetcher instead of a resident 20 B parameter table. Buffers match the original's names,
    so the checkpoint's own multipliers/offsets overwrite (and thereby check) the computed ones."""

    fetcher: RowFetcher | None = None

    def __init__(self, config, embedding_dim: int, layer_idx: int, ple_layer_index: int = 0) -> None:
        super().__init__()
        self.layer_idx, self.ngram_size, self.context_len = layer_idx, config.ngram_size, config.ngram_size - 1
        self.heads_per_ngram = config.heads_per_ngram
        self.ngram_heads = (config.ngram_size - 1) * config.heads_per_ngram
        self.eos_token_id = config.eos_token_id[0] if isinstance(config.eos_token_id, list) else config.eos_token_id
        sizes, offsets, total = [], [], 0
        for h in range(self.ngram_heads):
            s = M._find_nth_prime_after(config.ngram_vocab_size_base - 1, ple_layer_index * self.ngram_heads + h + 1)
            sizes.append(s)
            offsets.append(total)
            total += s
        self.layer_multipliers = nn.Buffer(M._build_layer_multipliers(config.vocab_size, config.ngram_size, ple_layer_index, config.seed))
        self.ngram_heads_vocab_sizes = nn.Buffer(torch.tensor(sizes, dtype=torch.long))
        self.ngram_heads_offsets = nn.Buffer(torch.tensor(offsets, dtype=torch.long))
        self.total_vocab_size = total
        self.head_dim = embedding_dim // self.ngram_heads
        self._shift = _ORIG_NGRAM._shift_right_ignore_eos

    def forward(self, input_ids: torch.Tensor, cache=None, **kwargs) -> torch.Tensor:
        input_ids = input_ids.long()
        prev = input_ids.new_full((input_ids.shape[0], self.context_len), self.eos_token_id)
        history = torch.cat([prev, input_ids], dim=-1)
        shifted = [self._shift(self, history, s, **kwargs) for s in range(self.ngram_size)]
        blocks = []
        for ngram in range(2, self.ngram_size + 1):
            a = (ngram - 2) * self.heads_per_ngram
            b = a + self.heads_per_ngram
            mixed = shifted[0] * self.layer_multipliers[0]
            for pos in range(1, ngram):
                mixed = torch.bitwise_xor(mixed, shifted[pos] * self.layer_multipliers[pos])
            ids = torch.remainder(mixed.unsqueeze(-1), self.ngram_heads_vocab_sizes[a:b].view(1, 1, -1)) + self.ngram_heads_offsets[a:b].view(1, 1, -1)
            blocks.append(ids)
        ngram_ids = torch.cat(blocks, dim=-1)[:, -input_ids.shape[1]:]
        out = FetchingNGram.fetcher.rows_for(ngram_ids)  # [B, S, heads, dim]
        if State.ple_bits is not None:
            bits = torch.tensor(State.ple_bits)
            for b in {x for x in State.ple_bits if x}:
                sel = bits == b
                out[sel] = fake_quant(out[sel], b, out.shape[-1])
        return out.flatten(-2)


def fake_quant(t: torch.Tensor, bits: int, group: int) -> torch.Tensor:
    """Symmetric absmax quantisation per group along the last dimension, returned as floats. A TOLERANCE measurement, not native inference: the storage cost is
    bits + 16/group (one fp16 scale per group) and nothing is packed here."""
    if bits >= 16:
        return t
    shape = t.shape
    g = t.reshape(-1, shape[-1] // group, group)
    qmax = 2 ** (bits - 1) - 1 if bits > 1 else 1
    scale = g.abs().amax(dim=-1, keepdim=True).clamp(min=1e-8) / qmax
    return (torch.round(g / scale).clamp(-qmax - (1 if bits > 1 else 0), qmax) * scale).reshape(shape)


QUANT_NAMES = ("gate_proj", "up_proj", "down_proj", "q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj", "gate_up_proj")
KEEP_HIGH = ("mlp.gate.weight", "shared_expert_gate", "hyper_connection", "conv1d", "A_log", "dt_bias", "norm", "indexer", "in_proj_a", "in_proj_b", "ple.")  # control tensors, router, PLE parts


# ------------------------------------------------------------------ state shared by the patched pieces


class State:
    layer = -1
    masks: dict[int, torch.Tensor] = {}  # layer -> bool [B, E] kept experts per sample (eval group)
    ple_flag: torch.Tensor | None = None  # float [B,1,1]
    ple_bits: list[int] | None = None  # per sample precision of the fetched n-gram rows (0: as stored)
    collect: dict | None = None  # calibration statistics of the layer in progress


def router_forward(self, hidden_states):
    hs = hidden_states.reshape(-1, self.hidden_dim)
    logits = F.linear(hs, self.weight)
    mask = State.masks.get(State.layer)
    if mask is not None:
        per = hs.shape[0] // mask.shape[0]
        logits = logits.masked_fill(~mask.repeat_interleave(per, 0), float("-inf"))
    probs = F.softmax(logits, dtype=torch.float, dim=-1)
    val, idx = torch.topk(probs, self.top_k, dim=-1)
    if self.norm_topk_prob:
        val = val / val.sum(dim=-1, keepdim=True)
    return logits, val.to(logits.dtype), idx


def experts_forward(self, hidden_states, top_k_index, top_k_weights):
    out = torch.zeros_like(hidden_states)
    stats = State.collect
    for e in sorted({int(x) for x in top_k_index.unique().tolist()}):
        tok, slot = torch.where(top_k_index == e)
        cur = hidden_states[tok]
        gate, up = F.linear(cur, self.gate_up_proj[e]).chunk(2, dim=-1)
        y = F.linear(self.act_fn(gate) * up, self.down_proj[e])
        w = top_k_weights[tok, slot, None]
        if stats is not None:
            n = y.norm(dim=-1)
            stats["count"][e] += tok.numel()
            stats["gate_sum"][e] += float(w.sum())
            stats["out_norm_sum"][e] += float(n.sum())
            stats["reap_sum"][e] += float((w[:, 0] * n).sum())
        out.index_add_(0, tok, (y * w).to(out.dtype))
    return out


def ple_forward_factory(orig):
    def fwd(self, *a, **k):
        out = orig(self, *a, **k)
        return out if State.ple_flag is None else out * State.ple_flag
    return fwd


# ------------------------------------------------------------------ the streamed model


def selections(norms: torch.Tensor, stats: dict, sizes: list[int]) -> dict[str, dict[int, torch.Tensor]]:
    """Keep-masks [E] per rule and size. Rules: norm (weights only), freq, gate (router-weight mass), act (mean output norm), reap (mean gate x output norm)."""
    e = norms.shape[0]
    cnt = torch.tensor(stats["count"], dtype=torch.float64).clamp(min=1)
    score = {"norm": norms.double(), "freq": torch.tensor(stats["count"], dtype=torch.float64), "gate": torch.tensor(stats["gate_sum"], dtype=torch.float64),
             "act": torch.tensor(stats["out_norm_sum"], dtype=torch.float64) / cnt, "reap": torch.tensor(stats["reap_sum"], dtype=torch.float64) / cnt}
    out: dict[str, dict[int, torch.Tensor]] = {}
    for rule, sc in score.items():
        out[rule] = {}
        for k in sizes:
            keep = torch.zeros(e, dtype=torch.bool)
            keep[torch.argsort(-sc, stable=True)[:k]] = True
            out[rule][k] = keep
    return out


class Streamed:
    def __init__(self, cfg, ck: Checkpoint, prefix: str, fetcher: RowFetcher | None) -> None:
        self.cfg, self.tc, self.ck, self.prefix = cfg, cfg.text_config if hasattr(cfg, "text_config") else cfg, ck, prefix
        M.Qwen4MoeTextNGramEmbedding = FetchingNGram
        FetchingNGram.fetcher = fetcher
        M.Qwen4MoeTextTopKRouter.forward = router_forward
        M.Qwen4MoeTextExperts.forward = experts_forward
        M.Qwen4MoeTextPLELayer.forward = ple_forward_factory(M.Qwen4MoeTextPLELayer.forward)
        tc = self.tc
        self.embed = nn.Embedding(tc.vocab_size, tc.hidden_size)
        self.rotary = M.Qwen4MoeTextRotaryEmbedding(config=tc)
        self.mixer = M.Qwen4MoeTextGatedResidual(tc, use_combine=False)
        self.lm_head = nn.Linear(tc.hidden_size, tc.vocab_size, bias=False)
        self._load(self.embed, f"{prefix}embed_tokens.")
        self._load(self.mixer, f"{prefix}hyper_connection_mixer.")
        self.lm_head.weight.data = self.ck.tensor("lm_head.weight")
        self.n_layers = tc.num_hidden_layers
        self.ple_check: dict[str, bool] = {}

    def _load(self, module: nn.Module, pre: str, strict: bool = True) -> list[str]:
        sd = {n[len(pre):]: self.ck.tensor(n) for n in self.ck.map if n.startswith(pre) and "ngram_embedding.shard_" not in n}
        res = module.load_state_dict(sd, strict=False)
        bad = [k for k in res.missing_keys if "ngram_embedding" not in k]
        if strict and (bad or [k for k in res.unexpected_keys if "ngram_embedding" not in k]):
            raise RuntimeError(f"{pre}: missing {bad[:5]} unexpected {res.unexpected_keys[:5]}")
        return list(sd)

    def prepare(self, ids: torch.Tensor) -> dict:
        """The pieces of Qwen4MoeTextModel.forward before the layer loop."""
        tc = self.tc
        emb = self.embed(ids)
        pos = torch.arange(emb.shape[1]).view(1, 1, -1).expand(3, emb.shape[0], -1)
        mk = {"config": tc, "inputs_embeds": emb, "attention_mask": None, "cache": None}
        masks = {"indexed_attention": M.create_compression_mask(**mk), "linear_attention": M.create_recurrent_attention_mask(**mk)}
        conv_mask = masks["linear_attention"]
        ple_ids = ids
        if tc.ple_layer_ids and conv_mask is not None:
            eos = tc.eos_token_id[0] if isinstance(tc.eos_token_id, list) else tc.eos_token_id
            ple_ids = torch.where(conv_mask.bool(), ids, eos)
        return {"h": emb.repeat(1, 1, tc.hc_count), "pe": self.rotary(emb, pos), "masks": masks, "conv": conv_mask, "ple_ids": ple_ids}

    wbits = 16

    def quantise_layer(self, layer: nn.Module) -> None:
        for name, prm in layer.named_parameters():
            if self.wbits < 16 and prm.dim() >= 2 and any(k in name for k in QUANT_NAMES) and not any(k in name for k in KEEP_HIGH) and prm.shape[-1] % 64 == 0:
                prm.data = fake_quant(prm.data, self.wbits, 64)

    def layer_module(self, i: int) -> nn.Module:
        layer = M.Qwen4MoeTextDecoderLayer(self.tc, i).float()
        pre = f"{self.prefix}layers.{i}."
        if layer.ple is not None:  # the multipliers and offsets computed here must equal the ones stored in the checkpoint: it verifies the hashing
            emb = layer.ple.ple_embedding
            self.ple_check = {n: bool(torch.equal(getattr(emb, n), self.ck.tensor(f"{pre}ple.ple_embedding.{n}"))) for n in ("layer_multipliers", "ngram_heads_vocab_sizes", "ngram_heads_offsets")}
        self._load(layer, pre)
        self.quantise_layer(layer)
        return layer

    @torch.no_grad()
    def run_layer(self, layer, st: dict) -> None:
        st["h"] = layer(st["h"], position_embeddings=st["pe"], attention_mask=st["masks"]["indexed_attention"], conv_mask=st["conv"], cache=None, ple_input_ids=st["ple_ids"])

    @torch.no_grad()
    def final_hidden(self, st: dict) -> torch.Tensor:
        return self.mixer(st["h"])


def run(ck: Checkpoint, cfg, prefix: str, fetcher, calib: torch.Tensor, evals: torch.Tensor, variants: list[dict], sizes: list[int], log=print, wbits: int = 16) -> dict:
    """calib: [Bc, S] token ids (statistics, unpruned). evals: [Be, S] ids; every eval chunk is run once per variant. variants: dicts {name, ple, rule, k}."""
    torch.set_grad_enabled(False)
    s = Streamed(cfg, ck, prefix, fetcher)
    s.wbits = wbits
    tc = s.tc
    nb_v, nb_e = len(variants), evals.shape[0]
    ev_ids = evals.repeat(nb_v, 1)  # sample order: variant-major
    ev = s.prepare(ev_ids)
    ca = s.prepare(calib)
    State.ple_flag = torch.tensor([1.0 if v["ple"] else 0.0 for v in variants for _ in range(nb_e)]).view(-1, 1, 1)
    ple_bits = [v.get("ple_bits", 0) for v in variants for _ in range(nb_e)]
    sel_log: dict[int, dict] = {}
    t0 = time.time()
    for i in range(s.n_layers):
        layer = s.layer_module(i)
        State.layer = i
        E = tc.num_experts
        norms = (layer.mlp.experts.gate_up_proj.float().flatten(1).norm(dim=1) ** 2 + layer.mlp.experts.down_proj.float().flatten(1).norm(dim=1) ** 2).sqrt()
        stats = {k: [0.0] * E for k in ("count", "gate_sum", "out_norm_sum", "reap_sum")}
        State.collect, State.masks = stats, {}
        State.ple_flag_saved, State.ple_flag, State.ple_bits = State.ple_flag, None, None
        s.run_layer(layer, ca)  # calibration group: unpruned, PLE on
        State.collect, State.ple_flag, State.ple_bits = None, State.ple_flag_saved, ple_bits
        sels = selections(norms, stats, sizes)
        masks = []
        for v in variants:
            keep = sels[v["rule"]][v["k"]] if v.get("rule") else torch.ones(E, dtype=torch.bool)
            masks += [keep] * nb_e
        State.masks = {i: torch.stack(masks)}
        s.run_layer(layer, ev)  # evaluation group: one variant per sample
        State.masks = {}
        sel_log[i] = {"count": stats["count"], "reap": [r / max(c, 1) for r, c in zip(stats["reap_sum"], stats["count"])], "norm": norms.tolist()}
        del layer
        log(f"layer {i + 1}/{s.n_layers} done, {time.time() - t0:.0f} s")
    hid = s.final_hidden(ev)
    res: dict = {"variants": {}}
    logits0 = [s.lm_head(hid[c]) for c in range(nb_e)]  # variant 0 must be the unchanged original
    for vi, v in enumerate(variants):
        ce, top1, kl, n = 0.0, 0, 0.0, 0
        for c in range(nb_e):
            lg = s.lm_head(hid[vi * nb_e + c])[:-1]
            tgt = evals[c, 1:]
            ce += float(F.cross_entropy(lg, tgt, reduction="sum"))
            top1 += int((lg.argmax(-1) == tgt).sum())
            kl += float(F.kl_div(F.log_softmax(lg, -1), F.log_softmax(logits0[c][:-1], -1), log_target=True, reduction="sum"))
            n += tgt.numel()
        res["variants"][v["name"]] = {"cross_entropy": ce / n, "perplexity": math.exp(min(ce / n, 50)), "top1_accuracy": top1 / n, "kl_from_original": kl / n, "tokens": n}
    res["calibration_stats"] = sel_log
    res["ple_hash_buffers_match_checkpoint"] = s.ple_check
    res["seconds"] = round(time.time() - t0, 1)
    return res


def build_variants(sizes: list[int], rules: list[str], ple_bits: list[int] | None = None) -> list[dict]:
    v = [{"name": "original", "ple": True, "rule": None, "k": None}, {"name": "original_without_ple", "ple": False, "rule": None, "k": None}]
    for k in sizes:
        for r in rules:
            v.append({"name": f"{r}_{k}", "ple": True, "rule": r, "k": k})
    for b in ple_bits or []:
        v.append({"name": f"{rules[0]}_{sizes[0]}_ple_int{b}", "ple": True, "rule": rules[0], "k": sizes[0], "ple_bits": b})
    v.append({"name": f"{rules[0]}_{sizes[-1]}_without_ple", "ple": False, "rule": rules[0], "k": sizes[-1]})
    return v


def chunk_ids(tok, texts: list[str], n: int, seq: int) -> torch.Tensor:
    """The texts joined into one token stream, cut into n consecutive windows of seq tokens."""
    enc = tok("\n\n".join(texts), add_special_tokens=False)["input_ids"]
    if len(enc) < n * seq:
        raise RuntimeError(f"{len(enc)} tokens, need {n * seq}")
    step = (len(enc) - seq) // max(n - 1, 1) if n > 1 else 0  # windows spread over the whole stream, not only its first article
    return torch.tensor([enc[i * step:i * step + seq] for i in range(n)])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--ckpt", required=True, help="directory with the shard files (or a URL base ending in /) and --index")
    p.add_argument("--url", default="", help="URL base (pinned revision, ending in /) for files that are not in --ckpt: range reads")
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--tokenizer", type=Path, required=True)
    p.add_argument("--texts", type=Path, required=True, help='JSON {"calibration": [...], "evaluation": [...]}')
    p.add_argument("--prefix", default="model.language_model.")
    p.add_argument("--seq", type=int, default=192)
    p.add_argument("--n-calib", type=int, default=6)
    p.add_argument("--n-eval", type=int, default=3)
    p.add_argument("--sizes", default="128,64,32,16")
    p.add_argument("--rules", default="norm,reap")
    p.add_argument("--ple-bits", default="", help="n-gram row precisions to measure on the first rule and size, e.g. 8,4,2 (fake quantisation, tolerance only)")
    p.add_argument("--wbits", type=int, default=16, help="fake-quantise dense and expert weights to this many bits (group 64); router, control tensors and PLE stay high")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    torch.set_num_threads(a.threads)
    wm = json.loads(a.index.read_text(encoding="utf-8"))["weight_map"]
    cfg = transformers.AutoConfig.from_pretrained(a.config.parent if a.config.is_file() else a.config)
    tc = cfg.text_config if hasattr(cfg, "text_config") else cfg
    ck = Checkpoint(wm, a.ckpt, a.url)
    ck_ple = ck
    fetcher = None
    if tc.ple_layer_ids:
        shard_names = sorted(n for n in wm if "ngram_embedding.shard_" in n)
        h, _ = ck_ple.header(wm[shard_names[0]])
        rows_per_shard, dim = h[shard_names[0]]["shape"]
        pre = shard_names[0].rsplit(".shard_", 1)[0]
        fetcher = RowFetcher(ck_ple, pre, len(shard_names), rows_per_shard, dim)
    tok = transformers.AutoTokenizer.from_pretrained(a.tokenizer)
    texts = json.loads(a.texts.read_text(encoding="utf-8"))
    calib = chunk_ids(tok, texts["calibration"], a.n_calib, a.seq)
    evals = chunk_ids(tok, texts["evaluation"], a.n_eval, a.seq)
    sizes, rules = [int(x) for x in a.sizes.split(",")], a.rules.split(",")
    rep = run(ck, cfg, a.prefix, fetcher, calib, evals, build_variants(sizes, rules, [int(x) for x in a.ple_bits.split(",") if x]), sizes, wbits=a.wbits)
    rep.update(wbits=a.wbits, seq=a.seq, n_calib=a.n_calib, n_eval=a.n_eval, ple_rows_fetched=fetcher.requests if fetcher else 0, uniform_cross_entropy=math.log(tc.vocab_size),
               tokenizer_roundtrip=all(tok.decode(tok(t, add_special_tokens=False)["input_ids"]) == t for t in texts["evaluation"][:5]))
    a.out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    for n, v in rep["variants"].items():
        print(f"{n:<28} CE {v['cross_entropy']:.3f}  PPL {v['perplexity']:.1f}  top1 {v['top1_accuracy']:.3f}  KL {v['kl_from_original']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
