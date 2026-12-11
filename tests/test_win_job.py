"""Windows-Jobobjekt (vyvy_core/win_job.py). Plattformunabhängig: sagt klar, dass es nicht Windows ist, wirft nie. Nur Windows: das Kind landet im Job, eine Speichergrenze verweigert die Zuteilung, das Schließen des Jobs beendet das Kind, eine
ungültige Kennung ergibt applied False mit Grund. Die Windows-Fälle laufen im Plattformlauf (tests-platform.yml, windows-latest); ohne diesen Lauf gilt der Schutz nicht als geprüft."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from vyvy_core import win_job

windows = pytest.mark.skipif(sys.platform != "win32", reason="nur Windows: Job-Objekte; im Plattformlauf auf windows-latest geprüft")


def test_off_windows_the_answer_is_a_clear_no_and_never_an_exception():
    if sys.platform == "win32":
        pytest.skip("läuft auf Windows in den echten Fällen")
    r = win_job.confine(1, 512)
    assert r["applied"] is False and "kein Windows" in r["reason"] and r["job"] is None and not win_job.available()


def test_a_non_positive_limit_is_refused_with_a_reason():
    r = win_job.confine(1, 0)
    assert r["applied"] is False and r["reason"]


@windows
def test_the_child_is_in_the_job_and_closing_the_job_ends_it():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        r = win_job.confine(p.pid, 512)
        assert r["applied"] is True, r["reason"]
        assert p.poll() is None
        assert (r["job"].peak_mb() or 0) > 0
        r["job"].close()
        for _ in range(50):
            if p.poll() is not None:
                break
            time.sleep(0.1)
        assert p.poll() is not None, "KILL_ON_JOB_CLOSE hat das Kind nicht beendet"
    finally:
        if p.poll() is None:
            p.terminate()


@windows
def test_a_process_that_asks_for_more_than_the_limit_is_refused_its_memory():
    code = "import sys; b = bytearray(600*1000*1000); print('ALLOCATED')"
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2); " + code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    r = win_job.confine(p.pid, 200)  # limit 200 MB, the child wants 600 MB after two seconds
    try:
        assert r["applied"] is True, r["reason"]
        out, err = p.communicate(timeout=60)
        assert "ALLOCATED" not in out and p.returncode != 0 and "MemoryError" in err, (p.returncode, out, err[-200:])  # negative control: without the job the same child prints ALLOCATED
    finally:
        r["job"].close()


@windows
def test_an_invalid_process_id_fails_closed_with_a_reason():
    r = win_job.confine(0x7FFFFFF0, 512)
    assert r["applied"] is False and r["reason"] and r["job"] is None
