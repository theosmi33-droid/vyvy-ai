"""The tool catalogue says the same as the tables the engine uses (it must not drift), and every tool is complete."""

from vyvy_core import catalog as C
from vyvy_core import route_schema as RS
from vyvy_core import tools as T


def test_the_catalogue_derives_every_table_the_engine_uses():
    assert C.args_by_tool() == RS.ARGS_BY_TOOL
    assert C.tool_needs() == RS.TOOL_NEEDS
    assert C.required_args() == RS.REQUIRED_ARGS
    assert C.id_kinds() == RS.ID_KINDS
    assert C.read_actions() == T.READ_ACTIONS
    assert C.object_args() == T.OBJECT_ARGS


def test_the_catalogue_names_exactly_the_tools_of_the_engine():
    assert {t.name for t in C.TOOLS} == set(T.TOOLS)
    assert len(C.TOOLS) == len({t.name for t in C.TOOLS})


def test_every_tool_is_described_rated_and_checkable():
    for t in C.TOOLS:
        assert t.description.endswith(".") and t.right and t.result, t.name
        assert t.effect in ("read", "proposal"), t.name
        assert set(t.required) <= set(t.args), t.name
        assert {a for a, _ in t.ids} <= set(t.args) and {a for a, _ in t.objects} <= set(t.args), t.name
        assert (t.effect == "proposal") == t.right.endswith(".propose"), t.name


def test_no_tool_in_the_catalogue_can_execute_an_action():
    assert [t.name for t in C.TOOLS if t.effect == "proposal"] == ["task_from_note"]
