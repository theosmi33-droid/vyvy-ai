"""The compliance register names evidence that exists, says what is missing, and never sets the legal review itself."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import compliance_check as cc  # noqa: E402

REG = json.loads((ROOT / "core" / "compliance_register.json").read_text(encoding="utf-8"))


def test_every_requirement_of_the_register_has_evidence_that_exists_and_says_what_is_missing():
    assert cc.check(REG) == []
    assert len(REG["requirements"]) >= 20 and {q["area"] for q in REG["requirements"]} >= {"Datensouveränität", "KI-Verordnung", "Lizenzen", "Urheberrecht", "DACH", "Souveränität"}
    assert all(q["legal_review"] == "offen" for q in REG["requirements"])  # only the owner or qualified staff may confirm, never this tool or a session


def test_a_broken_entry_is_found():
    import copy

    r = copy.deepcopy(REG)
    r["requirements"][0]["evidence"] = [{"file": "vyvy_core/does_not_exist.py", "contains": "x"}]
    r["requirements"][1]["evidence"] = [{"file": "vyvy_core/guard.py", "contains": "this text is not in the file"}]
    r["requirements"][2]["status"] = "teilweise"
    r["requirements"][2].pop("gap", None)
    r["requirements"][3]["legal_review"] = "bestätigt"
    msgs = " ".join(cc.check(r))
    assert "fehlt" in msgs and "enthält" in msgs and "braucht die Angabe" in msgs and "confirmed_by" in msgs


def test_only_the_named_modules_may_open_a_network_connection():
    """Data sovereignty (DS-02): outgoing network traffic exists only in the modules that talk to the local model server (its client, its timing wrapper, the supervisor's health probe); the controlled web search goes through an exchangeable adapter that the host provides."""
    netz = r"(?:urllib\.request|urllib3|requests|socket|ssl|http\.client|httpx|aiohttp|ftplib|smtplib|websocket\w*|websockets)"
    network = re.compile(r"^\s*import\s+[^\n#]*\b" + netz + r"\b"  # also "import os, socket"
                         r"|^\s*from\s+" + netz + r"\b"
                         r"|^\s*from\s+urllib\s+import\s+[^\n#]*\brequest\b|^\s*from\s+http\s+import\s+[^\n#]*\bclient\b"  # "from urllib import request", "from http import client"
                         r"|(?:importlib\.import_module|__import__)\(\s*['\"]" + netz, re.M)  # a dynamic import of the same modules
    for verdeckt in ("import os, socket", "from urllib import parse, request", "from http import client", "import ssl", "from websocket import create_connection",
                     "m = importlib.import_module('socket')", "x = __import__(\"urllib.request\")"):  # auditor 16.12.2026: the pattern saw only the first module at the start of a line
        assert network.search(verdeckt), verdeckt
    assert not network.search("from urllib import parse") and not network.search("import json, re")
    found = sorted(p.stem for p in (ROOT / "vyvy_core").glob("*.py") if network.search(p.read_text(encoding="utf-8")))
    assert found == ["llm", "ordner_index", "paketstart", "supervisor", "timed_llm", "windows_start"], found  # ordner_index asks the embedding model server it starts itself (loopback only, never through a proxy, checked below); the supervisor asks the local model server for its health (loopback only, tested in test_runtime_failsafe); the web search talks to an exchangeable adapter and opens no connection itself; windows_start (Windows-Beta, 18.12.2026) imports socket only to find a free loopback port and to BLOCK every connection to another address (offline guard, tested in test_windows_start)
    assert "127.0.0.1" in (ROOT / "vyvy_core" / "llm.py").read_text(encoding="utf-8")  # the model server is the local one
    ordner = (ROOT / "vyvy_core" / "ordner_index.py").read_text(encoding="utf-8")
    assert set(re.findall(r"https?://([^/:\"'{}]+)", ordner)) == {"127.0.0.1"} and "urllib.request.ProxyHandler({})" in ordner and "urlopen(" not in ordner  # one fixed address, no proxy from the environment
    start = (ROOT / "vyvy_core" / "paketstart.py").read_text(encoding="utf-8")  # Windows-Paket (Eigentümer 31.12.2026): einmaliger Bezug des festgelegten Sprachmodells, sonst nur dieser Rechner
    assert set(re.findall(r"https?://([^/:\"'{}]+)", start)) == {"127.0.0.1", "huggingface.co"} and "urllib.request.ProxyHandler({})" in start and "urlopen(" not in start.replace("oeffne=urllib.request.urlopen", "")
    assert start.count("huggingface.co") == 1 and "Jetzt herunterladen? [j/N]" in start and "pruefsumme(teil)" in start  # ein fester Ort, nur nach Zustimmung, mit Prüfsumme
    assert "Offlinebetrieb: Verbindung zu" in (ROOT / "vyvy_core" / "windows_start.py").read_text(encoding="utf-8")  # the one added module blocks other addresses, it does not open them


READY = json.loads((ROOT / "core" / "release_readiness.json").read_text(encoding="utf-8"))


def test_the_release_readiness_register_covers_the_17_points_with_evidence_and_never_claims_more_than_it_shows():
    assert cc.check_readiness(READY) == []
    assert [q["dod"] for q in READY["items"]] == list(range(1, 18))
    assert {q["status"] for q in READY["items"]} <= {"VERIFIED", "PARTIAL", "OPEN", "BLOCKED"}
    assert all(q["blocked_by"] for q in READY["items"] if q["status"] == "BLOCKED")
    assert not [q for q in READY["items"] if q["status"] == "VERIFIED" and not q["runs"]]  # a point is verified only with measured runs
    assert [q["dod"] for q in READY["items"] if q["status"] == "BLOCKED"] == [3, 15, 16]  # hardware, legal review, independent acceptance: nothing the development can decide (the private archive exists since 15.12.2026: point 9 is PARTIAL)


def test_a_readiness_entry_that_claims_verification_without_measured_runs_or_with_an_open_gap_is_found():
    import copy

    r = copy.deepcopy(READY)
    r["items"][0].update(status="VERIFIED", runs=[])
    r["items"][1].update(status="OPEN", gap="")
    r["items"][2].update(blocked_by="")
    r["items"][3]["evidence"] = [{"file": "vyvy_core/guard.py", "contains": "kommt nicht vor"}]
    msgs = " ".join(cc.check_readiness(r))
    assert "VERIFIED braucht Nachweis" in msgs and "braucht die Angabe, was fehlt" in msgs and "BLOCKED braucht blocked_by" in msgs and "enthält" in msgs



def test_every_requirement_names_its_legal_source_and_the_legal_release_stays_open():
    import json as _json
    from pathlib import Path as _P

    reg = _json.loads((_P(__file__).resolve().parent.parent / "core" / "compliance_register.json").read_text(encoding="utf-8"))
    assert cc.check_sources(reg) == []
    assert all(q["needs_legal_release"] is True for q in reg["requirements"]) and not any(q["legal_review"] == "bestätigt" for q in reg["requirements"])  # no self-certification
    assert all(ls["valid_as_of"].startswith("UNBELEGT") for q in reg["requirements"] for ls in q["legal_sources"])  # the validity of a version is not claimed
    bad = _json.loads(_json.dumps(reg))
    bad["requirements"][0]["legal_sources"] = [{"instrument": "x", "article": "", "url": "http://x", "valid_as_of": ""}]
    assert any("Rechtsquelle unvollständig" in p for p in cc.check_sources(bad))
