"""Decision-level distillation (EXP-012): the teacher's scores over the 24 intents become the student's soft target.

The route decision of the benchmark scores each intent by the summed log-probability of its tokens after
'{"intent": '. Here the same scores are the unit of distillation: the teacher (a larger model, scored once and stored)
gives one score vector per training sentence; the student is trained so that softmax(student scores / T) follows
softmax(teacher scores / T) (KL, scaled by T^2), next to the normal supervised loss on the gold answer.

What this is not: no teacher text is generated and no teacher output replaces a label. The gold labels stay; the teacher's
disagreement with them is reported as a data-quality figure (a teacher error or a wrong label, the report cannot tell which).
"""

from __future__ import annotations

import hashlib
import json
import random

import torch
import torch.nn.functional as F


def sentence_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_candidates(tok, system: str, text: str, intents: tuple[str, ...]) -> dict:
    """Token ids of '<prompt>{"intent": <candidate>' for every intent: the prefix all candidates share, and each candidate's own tokens.
    The prompt is the benchmark's (same system text, same question format). The shared prefix is run through the model once."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": f'Question: "{text}"'}]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True) + '{"intent": '
    seqs = [tok(prompt + json.dumps(i), add_special_tokens=False)["input_ids"] for i in intents]
    n0 = 0
    while all(len(x) > n0 + 1 for x in seqs) and len({x[n0] for x in seqs}) == 1:
        n0 += 1
    return {"prefix": seqs[0][:n0], "suffixes": [x[n0:] for x in seqs]}


def candidate_scores(model, cb: dict, device) -> torch.Tensor:
    """Log-probability of each candidate's own tokens after the shared prefix; differentiable, so it can be a training signal.

    The prefix (the whole prompt) is computed once and its cache is shared by all candidates. Shared tokens add the same constant to every
    candidate, so the decision and softmax(scores / T) equal those of scoring the full sequences."""
    prefix = torch.tensor([cb["prefix"]], device=device)
    first = model(input_ids=prefix, use_cache=True, logits_to_keep=1)
    cache, head = first.past_key_values, torch.log_softmax(first.logits[:, -1].float(), dim=-1)[0]
    sufs, n0, c = cb["suffixes"], len(cb["prefix"]), len(cb["suffixes"])
    width = max(len(x) for x in sufs)
    pad = 0
    ids = torch.tensor([x + [pad] * (width - len(x)) for x in sufs], device=device)
    mask = torch.tensor([[1] * (n0 + len(x)) + [0] * (width - len(x)) for x in sufs], device=device)
    pos = (n0 + torch.arange(width, device=device)).unsqueeze(0).expand(c, -1)
    cache.batch_repeat_interleave(c)
    logp = torch.log_softmax(model(input_ids=ids, attention_mask=mask, position_ids=pos, past_key_values=cache, use_cache=True).logits.float(), dim=-1)
    out = []
    for j, x in enumerate(sufs):
        total = head[x[0]]
        for t in range(1, len(x)):
            total = total + logp[j, t - 1, x[t]]
        out.append(total)
    return torch.stack(out)


def select_rows(rows: list[dict], per_intent: int, seed: int = 0) -> list[dict]:
    """A reproducible stratified sample: up to per_intent sentences of every intent, ordered by a seeded hash."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(json.loads(r["answer"])["intent"], []).append(r)
    out = []
    for intent in sorted(by):
        ranked = sorted(by[intent], key=lambda r: hashlib.sha256(f"{seed}:{r['text']}".encode()).hexdigest())
        out += ranked[:per_intent]
    return out


def agreement_report(items: list[dict], intents: tuple[str, ...]) -> dict:
    """Teacher decision against the label, per intent. Disagreement = teacher error or wrong label (not separable here)."""
    per: dict[str, list[int]] = {}
    for it in items:
        pred = intents[max(range(len(intents)), key=lambda j: it["scores"][j])]
        per.setdefault(it["label"], []).append(int(pred == it["label"]))
    total = sum(len(v) for v in per.values())
    return {"n": total, "agreement": round(sum(sum(v) for v in per.values()) / total, 4) if total else None,
            "per_intent": {k: {"n": len(v), "agreement": round(sum(v) / len(v), 3)} for k, v in sorted(per.items())}}


class KD:
    """Soft-target loss from stored teacher scores. Candidate batches are built once and kept on the CPU."""

    def __init__(self, tok, system: str, intents: tuple[str, ...], rows: list[dict], teacher: dict, *, temp: float, per_step: int, seed: int) -> None:
        by_key = {it["key"]: it for it in teacher["items"]}
        self.items = []
        for r in rows:
            it = by_key.get(sentence_key(r["text"]))
            if it is not None:
                self.items.append((build_candidates(tok, system, r["text"], intents), torch.tensor(it["scores"], dtype=torch.float32)))
        if not self.items:
            raise SystemExit("no training sentence has a teacher score (wrong file or a different training set)")
        self.temp, self.per_step, self.rng = temp, per_step, random.Random(seed)

    def loss(self, model, device) -> torch.Tensor:
        total = torch.zeros((), device=device)
        picks = self.rng.sample(self.items, min(self.per_step, len(self.items)))
        for cb, t_scores in picks:
            s = candidate_scores(model, cb, device)
            p = F.softmax(t_scores.to(device) / self.temp, dim=-1)
            total = total + (self.temp ** 2) * F.kl_div(F.log_softmax(s / self.temp, dim=-1), p, reduction="sum")
        return total / len(picks)
