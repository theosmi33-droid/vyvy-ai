"""The consumer entry (vyvy_core/product.py): set up, chat, diagnose, update, roll back, uninstall, migrate. Stand-in packages signed with a throw-away test signature; no model, no network."""

import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vyvy_core import hardware  # noqa: E402
from vyvy_core import model_update as mu  # noqa: E402
from vyvy_core import product as P  # noqa: E402

SIGNER = ed25519.Ed25519PrivateKey.generate()
SIGN = SIGNER.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
VERIFY = SIGNER.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def package(tmp_path, rev, payload=b"weights", **kw):
    src = tmp_path / f"pkg-{rev[:4]}"
    src.mkdir()
    (src / "model.gguf").write_bytes(payload)
    lic = mu.add_license_files(src, "Apache License, Version 2.0 (Teststand)", "Basismodell, Änderung: Quantisierung (Teststand)")
    m = {"package": "stand-in/professional-8gb", "revision": rev, "files": [{"file": "model.gguf", "bytes": len(payload), "sha256": mu.sha256_file(src / "model.gguf")}, *lic], "core_api": [1, 3], "class": "professional-8gb",
         "memory_limit_mb": 8000, "runtime": "r@" + "c" * 40, "license": "apache-2.0", **kw}
    (src / "manifest.json").write_text(json.dumps(mu.sign(m, SIGN)), encoding="utf-8")
    return src


@pytest.fixture
def key_file(tmp_path):
    p = tmp_path / "public.key"
    p.write_text(VERIFY.hex(), encoding="utf-8")
    return p


def host(ram_gb):
    return hardware.Host(int(ram_gb * 1e9), "cpu", 4, 8, (), None, None, "TestOS")


@pytest.fixture(autouse=True)
def sixteen_gb_machine(monkeypatch):
    monkeypatch.setattr(P.hardware, "detect_host", lambda: host(16))  # the class of the test package is professional-8gb; the machine of the developer must not decide the test


def test_the_place_for_data_is_the_systems_own_per_operating_system(tmp_path):
    assert P.default_data_dir({"LOCALAPPDATA": "C:/Users/a/AppData/Local"}, "Windows") == Path("C:/Users/a/AppData/Local") / "VYVY"
    assert P.default_data_dir({}, "Darwin").parts[-3:] == ("Library", "Application Support", "VYVY")
    assert P.default_data_dir({"XDG_DATA_HOME": "/x"}, "Linux") == Path("/x/vyvy")


def test_the_profile_follows_the_memory_and_never_steps_up_or_pretends_to_be_released():
    assert P.choose_profile(host(2))["mode"] == "lite" and "Grundumfang" in P.choose_profile(host(2))["message"]
    edge = P.choose_profile(host(8.6))
    assert edge["class"] == "edge-4gb" and edge["profile"].startswith("edge-4gb/main/") and edge["qualified"] is False and "nicht freigegeben" in edge["message"]
    assert P.choose_profile(host(16))["class"] == "professional-8gb"
    assert P.choose_profile(host(64))["class"] == "professional-8gb"  # larger classes are only planned: no silent step to an unqualified class


def test_a_low_disk_stops_the_setup_with_a_sentence_and_changes_nothing(tmp_path, monkeypatch):
    class U:
        free = 10**9

    monkeypatch.setattr(P.shutil, "disk_usage", lambda p: U)
    rep = P.setup(tmp_path / "d")
    assert rep["ok"] is False and "Speicherplatz" in rep["message"] and not (tmp_path / "d" / "state.json").exists()


def test_setup_with_a_signed_package_then_chat_diagnose_status(tmp_path, key_file):
    d = tmp_path / "data"
    rep = P.setup(d, package(tmp_path, "a" * 40), key_file, backend="stand_in")
    assert rep["ok"] and P.active_package(d) is not None
    st = P.status(d)
    assert st["ok"] and st["schema_version"] == P.STATE_VERSION
    ans = P.chat(d, "Was liegt heute an?", "stand_in", daten="test")  # die festen Testdaten nur auf ausdrücklichen Wunsch
    assert ans["ok"] and ans["status"] == "answered" and any("Ersatzmodell" in n for n in ans["notes"])
    assert P.diagnose(d)["ok"] is True


def test_an_unsigned_altered_or_keyless_package_installs_nothing(tmp_path, key_file):
    d = tmp_path / "data"
    src = package(tmp_path, "b" * 40)
    assert P.setup(d, src, None)["ok"] is False  # no key: nothing is installed
    m = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
    m["revision"] = "c" * 40
    (src / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    rep = P.setup(d, src, key_file)
    assert rep["ok"] is False and "abgelehnt" in rep["message"] and P.active_package(d) is None


def test_chat_before_setup_and_without_a_model_say_so_in_plain_words(tmp_path, key_file):
    assert "noch nicht eingerichtet" in P.chat(tmp_path / "none", "Hallo")["message"]
    d = tmp_path / "data"
    P.setup(d)  # no package: the base scope
    ans = P.chat(d, "Fass die Mail von Peter Weber zusammen.", "none")  # a question that needs the model: said so, no crash, nothing invented
    assert ans["ok"] is False and "braucht das Sprachmodell" in ans["message"] and "Grundumfang" in ans["message"]


def test_the_diagnosis_finds_a_changed_model_file(tmp_path, key_file):
    d = tmp_path / "data"
    P.setup(d, package(tmp_path, "d" * 40), key_file, backend="stand_in")
    f = next((d / "store").glob("*/*/model.gguf"))
    f.write_bytes(b"changed")
    rep = P.diagnose(d)
    assert rep["ok"] is False and "Modellpakete" in rep["message"]


def test_update_switches_only_when_healthy_and_a_bad_package_leaves_everything_as_it_was_then_rollback(tmp_path, key_file):
    d = tmp_path / "data"
    P.setup(d, package(tmp_path, "e" * 40), key_file, backend="stand_in")
    first = P.active_package(d)
    up = P.update(d, package(tmp_path, "f" * 40, payload=b"newer"), key_file)
    assert up["ok"] and up["active_package"] != first and up["previous"] == first
    bad = package(tmp_path, "1" * 40, payload=b"x")
    (bad / "model.gguf").write_bytes(b"flipped byte")  # damaged on the way
    rej = P.update(d, bad, key_file)
    assert rej["ok"] is False and rej["active_package"] == up["active_package"] and P.diagnose(d)["ok"] is True
    back = P.rollback(d)
    assert back["ok"] and back["active_package"] == first


def test_a_state_of_an_older_version_is_migrated_with_a_backup_and_a_newer_one_is_refused(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    (d / "state.json").write_text(json.dumps({"schema_version": 1, "model": {"file": "x"}}), encoding="utf-8")
    r = P.migrate(d)
    assert r == {"migrated": True, "from": 1, "to": P.STATE_VERSION} and (d / "state.v1.bak").exists()
    assert P.load_state(d)["packages"] == [{"legacy": {"file": "x"}}] and P.migrate(d)["migrated"] is False
    (d / "state.json").write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="neueren Version"):
        P.migrate(d)


def test_uninstall_keeps_the_persons_data_unless_asked_and_removes_only_what_it_wrote(tmp_path, key_file):
    d = tmp_path / "data"
    P.setup(d, package(tmp_path, "2" * 40), key_file, backend="stand_in")
    (d / "meine_notizen.txt").write_text("privat", encoding="utf-8")
    r = P.uninstall(d)
    assert "store" in r["removed"] and r["kept_data"] and (d / "state.json").exists() and (d / "meine_notizen.txt").exists()
    r = P.uninstall(d, purge_data=True)
    assert not (d / "state.json").exists() and (d / "meine_notizen.txt").exists()  # the person's own file is never touched


def test_an_unreachable_model_server_gives_a_sentence_and_no_crash(tmp_path):
    d = tmp_path / "data"
    P.save_state(d, {"schema_version": P.STATE_VERSION, "mode": "model", "profile": "edge-4gb/main/gemma-4-e2b-q40-ple-q3", "backend": "llama_url", "server_url": "http://127.0.0.1:9", "packages": []})
    r = P.chat(d, "Was liegt heute an?", "llama_url")
    assert r["ok"] is False and "antwortet gerade nicht" in r["message"]
    P.save_state(d, {"schema_version": P.STATE_VERSION, "mode": "model", "profile": "gibt-es-nicht", "backend": "llama_url", "server_url": "http://127.0.0.1:9", "packages": []})
    assert "nicht gestartet" in P.chat(d, "Was liegt heute an?", "llama_url")["message"]


def test_ein_rechner_mit_acht_gigabyte_meldet_weniger_als_acht_und_bekommt_trotzdem_edge():
    for gb in (7.4, 7.7, 8.0):
        assert P.choose_profile(host(gb))["class"] == "edge-4gb", gb
    assert P.choose_profile(host(6.9))["mode"] == "lite"  # unter 90 % des Klassenziels bleibt es der Grundumfang


def test_die_dialogschleife_stellt_jede_zeile_im_selben_gespraech_und_endet_bei_leerer_zeile(monkeypatch, tmp_path):
    fragen, ausgabe = [], []
    monkeypatch.setattr(P, "chat", lambda data, frage, backend, allgemein, gespraech, lernen, **k: fragen.append((frage, gespraech, backend)) or {"ok": True, "text": f"Antwort auf {frage}"})
    eingaben = iter(["Was kostet 100 Euro netto brutto bei 19 Prozent?", "Und bei 7 Prozent?", ""])
    P.dialogschleife(tmp_path, "llama_url", None, "interaktiv", False, lies=lambda _: next(eingaben), schreibe=ausgabe.append)
    assert [f[0] for f in fragen] == ["Was kostet 100 Euro netto brutto bei 19 Prozent?", "Und bei 7 Prozent?"] and {f[1] for f in fragen} == {"interaktiv"}
    assert ausgabe[-1] == "Antwort auf Und bei 7 Prozent?" and "auf diesem Rechner" in ausgabe[0]


def test_ohne_ausdrueckliche_testdaten_gibt_das_produkt_keine_erfundenen_persoenlichen_daten_aus(tmp_path):
    d = tmp_path / "data"
    P.setup(d, backend="stand_in")
    # der Ersatzmodell-Weg fragt den Kalender; im Produktbetrieb ist keine Quelle verbunden
    ohne = P.chat(d, "Was liegt heute an?", "stand_in")
    text = ohne.get("text") or ohne.get("message") or ""
    assert "nicht mit VYVY verbunden" in text and "Teambesprechung" not in text and "Müller" not in text and "07.12.2026" not in text and "Montag, 07" not in text
    mit = P.chat(d, "Was liegt heute an?", "stand_in", daten="test")
    assert "07.12.2026" in (mit.get("text") or "") or "Teambesprechung" in (mit.get("text") or "") or "keine Termine" in (mit.get("text") or "")


def test_jedes_lesende_werkzeug_sagt_ohne_quelle_dass_nichts_verbunden_ist_und_erfindet_nichts():
    import datetime as dt

    from vyvy_core import tools as T
    from vyvy_core.auth import Identity
    from vyvy_core.data import NichtVerbundeneDaten

    wer = Identity("person", "lokal", frozenset({"buero"}))
    ohne = NichtVerbundeneDaten()
    heute = dt.date(2030, 1, 2)
    for name in ("calendar_day", "calendar_find", "tasks_find", "tasks_overdue", "time_sum", "mail_summary", "mail_draft", "pdf_find", "doc_compare", "sheet_sum", "project_gaps"):
        r = T.TOOLS[name](wer, ohne, heute)
        assert r.ok is False and "nicht mit VYVY verbunden" in (r.abstain or ""), name


def test_das_datum_des_produkts_ist_das_lokale_datum_des_rechners_nicht_das_testdatum(tmp_path):
    import datetime as dt

    assert P.lokales_datum() == dt.datetime.now().astimezone().date()
    assert P.quelle_wahl({}, None) == P.KEINE_QUELLE and P.quelle_wahl({"datenquelle": "test"}, None) == "test" and P.quelle_wahl({"datenquelle": "test"}, "keine") == "keine"
    with pytest.raises(ValueError):
        P.quelle_wahl({}, "demo")
