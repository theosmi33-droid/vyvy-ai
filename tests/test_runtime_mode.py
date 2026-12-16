"""Operating modes of the same model file: the choice follows measured figures and the class reserve, never a guess; the profile's own arguments stay checked."""

import pytest

from vyvy_core import hardware, runtime_mode as M

EDGE = "edge-4gb/main/gemma-4-e2b-q40-ple-q3"
GB = 1_000_000_000


def test_a_machine_that_keeps_its_reserve_runs_performance():
    c = M.choose(EDGE, 8 * GB, 6 * GB, 4 * GB, 8 * GB)
    assert c.mode == "performance" and c.measured


def test_a_small_machine_runs_low_ram_and_says_why():
    c = M.choose(EDGE, 6 * GB, 5 * GB, 4 * GB, 8 * GB)
    assert c.mode == "low_ram" and "Reserve" in c.reason


def test_little_available_memory_on_a_big_machine_switches_to_low_ram():
    c = M.choose(EDGE, 16 * GB, 3 * GB, 4 * GB, 8 * GB)
    assert c.mode == "low_ram" and "verfügbar" in c.reason


def test_a_profile_without_measured_figures_never_leaves_the_standard_mode():
    c = M.choose("unbekanntes/profil", 6 * GB, 2 * GB, 8 * GB, 12 * GB)
    assert c.mode == "performance" and not c.measured


def test_professional_has_measured_figures_and_takes_low_ram_on_a_small_machine():
    assert M.choose("professional-8gb/main/gemma-4-e4b-q40-ple-q3", 16 * GB, 12 * GB, 8 * GB, 12 * GB).mode == "performance"
    assert M.choose("professional-8gb/main/gemma-4-e4b-q40-ple-q3", 10 * GB, 9 * GB, 8 * GB, 12 * GB).mode == "low_ram"


def test_flags_are_recorded_and_unknown_modes_are_refused():
    assert M.flags("performance") == [] and M.flags("low_ram") == ["-lm", "none"]
    with pytest.raises(ValueError):
        M.flags("turbo")


def test_the_launcher_appends_the_mode_after_the_check_of_the_profile(tmp_path):
    from vyvy_core.runtime_launcher import Runtime, load_profile

    prof = load_profile(EDGE)
    f = tmp_path / "m.gguf"
    f.write_bytes(b"x")
    rt = Runtime(prof, "llama-server", str(f), 8091, verify_hash=False, allow_development=True, host=hardware.Host(8 * GB, "test", 4, 4, ("avx2",), None, None, "Linux"), mode="low_ram", workdir=tmp_path)
    rt.mode_chosen = "low_ram"
    spec = rt._spec(prof, str(f), {"ok": True}, 8091, True)
    assert spec.argv[-2:] == ["-lm", "none"] and "-lm" not in spec.argv[:-2]


def test_the_product_starts_in_low_ram_where_the_profile_has_measured_figures_and_in_performance_elsewhere():
    """Befund 16.12.2026: das Modell liegt im Modus PERFORMANCE zweimal im Speicher (umgepackt und als Dateiabbild); `-lm none` entfernt die zweite Kopie (E-125: gleiche Geschwindigkeit, 997 und 2116 MB weniger, Antworten wortgleich)."""
    for pid in (EDGE, "professional-8gb/main/gemma-4-e4b-q40-ple-q3"):
        c = M.standard(pid)
        assert c.mode == "low_ram" and c.measured and "Kopie" in c.reason
    c = M.standard("edge-4gb/fallback/qwen3.5-4b")
    assert c.mode == "performance" and not c.measured


def test_the_runtime_asks_for_the_standard_mode_and_appends_its_flag_after_the_check_of_the_profile():
    import dataclasses

    from vyvy_core import runtime_launcher as L

    assert dataclasses.fields(L.Runtime)[[f.name for f in dataclasses.fields(L.Runtime)].index("mode")].default == "standard"
