import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import grammar_limits as g  # noqa: E402


def test_the_schemas_have_the_shape_of_the_route_schema_and_grow_by_optional_fields_only():
    s = g.schema_with(60)
    assert len(s["properties"]) == 61 and s["required"] == ["tool"] and s["additionalProperties"] is False
    assert g.schema_with(9)["properties"]["feld_008"] == {"type": ["string", "null"]}


def test_validity_requires_a_known_tool_known_fields_and_string_or_null_values():
    s = g.schema_with(3)
    assert g.valid('{"tool": "calendar_day", "feld_001": "morgen", "feld_002": null}', s)
    for bad in ['{"tool": "calendar_day", "feld_999": "x"}', '{"tool": "delete"}', '{"tool": "none", "feld_000": 5}', "[]", "", '{"tool": "none"']:
        assert not g.valid(bad, s)


def test_a_refused_schema_aborts_the_larger_sizes_and_the_verdict_names_the_failure(monkeypatch):
    def fake(url, utt, schema, timeout=300):
        return ("", 0.1, "HTTP 400: grammar too large") if len(schema["properties"]) > 31 else (json.dumps({"tool": "none"}), 0.2, "")

    monkeypatch.setattr(g, "ask", fake)
    res = g.run("http://x", [9, 30, 60, 120], 6)
    assert res["aborted_at"] == 60 and "120" not in res["sizes"] and res["sizes"]["60"]["errors"] == ["HTTP 400: grammar too large"]
    assert res["verdict"]["all_valid_up_to_60"] is False and res["sizes"]["9"]["invalid"] == 0


def test_the_anyof_schema_has_one_shape_per_tool_and_validity_follows_it():
    s = g.schema_anyof(11)
    assert len(s["anyOf"]) == 11 and all(b["additionalProperties"] is False for b in s["anyOf"])
    assert g.valid('{"tool": "calendar_day", "arg_a": "morgen"}', s) and g.valid('{"tool": "none"}', s)
    for bad in ('{"tool": "calendar_day", "arg_a": null}', '{"tool": "nope"}', '{"tool": "none", "x": "y"}'):
        assert not g.valid(bad, s)
    assert len(g.schema_anyof(60)["anyOf"]) == 60
