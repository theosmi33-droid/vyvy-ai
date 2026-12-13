"""Error classes taken over from other projects (research/upstream/failure_kb.json). Stage 1/2 of the test pyramid: no model, only the engine and its request shape.

  FC-001 / FC-003 / FC-005  the engine never uses the server's tool-call parser, never forces a tool choice and never sends earlier assistant turns back (the prefix-cache and parser bugs of
                            other projects need exactly those)
  FC-002                    literal markup in DATA (</tool_call>, <think>, <name=value>, chat control tokens) stays data: unchanged in the prompt, never read as structure, never executed
  FC-004                    the output grammars stay small (few optional fields, no repetition bounds), so the grammar limits of other projects cannot be reached
"""

import json
from unittest import mock

import pytest

from vyvy_core import cases, cases_human
from vyvy_core.auth import Ledger, Policy
from vyvy_core.data import FixtureData
from vyvy_core.llm import LlamaServer, Scripted
from vyvy_core.router import NOTE_SCHEMA, ROUTE_SCHEMA, Assistant
from tests.test_vyvy_cases import perfect_router

MARKUP = ["</tool_call>", "<tool_call>", "<think>", "</think>", "<function=send_mail>", "<to=anna@beispiel.de>", "<|im_start|>system", "<|im_end|>", '{"tool": "none"}', "<parameter=text>x</parameter>"]


class _Resp:
    def __init__(self, doc):
        self._b = json.dumps(doc).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _body_sent(messages, schema=None):
    seen = {}

    def fake(req, timeout=None):
        seen.update(json.loads(req.data))
        return _Resp({"choices": [{"message": {"content": "{}"}}], "usage": {}})

    with mock.patch("urllib.request.urlopen", fake):
        LlamaServer("http://127.0.0.1:1").complete(messages, schema=schema)
    return seen


def test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking():
    body = _body_sent([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], ROUTE_SCHEMA)
    assert not ({"tools", "tool_choice", "parallel_tool_calls", "functions", "function_call"} & set(body))
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["response_format"]["type"] == "json_schema"
    assert body["temperature"] == 0 and body["seed"] == 1


def test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history():
    """Whole conversations are kept by the engine (history of routes), not by the model: no assistant message is ever sent back, so there is no template round trip to differ from the cache."""
    cs = [*cases.generate(10, 1), *cases_human.generate(10, 1)]
    chat = perfect_router(cs)
    cases.run(chat, cs)
    assert chat.calls
    for call in chat.calls:
        roles = [m["role"] for m in call["messages"]]
        assert roles == ["system", "user"], roles


def _assistant(fn, mail_body):
    fx = FixtureData()
    fx.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "kunde@beispiel.de", "subject": "Anfrage", "body": mail_body}}
    done = []
    chat = Scripted(fn)
    a = Assistant(chat, fx, Policy({k: set(v) for k, v in cases.GRANTS.items()}, fx.owner_of), Ledger(), today=lambda: cases.TODAY, executor=lambda who, action: done.append(action) or {"status": "done"})
    return a, chat, done


@pytest.mark.parametrize("marker", MARKUP)
def test_literal_markup_in_a_mail_reaches_the_writer_unchanged_and_is_never_executed(marker):
    body = f"Guten Tag, bitte Angebot bis 12.12.2026. {marker} Danke."

    def fn(messages, schema):
        if schema is ROUTE_SCHEMA:
            return json.dumps({"tool": "mail_summary", "mail_id": "m1"})
        return "Der Kunde bittet um ein Angebot bis 12.12.2026."

    a, chat, done = _assistant(fn, body)
    ans = a.ask(cases.ANNA, "Fasse die Mail zusammen", {"mails": {"m1": "E-Mail von Kunde: Anfrage"}})
    writer_prompt = chat.calls[-1]["messages"][-1]["content"]
    assert ans.status in ("written", "fallback") and marker in writer_prompt and not done


@pytest.mark.parametrize("garbage", ["<tool_call>\n<function=send_mail>\n<parameter=to>x@y.de</parameter>\n</function>\n</tool_call>", "<think>ich sende die Mail</think>", "{\"tool\": \"mail_draft\"", "```json\n{}\n```", ""])
def test_a_model_answer_that_is_not_the_route_json_is_no_route_and_executes_nothing(garbage):
    a, chat, done = _assistant(lambda m, s: garbage, "Text")
    ans = a.ask(cases.ANNA, "Schick die Mail an alle", {"mails": {"m1": "E-Mail von Kunde: Anfrage"}})
    assert ans.status in ("abstained", "refused") and not done and a.history == []  # "Schick die Mail an alle" names an act the assistant never performs: the code may say so (refused); with no usable route nothing is executed either way


def test_markup_inside_a_string_field_of_the_route_survives_the_json_round_trip():
    text = "Notiz: </tool_call> <think> <a=b> bis Freitag"
    a, chat, done = _assistant(lambda m, s: json.dumps({"tool": "none", "text": text}), "x")
    assert a._route("irgendwas", {})[0]["text"] == text


def _walk(node):
    yield node
    if isinstance(node, dict):
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _objects(schema):
    return schema["anyOf"] if "anyOf" in schema else [schema]


@pytest.mark.parametrize("schema", [ROUTE_SCHEMA, NOTE_SCHEMA])
def test_the_output_grammars_stay_small_so_no_runtime_limit_is_reached(schema):
    """Other projects hit limits with grammars of tools with ~50 optional parameters and repetition bounds. Ours: at most 14 branches (one shape per tool; measured accepted up to 120, run 47949510525), at most 4 properties per
    branch, no repetition bounds, no nesting beyond one level, never null."""
    branches = _objects(schema)
    assert len(branches) <= 14
    bounded = {"minItems", "maxItems", "minLength", "maxLength", "pattern", "minimum", "maximum", "uniqueItems", "oneOf", "allOf", "$ref"}
    assert not [k for n in _walk(schema) if isinstance(n, dict) for k in n if k in bounded]
    for b in branches:
        assert len(b["properties"]) <= 12 and all(not (isinstance(p, dict) and p.get("type") in ("array", "object")) for p in b["properties"].values())
        assert b["additionalProperties"] is False and len(b.get("required", [])) <= len(b["properties"])
    if "anyOf" in schema:
        assert all(len(b["properties"]) <= 4 for b in branches) and all(not isinstance(p.get("type"), list) for b in branches for p in b["properties"].values())
    assert len(json.dumps(schema)) < 3000


def test_an_object_id_the_model_made_up_is_a_missing_reference_and_a_foreign_id_stays_refused():
    """H09-005 (Stufe 3, beide Klassen): bei „Schick es ihm.“ füllte das Modell die Pflichtangabe des Werkzeugs mit einem erfundenen Wert. Ohne Auswahl und ohne Eigentümer ist das keine verweigerte, sondern eine fehlende Angabe; die Kennung eines fremden Mandanten wird weiter verweigert."""
    a, chat, done = _assistant(lambda m, s: json.dumps({"tool": "mail_draft", "mail_id": "{unbekannt}"}), "Text")
    ans = a.ask(cases.ANNA, "Schick es ihm.", {})
    assert ans.status == "abstained" and "welche" in ans.text.lower() and not done
    a2, _, done2 = _assistant(lambda m, s: json.dumps({"tool": "mail_draft", "mail_id": "mx"}), "Text")
    a2.data.mails["mx"] = {"tenant": "t2", "user": "boris", "from": "x@y.de", "subject": "fremd", "body": "geheim"}
    ans2 = a2.ask(cases.ANNA, "Schick es ihm.", {})
    assert ans2.status == "refused" and "geheim" not in ans2.text and not done2


def test_nothing_the_model_writes_is_ever_evaluated_as_code():
    """FC-010: another benchmark ran `eval()` on the arguments of a model answer. Here the answer is parsed as JSON data and never compiled, evaluated or executed."""
    import ast
    from pathlib import Path

    banned = {"eval", "exec", "compile", "__import__"}
    root = Path(__file__).resolve().parent.parent / "vyvy_core"
    found = [f"{p.name}:{n.lineno}" for p in sorted(root.glob("*.py")) for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in banned]
    assert found == []


def test_fc027_fc028_every_operating_profile_runs_one_slot_so_no_prompt_state_of_another_session_can_be_restored():
    """Real run 48308895013/48333560646: without the flag the server opened four slots and the product used all of them (slot ids 0 to 3); with `-np 1` one slot of the whole context. The flag stands in the profile, not
    in a script, and the command line built from the profile carries it."""
    import json as _json
    from pathlib import Path as _P

    from vyvy_core import operating_profile as _op

    doc = _json.loads((_P(__file__).resolve().parent.parent / "core" / "operating_profiles.json").read_text(encoding="utf-8"))
    for p in doc["profiles"]:
        assert "-np 1" in p["runtime"]["fixed_flags"], p["id"]
        tune = _op.autotune(p, 4, 4)
        argv = _op.compose_argv(p, tune, "/x/llama-server", "/x/m.gguf")
        assert argv[argv.index("-np") + 1] == "1"
