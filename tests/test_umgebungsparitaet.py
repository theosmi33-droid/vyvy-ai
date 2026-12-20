"""Test, personal lab and product measurement run the same libraries, the same runtime build and no hidden behaviour switch.

Finding 17.12.2026: the cloud runs of the suite had no Babel, Pint, python-docx and openpyxl (the unit check and every file task were never measured there), and the product-path measurement installed only
pypdf. requirements.txt is the one list; every environment that runs the product code must carry its pins.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the libraries of the model runtime and the model download are not part of these Python environments (the runtime is the server binary of the profile)
NICHT_IN_DIESEN_UMGEBUNGEN = {"llama-cpp-python", "huggingface_hub"}
NUR_IM_TESTLAUF = {"cryptography"}  # the signature check of update packages: not on the path of an answer, so neither the lab nor the measurements need it
UMGEBUNGEN = (".github/workflows/tests.yml", ".github/workflows/lab-suite.yml", ".github/workflows/lab-probe.yml", ".github/workflows/product-check.yml", "tools/lab_setup.sh")
# behaviour switches that a measurement of the general solver may set (everything else would make the lab measure another product)
ERLAUBTE_SCHALTER = {"VYVY_DIAGNOSE", "VYVY_KERN_FRIST", "VYVY_LAB_GEDAECHTNIS", "VYVY_LAB_HEUTE", "VYVY_PROMPT_VARIANTE"}  # the time limit per answer; the place of the memory file (a path, no behaviour); the fixed day of the lab (a date for the demo calendar, no behaviour: runs of different days stay comparable); the prompt variant of an
# offline optimisation run; VYVY_DIAGNOSE=D0 is the diagnostic stage of the pairs (tools/diagnose_d0.py): it gives correct intermediate information in the measurement only, is named in the result's meta and is never reported as a product result
# (empty by default = the product's blocks; a set variant is named in the result's meta and is never reported as a measurement of the product)


def _pins() -> dict[str, str]:
    out = {}
    for zeile in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([0-9][A-Za-z0-9_.+-]*)\s*", zeile)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _installiert(pfad: str) -> str:
    return "\n".join(z for z in (ROOT / pfad).read_text(encoding="utf-8").splitlines() if "pip install" in z)


def test_every_environment_carries_the_pins_of_requirements_txt():
    pins = {k: v for k, v in _pins().items() if k not in NICHT_IN_DIESEN_UMGEBUNGEN}
    assert {"Babel", "Pint", "python-docx", "openpyxl", "reportlab", "pypdf", "pillow", "cryptography"} <= set(pins), pins
    fehlt = {}
    for pfad in UMGEBUNGEN:
        text = _installiert(pfad)
        luecken = [f"{k}=={v}" for k, v in pins.items() if (pfad.endswith("tests.yml") or k not in NUR_IM_TESTLAUF) and not re.search(rf"(?i)(?<![\w-]){re.escape(k)}=={re.escape(v)}(?![\w.])", text)]
        if luecken:
            fehlt[pfad] = luecken
    assert not fehlt, fehlt


def test_the_runtime_is_built_with_the_same_flags_in_the_lab_and_in_the_runs():
    aktion = (ROOT / ".github/actions/runtime-build/action.yml").read_text(encoding="utf-8")
    flags = re.search(r'default: "(-DCMAKE_BUILD_TYPE=Release[^"]*)"', aktion).group(1).split()
    lab = (ROOT / "tools/lab_setup.sh").read_text(encoding="utf-8")
    cmake = next(z for z in lab.splitlines() if "cmake -S lab-build/llama" in z)
    gemeinsam = [f for f in flags if f.startswith("-D") and f != "-DCMAKE_BUILD_TYPE=Release"]
    assert gemeinsam and all(f in cmake for f in gemeinsam), (flags, cmake)
    assert "-DCMAKE_BUILD_TYPE=Release" in cmake


def test_the_lab_and_the_product_start_the_model_through_the_same_profile_path():
    backend = (ROOT / "tools/cloud_lab_backend.py").read_text(encoding="utf-8")
    assert "rl.Runtime(prof" in backend and "rl.load_profile(profile_id)" in backend and "prep = rt.prepare()" in backend  # profile, SHA-256 of the file, resource check, supervisor: the product's own start path
    lab_setup = (ROOT / "tools/lab_setup.sh").read_text(encoding="utf-8")
    assert "runtime_launcher" in lab_setup and 'p["runtime"]["commit"]' in lab_setup  # the lab builds the runtime at the commit of the profile


def test_the_lab_and_the_product_entry_use_the_one_dialog_function():
    assert "dialog.antworte(" in (ROOT / "tools/cloud_lab.py").read_text(encoding="utf-8")
    assert "dialog.antworte(" in (ROOT / "vyvy_core/product.py").read_text(encoding="utf-8")


def test_no_measurement_of_the_general_solver_sets_a_behaviour_switch_of_the_router():
    for pfad in (".github/workflows/lab-suite.yml", ".github/workflows/lab-probe.yml", ".github/workflows/product-check.yml", "tools/lab_setup.sh", "tools/lab_run.sh"):
        zeilen = [z for z in (ROOT / pfad).read_text(encoding="utf-8").splitlines() if "description:" not in z and not z.lstrip().startswith("#")]
        gesetzt = set(re.findall(r"\b(VYVY_[A-Z_]+)\s*[:=]", "\n".join(zeilen)))
        assert gesetzt <= ERLAUBTE_SCHALTER | {"VYVY_ARCHIVE_TOKEN"}, (pfad, gesetzt)


def test_a_prompt_variant_is_empty_by_default_and_named_in_every_result():
    wf = (ROOT / ".github/workflows/lab-suite.yml").read_text(encoding="utf-8")
    assert "default: '[\"\"]'" in wf and "VYVY_PROMPT_VARIANTE: ${{ matrix.variante }}" in wf
    assert '"variante": os.environ.get("VYVY_PROMPT_VARIANTE", "")' in (ROOT / "tools/lab_suite.py").read_text(encoding="utf-8")


def test_pydantic_bleibt_in_dem_bereich_den_die_oberflaeche_des_labors_zulaesst():
    """Befund 19.12.2026: gradio==5.50.0 verlangt pydantic<=2.12.3; mit 2.12.5 brach die Installation aller sechs Messläufe in 20 Sekunden ab (ResolutionImpossible)."""
    pydantic = tuple(int(x) for x in _pins()["pydantic"].split("."))
    for pfad in UMGEBUNGEN:
        if "gradio==5.50.0" in _installiert(pfad):
            assert pydantic <= (2, 12, 3), (pfad, pydantic)
