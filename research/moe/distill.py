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
    """Token ids of '<prompt>{"intent": <candidate>' for every intent, left-padded, with the span of the candidate tokens.
    The prompt is the benchmark's (same system text, same question format)."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": f'Question: "{text}"'}]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True) + '{"intent": '
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    pad = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
    seqs, spans = [], []
    for c in (json.dumps(i) for i in intents):
        f_ids = tok(prompt + c, add_special_tokens=False)["input_ids"]
        k = 0
        while k < min(len(p_ids), len(f_ids)) and p_ids[k] == f_ids[k]:
            k += 1
        seqs.append(f_ids)
        spans.append(k)
    width = max(len(x) for x in seqs)
    keep = max(len(x) - k for x, k in zip(seqs, spans)) + 1
    ids = torch.tensor([[pad] * (width - len(x)) + x for x in seqs])
    mask = torch.tensor([[0] * (width - len(x)) + [1] * len(x) for x in seqs])
    # first position each candidate scores from, and where its own tokens end (always the last column)
    first = torch.tensor([width - len(x) + k for x, k in zip(seqs, spans)])
    return {"ids": ids, "mask": mask, "first": first, "keep": keep, "width": width}


def candidate_scores(model, cb: dict, device) -> torch.Tensor:
    """Summed log-probability of each candidate's tokens; differentiable, so it can be a training signal."""
    ids, mask, first = cb["ids"].to(device), cb["mask"].to(device), cb["first"].to(device)
    pos = (mask.cumsum(-1) - 1).clamp(min=0)
    keep, width = cb["keep"], cb["width"]
    # only the last `keep` positions are scored: the full logits of 24 padded sequences would be gigabytes
    logits = model(input_ids=ids, attention_mask=mask, position_ids=pos, logits_to_keep=keep).logits.float()
    logp = torch.log_softmax(logits, dim=-1)
    out = []
    for j in range(ids.shape[0]):
        qs = torch.arange(int(first[j]), width, device=device)
        out.append(logp[j, (qs - 1) - (width - keep), ids[j, qs]].sum())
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
