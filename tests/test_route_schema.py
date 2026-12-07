import json

from vyvy_core import route_schema as rs


def test_every_tool_has_exactly_one_shape_and_nothing_foreign_can_be_written():
    assert rs.covers_every_tool()
    sch = rs.per_tool_schema()
    assert len(sch["anyOf"]) == 11
    for b in sch["anyOf"]:
        assert b["additionalProperties"] is False and b["required"] == ["tool"] and len(b["properties"]["tool"]["enum"]) == 1
        assert all(v == {"type": "string"} for k, v in b["properties"].items() if k != "tool")  # a string or absent, never null
    by = {b["properties"]["tool"]["enum"][0]: set(b["properties"]) - {"tool"} for b in sch["anyOf"]}
    assert by["tasks_overdue"] == set() and by["doc_compare"] == {"doc_id", "doc_id2"} and by["mail_summary"] == {"mail_id"}
    assert len(json.dumps(sch)) < 3000


def test_the_arguments_are_the_ones_the_engine_reads():
    from vyvy_core.router import ARG_FIELDS

    assert {a for args in rs.ARGS_BY_TOOL.values() for a in args} <= set(ARG_FIELDS)
