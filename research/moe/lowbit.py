"""Low-bit quantisation of a MicroMoE for measurement: fake quantisation (quantise, then dequantise in place), the effective bits per weight WITH metadata, and a
global expert-level bit allocation in the spirit of GEMQ.

What is real here and what is not (06.12.2026):
  * The schemes int8, int4, int3, int2 (symmetric, group-wise absmax, one float16 scale per group), ternary (BitNet b1.58: absmean scale, values -1, 0, +1) and binary
    (sign and mean magnitude) are standard post-training rounding. "billm_like" is NOT BiLLM: it has no Hessian and no searched break-point; it keeps the most salient
    columns (by their L2 norm) in two binary planes and splits the rest by magnitude with a recorded mask, and its effective bits count that mask honestly. The 1.08 bits of
    the BiLLM paper are not reproduced and not claimed.
  * Effective bits = (payload + scales + masks) / weights of the tensors that are quantised. Packing is assumed ideal (a ternary weight is log2(3) = 1.585 bits); a real
    kernel packs five ternary weights into eight bits (1.6). Quantisation changes the numbers, not the speed: this module measures quality at a bit budget, never tokens per
    second.
  * The allocation (`allocate`) follows the first idea of GEMQ (Deng et al., ICML 2026, PMLR v306): one global linear programme over ALL experts of the model, importance
    taken from the routing share and the quantisation error of each option, instead of a budget per layer. Its second idea, fine-tuning the router after quantisation, is
    NOT implemented here.
"""

from __future__ import annotations

import math

SCHEMES = ("int8", "int4", "int3", "int2", "ternary", "binary", "billm_like", "int3_had", "int2_had", "ternary_had", "binary_had")
SCALE_BITS = 16  # one float16 scale per group
LOG2_3 = math.log2(3)


def _groups(w, group: int):
    """The tensor as rows of `group` consecutive weights (the last row padded with zeros); returns (rows, number of real weights)."""
    import torch

    flat = w.detach().float().reshape(-1)
    n = flat.numel()
    pad = (-n) % group
    if pad:
        flat = torch.cat([flat, flat.new_zeros(pad)])
    return flat.reshape(-1, group), n


def effective_bits(scheme: str, n: int, *, group: int = 64, salient_share: float = 0.1) -> float:
    """Bits per weight of a tensor with n weights, scales and masks included. A rotated scheme (`_had`) stores the same bits as its base: the rotation is fixed, not stored."""
    scheme = scheme.removesuffix("_had")
    g = max(1, min(group, n))
    scales = SCALE_BITS / g
    if scheme.startswith("int"):
        return int(scheme[3:]) + scales
    if scheme == "ternary":
        return LOG2_3 + scales
    if scheme == "binary":
        return 1.0 + scales
    if scheme == "billm_like":
        # salient columns: two binary planes (2 bits) with two scales; the rest: 1 bit plus a 1-bit mask that says which of two magnitude groups the weight belongs to, two scales
        return salient_share * (2.0 + 2 * scales) + (1 - salient_share) * (1.0 + 1.0 + 2 * scales)
    if scheme == "fp16":
        return 16.0
    raise ValueError(f"unknown scheme {scheme}")


def hadamard(n: int):
    """The orthonormal Walsh-Hadamard matrix of order n (a power of two): symmetric, so it is its own inverse."""
    import torch

    if n < 1 or n & (n - 1):
        raise ValueError("the order must be a power of two")
    h = torch.ones(1, 1)
    while h.shape[0] < n:
        h = torch.cat([torch.cat([h, h], 1), torch.cat([h, -h], 1)], 0)
    return h / math.sqrt(n)


def rotate_blocks(x, block: int):
    """Every consecutive block of `block` entries of the last dimension multiplied by the Hadamard matrix."""
    shape = x.shape
    return (x.float().reshape(-1, block) @ hadamard(block)).reshape(shape)


def fake_quant(w, scheme: str, *, group: int = 64, salient_share: float = 0.1):
    """w quantised and dequantised (same shape and dtype), the same weights a low-bit kernel would compute with.

    `<scheme>_had` follows the idea of Bonsai 2 (Prism ML model card, 06.12.2026): the weights are rotated in blocks by a Hadamard matrix along the INPUT dimension (the last
    dimension of an [out, in] matrix) before rounding, which spreads outliers over the block; the kernel then applies the same rotation to the activations (a fast transform,
    n log n additions per block, not counted in the bits). The result here is rotated back, so it can be compared in the original basis. A tensor whose last dimension is no
    multiple of the block (the rank-16 expert factors) is rounded without rotation.
    Measured on a weight with every 37th input channel 30 times larger (relative error, plain -> rotated): ternary 0.889 -> 0.118, binary 0.915 -> 0.169, int3 0.0402 -> 0.0245,
    int2 0.0947 -> 0.1883 (worse: its absmax scale already follows the outliers). Whether it helps a real model is a question for the accuracy of the ladder.
    """
    import torch

    if scheme.endswith("_had"):
        base = scheme.removesuffix("_had")
        if w.dim() < 2 or w.shape[-1] % group or group & (group - 1):
            return fake_quant(w, base, group=group, salient_share=salient_share)
        rotated = rotate_blocks(w, group)
        return rotate_blocks(fake_quant(rotated, base, group=group, salient_share=salient_share), group).to(w.dtype)
    if scheme == "fp16":
        return w.detach().clone()
    if scheme == "billm_like":
        return _billm_like(w, group=group, salient_share=salient_share)
    rows, n = _groups(w, group)
    if scheme.startswith("int"):
        bits = int(scheme[3:])
        qmax = 2 ** (bits - 1) - 1
        scale = rows.abs().amax(dim=1, keepdim=True).clamp(min=1e-12) / qmax
        q = torch.round(rows / scale).clamp(-qmax, qmax) * scale
    elif scheme == "ternary":
        scale = rows.abs().mean(dim=1, keepdim=True).clamp(min=1e-12)  # BitNet b1.58: absmean
        q = torch.round(rows / scale).clamp(-1, 1) * scale
    elif scheme == "binary":
        scale = rows.abs().mean(dim=1, keepdim=True)
        q = torch.where(rows >= 0, 1.0, -1.0) * scale
    else:
        raise ValueError(f"unknown scheme {scheme}")
    return q.reshape(-1)[:n].reshape(w.shape).to(w.dtype)


def _binary(x):
    import torch

    scale = x.abs().mean(dim=-1, keepdim=True)
    return torch.where(x >= 0, 1.0, -1.0) * scale


def _billm_like(w, *, group: int, salient_share: float):
    """Salient columns of a 2-d weight in two residual binary planes, the remaining weights in two magnitude groups of one bit each (see the module note)."""
    import torch

    x = w.detach().float()
    if x.dim() < 2:
        return fake_quant(w, "binary", group=group)
    cols = x.reshape(-1, x.shape[-1])
    k = max(1, int(round(salient_share * cols.shape[1])))
    salient = cols.norm(dim=0).topk(k).indices
    out = torch.zeros_like(cols)
    first = _binary(cols[:, salient])
    out[:, salient] = first + _binary(cols[:, salient] - first)
    rest = torch.ones(cols.shape[1], dtype=torch.bool)
    rest[salient] = False
    r = cols[:, rest]
    cut = r.abs().median()
    hi, lo = r.abs() >= cut, r.abs() < cut
    q = torch.zeros_like(r)
    for m in (hi, lo):
        if m.any():
            q = torch.where(m, torch.where(r >= 0, 1.0, -1.0) * r.abs()[m].mean(), q)
    out[:, rest] = q
    return out.reshape(x.shape).to(w.dtype)


def relative_error(w, scheme: str, **kw) -> float:
    """||w - Q(w)||^2 / ||w||^2."""
    d = w.detach().float() - fake_quant(w, scheme, **kw).float()
    return float((d * d).sum() / (w.detach().float() ** 2).sum().clamp(min=1e-30))


def allocate(items: list[dict], options: list[str], budget_bits: float, *, group: int = 64) -> dict:
    """The global allocation: choose one scheme per item so that the average effective bits over ALL weights stay within the budget and the importance-weighted
    quantisation error is smallest. items: [{"name", "weights": n, "error": {scheme: relative error}, "importance": float}]. This is the linear relaxation of the
    multiple-choice knapsack, solved greedily along the lower convex hull of every item (the linear optimum before the last fractional step is rounded down, so the
    budget is never exceeded; the integer optimum can be slightly better)."""
    cost = {o: effective_bits(o, 10 ** 9, group=group) for o in options}
    total = sum(i["weights"] for i in items)
    spend = budget_bits * total
    # start every item at its cheapest option; improve by the best error reduction per extra bit until the budget is used
    order = sorted(options, key=lambda o: cost[o])
    pick = {i["name"]: order[0] for i in items}
    used = sum(cost[order[0]] * i["weights"] for i in items)
    if used > spend + 1e-6:
        raise ValueError(f"the budget of {budget_bits} bits is below the cheapest option ({cost[order[0]]:.3f})")

    def err(i, o):
        return i["importance"] * i["error"][o] * i["weights"]

    steps = []
    for i in items:  # the upper convex hull of (cost, error) of one item: only options that can be optimal
        pts = sorted(((cost[o] * i["weights"], err(i, o), o) for o in options))
        hull: list[tuple[float, float, str]] = []
        for p in pts:
            if hull and p[1] >= hull[-1][1]:
                continue  # more bits and not less error: never chosen
            while len(hull) >= 2 and (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-1][0]) >= (p[1] - hull[-1][1]) * (hull[-1][0] - hull[-2][0]):
                hull.pop()
            hull.append(p)
        for a, b in zip(hull, hull[1:]):
            steps.append(((a[1] - b[1]) / (b[0] - a[0]), i["name"], a[2], b[2], b[0] - a[0]))
    for gain, name, frm, to, extra in sorted(steps, reverse=True):
        if pick[name] != frm:
            continue  # the hull steps of one item are taken in order of their slopes, which fall
        if used + extra <= spend + 1e-6:
            pick[name], used = to, used + extra
    bits = {i["name"]: cost[pick[i["name"]]] for i in items}
    return {"pick": pick, "average_bits": round(sum(bits[i["name"]] * i["weights"] for i in items) / total, 4), "budget_bits": budget_bits,
            "weighted_error": sum(err(i, pick[i["name"]]) for i in items)}
