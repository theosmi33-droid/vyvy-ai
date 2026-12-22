"""tools/testteile.py teilt die öffentlichen Tests auf getrennte Maschinen auf: jede Testdatei läuft in genau einem Auftrag, auch eine, die heute dazukommt."""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import testteile as T  # noqa: E402

FLUSS = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
TEILE = len(json.loads(re.search(r"(?m)^        teil: (\[.*\])$", FLUSS).group(1)))


def _platte() -> list[str]:
    """Was `pytest tests` einsammeln würde, unabhängig vom Werkzeug bestimmt."""
    return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("*.py") if re.fullmatch(r"test_.*\.py|.*_test\.py", p.name))


def test_jede_testdatei_laeuft_in_genau_einem_auftrag():
    alle = [f for nr in range(1, TEILE + 1) for f in T.teil(nr, TEILE)] + T.lizenz()
    assert sorted(alle) == _platte()
    assert T.lizenz() == ["tests/test_lizenzfilter.py", "tests/test_sbom.py"]


@pytest.mark.parametrize("anzahl", [1, 2, 3, 5, 8, 12])
def test_die_aufteilung_ist_bei_jeder_anzahl_vollstaendig_ohne_leeren_teil_und_in_der_reihenfolge_der_suite(anzahl):
    teile = [T.teil(nr, anzahl) for nr in range(1, anzahl + 1)]
    zusammen = [f for t in teile for f in t]
    assert zusammen == [f for f in _platte() if f not in T.lizenz()] and all(teile)
    assert teile == [T.teil(nr, anzahl) for nr in range(1, anzahl + 1)]


def test_eine_neue_testdatei_landet_von_selbst_in_genau_einem_teil(tmp_path):
    for i in range(30):
        (tmp_path / f"test_{i:02}.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    dauer = {f"test_{i:02}.py": 1.0 for i in range(30)}
    vorher = [T.teil(nr, 3, tmp_path, dauer) for nr in (1, 2, 3)]
    assert [len(t) for t in vorher] == [10, 10, 10]
    (tmp_path / "test_14_neu.py").write_text("def test_a():\n    pass\n\ndef test_b():\n    pass\n", encoding="utf-8")
    nachher = [f for nr in (1, 2, 3) for f in T.teil(nr, 3, tmp_path, dauer)]
    assert len(nachher) == 31 and sum(f.endswith("test_14_neu.py") for f in nachher) == 1


def test_ein_teil_braucht_keine_datei_aus_einem_anderen_teil():
    """tests/test_hf_fetch_resume.py importiert aus tools/, ohne den Ordner einzutragen: im ungeteilten Lauf tat das eine frühere Datei, allein bricht sie ab (Fund vom 22.12.2026)."""
    assert 'python -m pytest -q -o pythonpath=tools "${dateien[@]}"' in FLUSS


def test_die_geschaetzte_dauer_ist_gleichmaessig_verteilt():
    dauer = T.sekunden()
    summen = [sum(T.gewicht(ROOT / f, dauer) for f in T.teil(nr, TEILE)) for nr in range(1, TEILE + 1)]
    assert max(summen) <= 1.5 * sum(summen) / TEILE, f"{summen}: neu messen, siehe Kopf von tools/testteile.py"


def test_ein_falscher_teil_bricht_ab_statt_die_ganze_suite_zu_starten(capsys):
    for falsch in (["0", "5"], ["6", "5"], ["2"], ["x", "5"]):
        with pytest.raises(SystemExit) as e:
            T.main(falsch)
        assert e.value.code not in (0, None), falsch
    assert capsys.readouterr().out == ""


def test_die_dauer_je_datei_kommt_aus_den_ergebnisdateien_der_teile(tmp_path):
    a, b = tmp_path / "a.xml", tmp_path / "b.xml"
    a.write_text('<testsuites><testsuite><testcase classname="tests.test_x" name="t1" time="1.25"/><testcase classname="tests.test_x.TestK" name="t2" time="0.5"/></testsuite></testsuites>', encoding="utf-8")
    b.write_text('<testsuites><testsuite><testcase classname="" name="tests.test_y" time="0.0"><skipped message="torch"/></testcase></testsuite></testsuites>', encoding="utf-8")
    assert T.messen([str(a), str(b)]) == {"test_x.py": 1.75, "test_y.py": 0.0}
