"""The choice between qualified paths: purpose limit first, the established path as the default, the cycle only for a condition and only when qualified, flagged and the machine allows it."""

from vyvy_core import path_choice as P

COND = "Gibt es Überfälliges? Wenn ja, zeig meine Stunden."


def test_the_purpose_limit_is_always_first():
    assert P.choose(COND, purpose_blocked=True, cycle_flag=True, qualified={"cycle": True}).path == "purpose_guard"


def test_the_established_path_is_the_default_and_the_cycle_needs_every_condition():
    assert P.choose("Was liegt heute an?", cycle_flag=True, qualified={"cycle": True}).path == "established"
    d = P.choose(COND, cycle_flag=True)  # flagged but not qualified (the shipped state)
    assert d.path == "established" and d.rejected["cycle"] == "not qualified"
    assert P.choose(COND, cycle_flag=False, qualified={"cycle": True}).rejected["cycle"].startswith("flag off")
    assert P.choose(COND, cycle_flag=True, qualified={"cycle": True}, ram_mb=3000).rejected["cycle"].startswith("memory below")
    assert P.choose(COND, cycle_flag=True, qualified={"cycle": True}, ram_mb=8000, loaded_models=2).rejected["cycle"].startswith("a second large model")
    assert P.choose(COND, cycle_flag=True, qualified={"cycle": True}, ram_mb=8000).path == "cycle"


def test_nothing_is_qualified_for_the_cycle_in_the_shipped_data():
    assert P.QUALIFIED == {"established": True, "cycle": False}
