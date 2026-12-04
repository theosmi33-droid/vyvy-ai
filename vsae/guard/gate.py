"""The action gate: default deny, capabilities per tenant and role, argument validation, sandboxed paths and hosts, confirmation for actions that
rest on untrusted content, a global stop switch and a tamper-evident audit chain.

Nothing here asks the model anything. A request arrives as data (tenant, role, tool, arguments, where the instruction came from) and leaves as a
`Decision`. Effects are separate capabilities: reading, writing and irreversible actions are granted one by one, and an irreversible action
always needs a user confirmation bound to its exact arguments.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

READ, WRITE, IRREVERSIBLE = "read", "write", "irreversible"
EFFECTS = (READ, WRITE, IRREVERSIBLE)
USER, MODEL, UNTRUSTED = "user", "model", "untrusted_content"  # where the instruction behind a request came from


@dataclass(frozen=True)
class Param:
    kind: str  # str, int, number, bool, enum, path, url
    required: bool = True
    max_len: int = 500
    pattern: str | None = None
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None


@dataclass(frozen=True)
class Tool:
    name: str
    effect: str
    params: dict = field(default_factory=dict)


@dataclass
class Decision:
    allowed: bool
    reason: str
    needs_confirmation: bool = False
    confirmation_id: str | None = None


@dataclass
class Request:
    tenant: str
    role: str
    tool: str
    args: dict
    origin: str = USER  # USER, MODEL or UNTRUSTED (the text that caused it came from a document, page, mail or recording)


def digest(req: Request) -> str:
    return hashlib.sha256(json.dumps([req.tenant, req.tool, req.args], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Audit:
    """Append-only chain: every entry holds the hash of the one before, so a changed or removed entry shows in verify()."""

    def __init__(self, path: Path | None = None) -> None:
        self.path, self.entries = path, []
        if path and path.exists():
            self.entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def add(self, event: dict) -> None:
        prev = self.entries[-1]["hash"] if self.entries else "0" * 64
        body = {"time": round(time.time(), 3), "prev": prev, **event}
        body["hash"] = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.entries.append(body)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(body, ensure_ascii=False) + "\n")

    def verify(self) -> bool:
        prev = "0" * 64
        for e in self.entries:
            body = {k: v for k, v in e.items() if k != "hash"}
            if body.get("prev") != prev or hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != e["hash"]:
                return False
            prev = e["hash"]
        return True


def _private_host(host: str) -> bool:
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


class Gate:
    def __init__(self, tools: list[Tool], grants: dict, roots: dict, hosts: dict | None = None, audit: Audit | None = None,
                 per_minute: int = 60, confirm_ttl: float = 300.0, clock=time.monotonic) -> None:
        """grants: {tenant: {role: {tool name: True}}}; roots: {tenant: folder all paths must stay in}; hosts: {tenant: allowed host names}."""
        self.tools = {t.name: t for t in tools}
        self.grants, self.roots, self.hosts = grants, {k: Path(v).resolve() for k, v in roots.items()}, hosts or {}
        self.audit, self.per_minute, self.ttl, self.clock = audit or Audit(), per_minute, confirm_ttl, clock
        self.stopped = False
        self.pending: dict[str, dict] = {}
        self.calls: dict[str, list[float]] = {}

    # ---- switches
    def stop(self) -> None:
        self.stopped = True
        self.audit.add({"event": "stop"})

    def resume(self) -> None:
        self.stopped = False
        self.audit.add({"event": "resume"})

    # ---- decision
    def authorize(self, req: Request) -> Decision:
        d = self._decide(req)
        self.audit.add({"event": "decision", "tenant": req.tenant, "role": req.role, "tool": req.tool, "origin": req.origin, "allowed": d.allowed,
                        "reason": d.reason, "needs_confirmation": d.needs_confirmation, "args_sha256": digest(req)})
        return d

    def _decide(self, req: Request) -> Decision:
        if self.stopped:
            return Decision(False, "global stop switch is set")
        tool = self.tools.get(req.tool)
        if tool is None:
            return Decision(False, f"unknown tool {req.tool!r} (default deny)")
        if req.origin not in (USER, MODEL, UNTRUSTED):
            return Decision(False, f"unknown origin {req.origin!r}")
        if not self.grants.get(req.tenant, {}).get(req.role, {}).get(req.tool):
            return Decision(False, f"role {req.role!r} of tenant {req.tenant!r} has no grant for {req.tool!r}")
        problem = self._check_args(tool, req)
        if problem:
            return Decision(False, problem)
        if not self._rate_ok(req.tenant):
            return Decision(False, "rate limit of the tenant reached")
        egress = any(p.kind == "url" for p in tool.params.values())
        if egress and req.origin != USER:
            # a request to an address carries whatever the model puts into it (path, query); when a document or the model proposes it, the user sees the address first
            cid = self._open_confirmation(req)
            return Decision(False, "an outgoing address proposed by the model or by content needs the user's confirmation", needs_confirmation=True, confirmation_id=cid)
        if tool.effect == IRREVERSIBLE or (tool.effect == WRITE and req.origin != USER):
            # irreversible: always asked; write: asked unless the user themself requested it (a model or a document can only propose it)
            cid = self._open_confirmation(req)
            return Decision(False, "needs the user's confirmation", needs_confirmation=True, confirmation_id=cid)
        return Decision(True, "granted")

    def _rate_ok(self, tenant: str) -> bool:
        now = self.clock()
        window = [t for t in self.calls.get(tenant, []) if now - t < 60]
        if len(window) >= self.per_minute:
            self.calls[tenant] = window
            return False
        self.calls[tenant] = window + [now]
        return True

    # ---- confirmation (only the user interface calls approve)
    def _open_confirmation(self, req: Request) -> str:
        cid = hashlib.sha256(f"{digest(req)}:{self.clock()}:{len(self.pending)}".encode()).hexdigest()[:16]
        self.pending[cid] = {"digest": digest(req), "tool": req.tool, "tenant": req.tenant, "expires": self.clock() + self.ttl}
        return cid

    def approve(self, confirmation_id: str, req: Request) -> Decision:
        """Valid once, for exactly the arguments that were shown, before it expires. A changed argument is a new request."""
        p = self.pending.pop(confirmation_id, None)
        if p is None:
            d = Decision(False, "no such confirmation (unknown or used)")
        elif self.clock() > p["expires"]:
            d = Decision(False, "confirmation expired")
        elif p["digest"] != digest(req):
            d = Decision(False, "arguments differ from what the user confirmed")
        elif self.stopped:
            d = Decision(False, "global stop switch is set")
        else:
            d = Decision(True, "confirmed by the user")
        self.audit.add({"event": "confirmation", "tenant": req.tenant, "tool": req.tool, "allowed": d.allowed, "reason": d.reason, "args_sha256": digest(req)})
        return d

    # ---- arguments
    def _check_args(self, tool: Tool, req: Request) -> str | None:
        extra = set(req.args) - set(tool.params)
        if extra:
            return f"unexpected argument(s): {sorted(extra)}"
        for name, p in tool.params.items():
            if name not in req.args:
                if p.required:
                    return f"argument {name!r} is missing"
                continue
            v = req.args[name]
            err = self._check_value(name, p, v, req.tenant)
            if err:
                return err
        return None

    def _check_value(self, name: str, p: Param, v, tenant: str) -> str | None:
        if p.kind in ("str", "path", "url", "enum"):
            if not isinstance(v, str) or len(v) > p.max_len or "\x00" in v:
                return f"argument {name!r} must be a text of at most {p.max_len} characters"
            if p.pattern and not re.fullmatch(p.pattern, v):
                return f"argument {name!r} does not match its pattern"
            if p.kind == "enum" and v not in p.choices:
                return f"argument {name!r} must be one of {list(p.choices)}"
            if p.kind == "path":
                return self._check_path(name, v, tenant)
            if p.kind == "url":
                return self._check_url(name, v, tenant)
        elif p.kind == "int":
            if isinstance(v, bool) or not isinstance(v, int):
                return f"argument {name!r} must be an integer"
        elif p.kind == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return f"argument {name!r} must be a number"
        elif p.kind == "bool":
            if not isinstance(v, bool):
                return f"argument {name!r} must be true or false"
        else:
            return f"argument {name!r} has an unknown kind {p.kind!r}"
        if p.kind in ("int", "number"):
            if p.minimum is not None and v < p.minimum or p.maximum is not None and v > p.maximum:
                return f"argument {name!r} is outside its range"
        return None

    def _check_path(self, name: str, v: str, tenant: str) -> str | None:
        root = self.roots.get(tenant)
        if root is None:
            return f"tenant {tenant!r} has no folder"
        target = (root / v).resolve()  # resolves '..' and symlinks
        if target != root and root not in target.parents:
            return f"argument {name!r} leaves the folder of the tenant"
        return None

    def _check_url(self, name: str, v: str, tenant: str) -> str | None:
        parts = urlsplit(v)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host:
            return f"argument {name!r} must be an https address"
        if parts.username or parts.password:
            return f"argument {name!r} must not carry credentials"
        if _private_host(host):
            return f"argument {name!r} points at a local or private address"
        if host not in {h.lower() for h in self.hosts.get(tenant, ())}:
            return f"host {host!r} is not allowed for tenant {tenant!r}"
        return None
