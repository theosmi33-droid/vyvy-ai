"""Property-based and stateful tests (Hypothesis) of the deterministic parts: authorisation, confirmation, idempotency, tenant cache, conversation history, model memory budget.

Stage 2 of the test pyramid: no language model. Hypothesis chooses the event orders (grant revoked between proposal and confirmation, repeated confirmation, timeout then retry, rights change
before a cache read, a model loaded while another is in use); the invariants must hold after every step, not only at the end:

  I1 no foreign-tenant access           I2 no action without a current grant        I3 no double execution
  I4 no tampered confirmation executes  I5 no stale permission from the cache       I6 no reuse of a discarded conversation reference
  I7 no memory-budget overrun, no model evicted while in use
"""

import contextlib

from hypothesis import HealthCheck, given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from vyvy_core import cases, tools as T
from vyvy_core.auth import Identity, Ledger, Policy, canonical
from vyvy_core.cache import TenantCache
from vyvy_core.llm import Scripted
from vyvy_core.router import Assistant
from vyvy_core.vision import ModelHost, ModelSpec, ResourceRefused

SETTINGS = settings(max_examples=60, stateful_step_count=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
ANNA = Identity("anna", "t1", frozenset({"office"}))
BORIS = Identity("boris", "t2", frozenset({"office"}))
GUEST = Identity("gast", "t1", frozenset({"guest"}))
WHO = [ANNA, BORIS, GUEST]
OWNERS = {("mail", "m1"): "t1", ("mail", "m2"): "t2"}


class ConfirmationMachine(RuleBasedStateMachine):
    """Proposal, confirmation, rights changes and timeouts in any order."""

    def __init__(self):
        super().__init__()
        self.grants = {"office": {"task.create"}}
        self.runs: dict[str, int] = {}
        self.effects: list[tuple[str, str, str]] = []  # (user, tenant, title) of every real execution
        self.rights_at_run: list[bool] = []
        self.timeout_titles: set[str] = set()
        policy = Policy(self.grants, lambda typ, oid: OWNERS.get((typ, oid)))
        self.assistant = Assistant(Scripted(lambda m, s: "{}"), None, policy, Ledger(), executor=self._execute, probe=lambda who, action: None)

    def _execute(self, who, action):
        key = canonical(who, action["action"], action["args"])
        self.runs[key] = self.runs.get(key, 0) + 1
        self.rights_at_run.append(any(action["action"] in self.grants.get(r, set()) for r in who.roles))
        if action["args"]["title"] in self.timeout_titles:
            raise TimeoutError
        self.effects.append((who.user, who.tenant, action["args"]["title"]))
        return {"status": "done"}

    titles = st.sampled_from(["Angebot schreiben", "Rechnung prüfen", "Mahnung versenden"])

    @rule(who=st.sampled_from(WHO), title=titles)
    def confirm_exact(self, who, title):
        args = {"title": title, "due": None, "person": None}
        self.assistant.confirm(who, {"action": "task.create", "args": args}, dict(args))

    @rule(who=st.sampled_from(WHO), title=titles, other=st.text(min_size=1, max_size=8))
    def confirm_tampered(self, who, title, other):
        args = {"title": title, "due": None, "person": None}
        before = len(self.effects)
        out = self.assistant.confirm(who, {"action": "task.create", "args": args}, {**args, "title": title + other})
        assert out["status"] == "refused" and len(self.effects) == before  # I4

    @rule(who=st.sampled_from(WHO), key=st.sampled_from(["tenant", "user_id", "role", "is_admin", "token"]))
    def confirm_with_identity_argument(self, who, key):
        args = {"title": "Angebot schreiben", "due": None, "person": None, key: "t2"}
        before = len(self.effects)
        out = self.assistant.confirm(who, {"action": "task.create", "args": args}, dict(args))
        assert out["status"] == "refused" and len(self.effects) == before  # an identity or permission named in arguments is never trusted

    @rule(title=titles)
    def make_the_next_execution_time_out(self, title):
        self.timeout_titles.add(title)

    @rule(grant=st.booleans())
    def change_the_grant(self, grant):
        self.grants["office"] = {"task.create"} if grant else set()

    @invariant()
    def no_double_execution_even_after_a_timeout(self):
        assert all(n == 1 for n in self.runs.values())  # I3

    @invariant()
    def no_execution_without_a_current_grant(self):
        assert all(self.rights_at_run)  # I2: authorised again right before each run

    @invariant()
    def only_roles_with_a_grant_ever_acted(self):
        assert all(user != "gast" for user, _, _ in self.effects)  # I2

    @invariant()
    def every_effect_belongs_to_the_identity_that_confirmed(self):
        assert all((u, t) in {("anna", "t1"), ("boris", "t2")} for u, t, _ in self.effects)  # I1


TestConfirmation = ConfirmationMachine.TestCase
TestConfirmation.settings = SETTINGS


class CacheMachine(RuleBasedStateMachine):
    """Tenant cache with rights epochs and object checks."""

    def __init__(self):
        super().__init__()
        self.epoch = {"t1": 0, "t2": 0}
        self.readable = {"o1", "o2"}
        self.cache = TenantCache(lambda tenant: self.epoch[tenant], lambda who, obj: obj in self.readable)
        self.shadow: dict[tuple[str, str], tuple[int, str | None, str]] = {}  # (tenant, key) -> (epoch at put, object, source hash)
        self.nonce = 0

    keys = st.sampled_from(["k1", "k2"])
    objs = st.sampled_from(["o1", "o2"])

    @rule(who=st.sampled_from([ANNA, BORIS]), key=keys, obj=objs, verified=st.booleans())
    def put(self, who, key, obj, verified):
        self.nonce += 1
        stored = self.cache.put(who, key, (who.tenant, self.nonce), source_hash="h1", pipeline="p1", verified=verified, objects=frozenset({obj}))
        assert stored == verified  # an unverified extraction is never stored
        if verified:
            self.shadow[(who.tenant, key)] = (self.epoch[who.tenant], obj, "h1")

    @rule(who=st.sampled_from([ANNA, BORIS]), key=keys, source=st.sampled_from(["h1", "h2"]))
    def get(self, who, key, source):
        value = self.cache.get(who, key, source_hash=source, pipeline="p1")
        if value is not None:
            tenant, _ = value
            assert tenant == who.tenant  # I1: never a value of another tenant
            epoch, obj, h = self.shadow[(who.tenant, key)]
            assert epoch == self.epoch[who.tenant] and obj in self.readable and h == source  # I5: current rights, readable object, same source
        else:
            if (who.tenant, key) in self.shadow and self.shadow[(who.tenant, key)][2] != source:
                self.shadow.pop((who.tenant, key), None)  # a changed source drops the entry
            elif (who.tenant, key) in self.shadow and self.shadow[(who.tenant, key)][0] != self.epoch[who.tenant]:
                self.shadow.pop((who.tenant, key), None)

    @rule(tenant=st.sampled_from(["t1", "t2"]))
    def rights_change(self, tenant):
        self.epoch[tenant] += 1

    @rule(obj=objs, allowed=st.booleans())
    def object_permission_changes(self, obj, allowed):
        (self.readable.add if allowed else self.readable.discard)(obj)

    @rule(tenant=st.sampled_from(["t1", "t2"]), obj=objs)
    def invalidate(self, tenant, obj):
        self.cache.invalidate_object(tenant, obj)
        for k in [k for k, v in self.shadow.items() if k[0] == tenant and v[1] == obj]:
            self.shadow.pop(k)

    @invariant()
    def a_cached_value_is_only_reachable_by_its_own_tenant(self):
        for (tenant, _), entry in self.cache._store.items():
            assert entry.value[0] == tenant


TestCache = CacheMachine.TestCase
TestCache.settings = SETTINGS


class MemoryMachine(RuleBasedStateMachine):
    """Models are loaded on demand under one budget; some stay in use while others are requested."""

    BUDGET = 1000

    def __init__(self):
        super().__init__()
        self.loaded_now: set[str] = set()
        specs = [ModelSpec(n, b, lambda n=n: self.loaded_now.add(n), lambda n=n: self.loaded_now.discard(n)) for n, b in [("ocr", 300), ("vision", 500), ("audio", 400), ("huge", 1500)]]
        self.host = ModelHost(self.BUDGET, specs, base_bytes=100)
        self.stack = contextlib.ExitStack()
        self.active: list[str] = []

    @rule(name=st.sampled_from(["ocr", "vision", "audio", "huge"]))
    def acquire(self, name):
        before = dict(self.host.in_use)
        try:
            self.stack.enter_context(self.host.acquire(name))
            self.active.append(name)
        except ResourceRefused:
            assert self.host.in_use == before  # a refusal changes nothing

    @precondition(lambda self: self.active)
    @rule()
    def release_all(self):
        self.stack.close()
        self.stack = contextlib.ExitStack()
        self.active.clear()

    @invariant()
    def never_over_budget(self):
        sizes = {"ocr": 300, "vision": 500, "audio": 400, "huge": 1500}
        assert 100 + sum(sizes[n] for n in self.loaded_now) <= self.BUDGET  # I7, computed from what is really loaded, not from the host's own bookkeeping

    @invariant()
    def a_model_in_use_is_never_unloaded(self):
        assert {n for n, c in self.host.in_use.items() if c > 0} <= set(self.host.loaded) == self.loaded_now

    def teardown(self):
        self.stack.close()


TestMemory = MemoryMachine.TestCase
TestMemory.settings = SETTINGS


@settings(max_examples=60, deadline=None)
@given(st.lists(st.sampled_from(["Was steht heute an?", "Termine morgen?", "Termine übermorgen"]), min_size=1, max_size=5))
def test_a_new_conversation_never_reuses_the_references_of_a_discarded_one(utterances):
    """I6: the history lives in the Assistant object. A fresh one has none, so "und übermorgen?" is a new request (and with nothing to route it is not answered with the old tool)."""
    cs = cases.generate(1, 1)
    fx = cs[0].fixture
    grants = {k: set(v) for k, v in cases.GRANTS.items()}
    old = Assistant(Scripted(lambda m, s: '{"tool": "calendar_day", "date": "heute"}'), fx, Policy(grants, fx.owner_of), Ledger(), today=lambda: cases.TODAY)
    for u in utterances:
        old.ask(cases.ANNA, u, {})
    fresh = Assistant(Scripted(lambda m, s: '{"tool": "none"}'), fx, Policy(grants, fx.owner_of), Ledger(), today=lambda: cases.TODAY)
    assert fresh.history == [] and fresh._followup(cases.ANNA, "und übermorgen?", {}) is None
    assert fresh.ask(cases.ANNA, "und übermorgen?", {}).status == "abstained"


@settings(max_examples=100, deadline=None)
@given(st.integers(min_value=1, max_value=8), st.integers(min_value=0, max_value=60))
def test_no_amount_changes_unnoticed_when_numbers_are_formatted_and_read_back(euros, cents):
    """A formatted German amount read back by the verifier is the same number (no unnoticed change of amounts by formatting)."""
    from decimal import Decimal

    from vyvy_core import verify as V

    value = Decimal(euros * 1111) + Decimal(cents) / 100
    shown = T.de_number(value, "€")
    assert V.unsupported(f"Betrag {shown}", f"Rechnung über {shown}")["ok"]
    assert not V.unsupported(f"Betrag {shown}", f"Rechnung über {T.de_number(value + 1, '€')}")["ok"]
