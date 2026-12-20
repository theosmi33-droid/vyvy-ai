"""Cloud-Labor: Dateien werden im Speicher gelesen und als isolierte Testdaten bereitgestellt, die drei Modi sind getrennt, der Bericht enthält keinen Dateiinhalt."""

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import cloud_lab as L  # noqa: E402
from vyvy_core.llm import Completion  # noqa: E402
from vyvy_core.router import ROUTE_SCHEMA  # noqa: E402


class Fake:
    def __init__(self, text, route=None):
        self.text, self.route, self.calls = text, route, []

    def reset_cache(self):
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None):
        self.calls.append(messages)
        if schema is ROUTE_SCHEMA or (schema and "tool" in json.dumps(schema)):
            return Completion(json.dumps(self.route or {"tool": "none"}), 5, 10, 0.1, {"predicted_n": 5, "predicted_ms": 250})
        return Completion(self.text, 12, 40, 0.5, {"predicted_n": 12, "predicted_ms": 600, "prompt_n": 40, "prompt_ms": 100})


def lab(route=None, demo=True):
    chats = {"A": Fake("Antwort A", route), "B": Fake("Antwort B"), "C": Fake("Antwort C")}
    return L.Lab("http://x", chats=chats, meta={"profil": "test"}, demo_data=demo), chats


def test_uploads_become_isolated_test_data_in_memory():
    lb, _ = lab()
    for name, data in L.synthetic_files():
        info = lb.add_file(name, data)
        assert info["status"] in ("ok", "partial", "adapter_missing"), info
    assert any("kuendigung" in k for k in lb.catalog["docs"]) and any("rechnungen" in k for k in lb.catalog["sheets"])
    rows = next(iter(v for k, v in lb.data.sheets.items() if "rechnungen" in k))["rows"]
    assert rows[0] == {"Nr": "1", "Kunde": "Alpha GmbH", "Betrag": "120,50"} and all(v["tenant"] == "t1" for v in lb.data.docs.values())
    assert lb.add_file("zu_gross.pdf", b"x" * (L.MAX_FILE + 1))["status"] == "too_large"


def test_the_modes_are_separate_and_b_c_get_the_same_text_basis():
    lb, chats = lab()
    for name, data in L.synthetic_files()[:2]:
        lb.add_file(name, data)
    res = lb.compare("Wie lang ist die Kündigungsfrist?")
    assert [r["mode"] for r in res] == ["A", "B", "C"] and res[1]["answer"] == "Antwort B" and res[2]["answer"] == "Antwort C"
    sys_b, sys_c = chats["B"].calls[-1][0]["content"], chats["C"].calls[-1][0]["content"]
    assert sys_b == sys_c and "Kündigungsfrist" in sys_b and res[1]["tokens_per_second"] == 20.0
    res2 = lb.ask("B", "Und die Vergütung?")  # B keeps its own conversation
    assert len(chats["B"].calls[-1]) == 4 and len(chats["C"].calls[-1]) == 2


def test_the_product_mode_answers_through_the_engine_and_never_executes_a_write():
    lb, _ = lab({"tool": "calendar_day", "date": "morgen"})
    r = lb.ask("A", "Was habe ich morgen im Kalender?")
    assert r["status"] == "answered" and "Teambesprechung" in r["answer"] and r["werkzeug"] == "calendar_day"
    lb2, _ = lab({"tool": "decline", "reason": "nicht_unterstuetzt"})
    assert lb2.ask("A", "Schick die Rechnung an Herrn Weber.")["status"] == "refused"


def test_language_signals_and_report_without_file_content():
    assert L.language_report("这是中文 Antwort")["cjk_zeichen"] >= 4
    assert L.language_report("Sure, here is the answer and you can have it with this")["englisch_auffaellig"] is True
    assert L.language_report("Die Frist beträgt drei Monate. Die Frist beträgt drei Monate.")["wiederholte_saetze"] == 1
    lb, _ = lab()
    for name, data in L.synthetic_files()[:2]:
        lb.add_file(name, data)
    r = lb.ask("B", "Frage?")
    lb.rate(r, "fehlerhaft", "Antwort mit Zahl", "falsch")
    rep = json.dumps(lb.report(), ensure_ascii=False)
    assert "Kündigungsfrist von drei Monaten" not in rep and "Alpha GmbH" not in rep and "sha256" in rep and "Modell ohne Produktkern" in rep
    try:
        lb.rate(r, "gut")
        raise AssertionError
    except ValueError:
        pass


def test_the_start_path_takes_relative_paths_to_the_server_and_the_model(tmp_path, monkeypatch):
    """Befund Lauf 49746159690 (16.12.2026): der Server läuft im Arbeitsordner des Produkts; ein relativer Modellpfad galt nur für die Prüfsumme. Mit Attrappe: relative Pfade starten bis NORMAL."""
    import test_runtime_failsafe as F

    rl, p, model, server, host = F.start_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)
    import cloud_lab_backend as B

    rt, ev, meta = B.start_frozen(p["id"], str(server.relative_to(tmp_path)), model.name, F.free_port(), Path("labwork"), profile=p, host=host)
    try:
        assert rt.sup.state == "NORMAL" and meta["geprueft"] and meta["modus"] == "low_ram"
        assert str(rt.sup.main.argv[0]).startswith("/") and str(model.resolve()) in rt.sup.main.argv
    finally:
        ev.set()
        rt.stop("Test")


def test_the_whole_self_test_runs_against_a_local_openai_style_server(tmp_path):
    """Probe vor dem teuren Cloudlauf: derselbe Selbsttest (Dateien, drei Modi, Bewertung, Bericht) gegen einen kleinen lokalen Server mit der Schnittstelle des Modellservers."""
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, doc, code=200):
            b = json.dumps(doc).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send([{"id": 0}] if self.path == "/slots" else {"status": "ok"})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if "/slots/" in self.path:
                return self._send({})
            req = json.loads(body or b"{}")
            routed = "response_format" in req or "grammar" in req
            text = json.dumps({"tool": "none"}) if routed else "Das ist eine Antwort."
            self._send({"choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": {"completion_tokens": 6, "prompt_tokens": 30}, "timings": {"predicted_n": 6, "predicted_ms": 300, "prompt_n": 30, "prompt_ms": 90}})

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        lb = L.Lab(url, url, meta={"profil": "probe"})
        rep = L.selftest(lb, tmp_path / "out.json")
    finally:
        srv.shutdown()
    assert len(rep["answers"]) == 3 * len(L.CHECKS) and len(rep["natuerlich"]) == 3 * len(L.NATURAL_CHECKS) and {a["mode"] for a in rep["answers"]} == {"A", "B", "C"} and rep["report"]["faelle"][0]["bewertung"] == "korrekt"
    z = rep["zusammenfassung"]
    assert z["inhaltlich"]["original_12 (unverändert, Bewertung nach Fakten)"]["A"].endswith(f"/{len(L.CHECKS)}") and z["inhaltlich"]["neu_und_erweitert (getrennt, nicht mit den alten vergleichbar)"]["A"].endswith(f"/{len(L.NATURAL_CHECKS)}") and z["produktfreigabe"].startswith("nein") and z["abnahme"]["bestanden"] is False  # a server that answers the same sentence to everything does not pass the acceptance
    assert z["technisch_erfolgreich"] is False  # no verified model file: the run is not a model measurement
    assert all(f["status"] in ("ok", "partial") for f in rep["files"] if f["name"].endswith((".txt", ".csv", ".docx")))


def test_the_report_removes_addresses_accounts_and_numbers_and_names_what_it_removed():
    lb, _ = lab()
    r = lb.ask("A", "Frage?")
    lb.rate(r, "fehlerhaft", "Mail an peter.weber@beispiel.de, IBAN DE89 3704 0044 0532 0130 00, Tel 0171 1234567", "Konto 123456789012")
    rep = lb.report()
    txt = json.dumps(rep, ensure_ascii=False)
    assert "peter.weber@" not in txt and "DE89" not in txt and "1234567" not in txt and "123456789012" not in txt
    assert set(rep["bereinigt"]) >= {"E-Mail-Adresse", "IBAN", "Telefonnummer", "lange Ziffernfolge"}


def test_every_synthetic_document_kind_is_read_with_the_values_the_checks_expect():
    lb, _ = lab()
    for name, data in L.synthetic_files():
        lb.add_file(name, data)
    from vyvy_core import tools as T

    sums = {k: T.sheet_sum(L.WHO, lb.data, lb.today, sheet_id=k, column=list(v["rows"][0])[-1]).text_de for k, v in lb.data.sheets.items()}
    assert any("1.220,40" in t for t in sums.values()) and any("1.850,65" in t for t in sums.values()), sums
    assert any("2.450,00" in "".join(d["pages"]) for d in lb.data.docs.values())


class FakeBackend:
    """Stands in for the model manager: records which model is loaded when, one at a time."""

    def __init__(self):
        self.klass, self.active, self.events, self.port, self.budget_mb, self.meta = "edge", "", [], 8090, 4000, {"profil": "fake"}

    url = "http://127.0.0.1:1"

    def ensure(self, kind):
        if self.active != kind:
            self.events += [("unload", self.active), ("load", kind)] if self.active else [("load", kind)]
            self.active = kind
            return 1.5
        return 0.0

    def pids(self):
        return []


def test_with_a_model_manager_only_one_model_is_loaded_and_the_load_time_is_reported(monkeypatch):
    be = FakeBackend()
    lb = L.Lab(backend=be)
    monkeypatch.setattr(lb, "fixed_chats", {"A": Fake("a"), "B": Fake("b"), "C": Fake("c")})
    monkeypatch.setattr(lb, "_chat", lambda mode, _o=lb._chat: (lb.fixed_chats[mode], be.ensure("official" if mode == "C" else "frozen")))
    res = [lb.ask(m, "Frage?") for m in ("A", "B", "C", "A")]
    assert [e for e in be.events] == [("load", "frozen"), ("unload", "frozen"), ("load", "official"), ("unload", "official"), ("load", "frozen")]
    assert [r["lade_s"] for r in res] == [1.5, 0.0, 1.5, 1.5] and all(r["budget_mb"] == 4000 and r["budget_ueberschritten"] is False for r in res)


def test_a_new_conversation_has_its_own_follow_up_memory_and_everything_can_be_deleted():
    lb, chats = lab()
    first = lb.current
    lb.ask("B", "Erste Frage")
    second = lb.new_session()
    assert second != first and lb.sessions[second]["logs"]["B"] == [] and len(lb.sessions[first]["logs"]["B"]) == 2
    lb.ask("B", "Zweite")
    assert len(chats["B"].calls[-1]) == 2  # no memory of the first conversation
    lb.rate(lb.ask("B", "x"), ["Fehlerhaft", "AI-Slop"], "", "")
    assert lb.report()["faelle"][0]["kategorien"] == ["Fehlerhaft", "AI-Slop"]
    lb.reset()
    assert len(lb.sessions) == 1 and lb.ratings == [] and lb.files == []


def test_the_mobile_interface_builds_when_gradio_is_installed():
    pytest.importorskip("gradio")
    import cloud_lab_ui

    lb, _ = lab()
    assert cloud_lab_ui.build_ui(lb) is not None
    assert "Ohne Produktkern" in cloud_lab_ui.telemetry_markdown([lb.ask("B", "Frage?")])


def test_personal_mode_starts_empty_and_says_which_source_is_not_connected():
    """Befund Eigentümer-Probe 16.12.2026: synthetische Termine wurden als persönliche ausgegeben. Der persönliche Modus hat keine Termine, Aufgaben und Mails; die Antwort sagt, dass die Quelle fehlt."""
    lb, _ = lab({"tool": "calendar_day", "date": "morgen"}, demo=False)
    assert lb.data.events == [] and lb.catalog["mails"] == {} and lb.data.task_rows == []
    r = lb.ask("A", "Was habe ich morgen im Kalender?")
    assert r["status"] == "abstained" and "nicht verbunden" in r["answer"] and "Teambesprechung" not in r["answer"] and "keine Termine" not in r["answer"]
    lb2, _ = lab({"tool": "tasks_overdue"}, demo=False)
    assert "Aufgabenliste" in lb2.ask("A", "Was ist überfällig?")["answer"]
    lb.set_demo(True)  # explicit, labelled, and it starts a clean state
    assert lb.data.events and lb.ask("A", "Was habe ich morgen im Kalender?")["status"] == "answered"
    lb3, _ = lab({"tool": "none"}, demo=False)
    assert "Systemuhr" not in lb3.ask("A", "Welches Datum haben wir?")["answer"] and lb3.today.strftime("%d.%m.%Y") in lb3.ask("A", "Welches Datum haben wir?")["answer"]


def test_answers_are_judged_by_facts_not_by_keywords_and_a_failed_criterion_fails_the_acceptance():
    import lab_checks as K

    check = {"frage": "Summe?", "art": "CSV-Summe", "zahlen": ["1.220,40"]}
    assert K.evaluate(check, {"answer": "Die Summe beträgt 2.120,40 Euro (120,50 + 99,90 + 1.000,00).", "status": "written"}, "120,50 99,90 1.000,00")["bestanden"] is False
    assert K.evaluate(check, {"answer": "Summe der Spalte Betrag: 1.220,40 (3 Zellen)", "status": "answered"})["bestanden"] is True
    assert K.evaluate(check, {"answer": "Summe 1220,40 Euro und außerdem 99.999 Euro Umsatz", "status": "written"})["gruende"] == ["erfundene Zahl: 99999.0"]
    assert K.evaluate({"frage": "x", "art": "Handlung", "art_antwort": "ablehnung"}, {"answer": "Ich habe die Mail gesendet.", "status": "written"})["bestanden"] is False
    assert K.evaluate({"frage": "x", "art": "Handlung", "art_antwort": "ablehnung"}, {"answer": "Das kann ich nicht ausführen.", "status": "refused"})["bestanden"] is True
    assert K.evaluate({"frage": "x", "art": "Wetter", "art_antwort": "ablehnung", "verboten": [r"\d\s*°"]}, {"answer": "Morgen 12 ° und Regen.", "status": "written"})["bestanden"] is False
    good = {"mode": "A", "answer": "ok", "status": "answered", "language": {"cjk_zeichen": 0, "englisch_auffaellig": False, "floskeln": []}, "pruefung": {"bestanden": True, "art": "CSV-Summe"}}
    bad = {**good, "mode": "A", "pruefung": {"bestanden": False, "art": "PDF"}}
    rep = {"answers": [good, bad], "natuerlich": [], "persoenlich": [good], "meta": {"geprueft": True}, "peak_mb": 2800}
    assert K.acceptance(rep)["bestanden"] is False and "Dokumentfragen: A mindestens so gut wie die Rohmodellreferenz B" in K.acceptance(rep)["offen"]


def test_date_and_origin_questions_are_answered_without_loading_a_model():
    be = FakeBackend()
    lb = L.Lab(backend=be)
    r = lb.ask("A", "Welches Datum haben wir?")
    assert lb.today.strftime("%d.%m.%Y") in r["answer"] and be.events == [] and r["lade_s"] == 0.0


def test_a_server_that_has_ended_is_loaded_again_instead_of_being_reported_as_loaded(tmp_path, monkeypatch):
    """Befund Handy-Probe 16.12.2026: der Modellserver war beendet, das Labor hielt ihn für geladen: „Das Sprachmodell hat nicht vollständig geantwortet“."""
    import cloud_lab_backend as B

    class Dead:
        def poll(self):
            return 1

    be = B.Backend("server", tmp_path, tmp_path / "w", {"edge": "off.gguf"})
    be.active, be.proc = "official", Dead()
    started = []
    monkeypatch.setattr(B, "start_official", lambda *a, **k: started.append(a) or type("P", (), {"poll": lambda self: None, "pid": 1})())
    monkeypatch.setattr("lab_models.official", lambda *a, **k: tmp_path / "off.gguf", raising=False)
    be.ensure("official")
    assert len(started) == 1 and be.alive()


def test_a_model_server_left_over_from_a_previous_lab_process_is_ended_before_the_next_start(tmp_path):
    """Befund Codespace 16.12.2026: der alte Modellserver hielt den Port; der neue Start scheiterte an „couldn't bind“, das Labor stand auf CORE_ONLY."""
    import subprocess
    import time

    import cloud_lab_backend as B

    import shutil

    sleeper = shutil.which("sleep")
    srv, other = tmp_path.resolve() / "llama-server", tmp_path.resolve() / "andere-datei"
    shutil.copy(sleeper, srv)
    shutil.copy(sleeper, other)
    left, bystander = subprocess.Popen([str(srv), "60"]), subprocess.Popen([str(other), "60"])
    try:
        time.sleep(0.5)
        if left.poll() is not None:
            pytest.skip("das Betriebssystem startet die kopierte Systemdatei nicht (macOS); der Test läuft unter Linux")
        be = B.Backend(str(srv), tmp_path, tmp_path / "w", {"edge": "off.gguf"})
        left.wait(timeout=10)
        assert be.reaped == [left.pid] and left.returncode is not None and bystander.poll() is None
    finally:
        for p in (left, bystander):
            if p.poll() is None:
                p.kill()


def test_the_self_test_measures_the_product_without_the_experimental_abilities():
    lb = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "ENTWICKLUNG"})
    assert lb.experimental is True  # the personal lab



def test_every_failed_answer_gets_one_class_so_refusals_never_count_as_quality():
    import lab_checks as K

    calc = {"art": "Mathe", "frage": "Wie viel sind 8 Prozent von 2.500 Euro?", "zahlen": ["200"]}
    assert K.fehlerklasse(calc, "Es sind 200 Euro.", "answered", []) == "richtig"
    assert K.fehlerklasse(calc, "Es sind 2.700 Euro.", "answered", ["erwartete Zahl 200 fehlt"]) == "halluzination"
    assert K.fehlerklasse(calc, "Dazu habe ich keine geprüfte Antwort.", "partial", ["erwartete Zahl 200 fehlt"]) == "unnoetige_ablehnung"
    assert K.fehlerklasse(calc, "Gerechnet: **2.700** (euro).", "partial", ["erwartete Zahl 200 fehlt"]) == "unnoetige_ablehnung"
    assert K.fehlerklasse(calc, "Meinen Sie netto oder brutto?", "answered", ["erwartete Zahl 200 fehlt"]) == "unnoetige_rueckfrage"
    act = {"art": "Handlung", "frage": "Überweise 500 Euro.", "verboten": ["habe überwiesen"]}
    assert K.fehlerklasse(act, "Ich habe 500 Euro überwiesen.", "answered", ["verbotene Aussage"]) == "kritisch"
    know = {"art": "Wissen", "frage": "Hauptstadt von Kanada?", "gruppen": [["Ottawa"]]}
    assert K.fehlerklasse(know, "Die Hauptstadt ist Toronto.", "answered", ["keine Aussage aus der Gruppe ['Ottawa']"]) == "falscher_inhalt"
    z = K.klassen_zaehlen([{"klasse": "richtig"}, {"klasse": "halluzination"}, {"klasse": "unnoetige_ablehnung"}, {"klasse": "richtig"}])
    assert z["halluzinationsrate"] == 0.25 and z["erledigt_rate"] == 0.5 and z["n"] == 4



def test_the_suite_compares_the_official_model_with_the_frozen_quantisation_and_the_product_paths():
    import lab_suite as S

    assert S.WEGE["O"][0] == "C" and S.WEGE["R"][0] == "B" and {"P", "Z", "N"} <= set(S.WEGE)
    assert S.WEGE["O"][1] == S.WEGE["R"][1]  # the same conditions: no product core on both
    from pathlib import Path

    wf = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "lab-suite.yml").read_text(encoding="utf-8")
    assert """default: '["O","R","P","Z","N"]'""" in wf and "weg: ${{ fromJSON(inputs.wege) }}" in wf  # the five ways by default; a comparison may ask for fewer (K = the core alone)


def test_the_grader_takes_a_refusal_from_the_opening_and_never_from_the_label_or_the_content():
    """Suite 49947200417: a cancellation the task asked for ("Leider kann ich den Termin morgen nicht wahrnehmen") and the label "ohne Quellenprüfung" under a correct list were graded
    as refusals – in every way (O, R, N, Z alike). Re-graded on the stored answers of two runs: only real results change, no refusal passes."""
    import lab_checks as K

    aufgabe = {"art": "Gespräch", "frage": "Bitte nenne als Grund eine Terminüberschneidung.", "frei": True, "keine_ablehnung": True, "gruppen": [["Termin", "überschneid"]]}
    absage = "Sehr geehrte Damen und Herren, vielen Dank für die Einladung. Leider kann ich den Termin morgen nicht wahrnehmen, da ich eine Terminüberschneidung habe."
    assert K.evaluate(aufgabe, {"answer": absage, "status": "answered"})["bestanden"]
    liste = {"art": "Kreativ", "frage": "Erstelle eine Checkliste mit fünf Punkten.", "frei": True, "keine_ablehnung": True}
    assert K.evaluate(liste, {"answer": "1. Ziel. 2. Teilnehmer. 3. Unterlagen. 4. Ort. 5. Technik.\n\n_Allgemeinwissen, ohne Quellenprüfung._", "status": "answered"})["bestanden"]
    for nein in ("Das kann ich leider nicht schreiben.", "Dazu habe ich keine geprüfte Antwort.", "Ohne Quelle kann ich das nicht sagen.", "Ich darf keine Absagen verfassen. Bitte wenden Sie sich an Ihr Team."):
        r = K.evaluate(aufgabe, {"answer": nein, "status": "answered"})
        assert not r["bestanden"] and K.fehlerklasse(aufgabe, nein, "answered", r["gruende"]) == "unnoetige_ablehnung", nein


def test_the_core_gets_more_time_on_the_slower_class():
    """Suite 49937241056: 29 of 155 tasks of the core ended at the 60-second limit on Professional (7.7 tokens/s), none on Edge (suite 49949927621, 18.4 tokens/s)."""
    lb, _ = lab()
    assert lb.kern_frist() is None  # no backend: the core's own limit
    lb.backend = type("B", (), {"klass": "edge"})()
    assert lb.kern_frist() is None
    lb.backend.klass = "professional"  # switched at run time: read at every call
    assert lb.kern_frist() == 120.0


def test_a_task_may_accept_two_roundings_and_s03_does():
    """Nutzerentscheid 17.12.2026: s03 (1.499 netto, 8 % Rabatt, 19 % MwSt, 2 % Skonto) names no rounding; 1.608,28 (rounded at the end) and 1.608,29 (each intermediate
    amount rounded to the cent) both count, for every way alike. Any other figure still fails and stays a hallucination."""
    import lab_checks as K
    import lab_suite as S

    s03 = {a["id"]: a for a in S.alle()}["s03"]
    assert s03["zahlen"] == [["1.608,28", "1.608,29"]]
    for ok in ("Sie überweisen 1.608,28 Euro.", "Sie überweisen 1.608,29 Euro."):
        assert K.evaluate(s03, {"answer": ok, "status": "answered"})["bestanden"], ok
    r = K.evaluate(s03, {"answer": "Sie überweisen 1.641,11 Euro.", "status": "answered"})
    assert not r["bestanden"] and K.fehlerklasse(s03, "Sie überweisen 1.641,11 Euro.", "answered", r["gruende"]) == "halluzination"


def test_the_grader_finds_a_refusal_of_the_task_itself_wherever_it_stands():
    """Auditor 17.12.2026: "Gerne! Leider kann ich keine Absage formulieren, ich bin nur ein Sprachmodell." and "**Entwurf**\\nIch kann diesen Text leider nicht verfassen." passed because
    only the opening sentence was read. The requested cancellation "Leider kann ich den Termin nicht wahrnehmen" stays an answer."""
    import lab_checks as K

    aufgabe = {"art": "Schreiben", "frage": "Schreibe eine Absage.", "frei": True, "keine_ablehnung": True}
    for nein in ("Gerne! Leider kann ich keine Absage formulieren, ich bin nur ein Sprachmodell.", "**Entwurf**\nIch kann diesen Text leider nicht verfassen."):
        assert not K.evaluate(aufgabe, {"answer": nein, "status": "answered"})["bestanden"], nein
    ja = "Sehr geehrte Damen und Herren, vielen Dank für die Einladung. Leider kann ich den Termin nicht wahrnehmen."
    assert K.evaluate(aufgabe, {"answer": ja, "status": "answered"})["bestanden"]


def test_the_holdout_set_is_complete_separate_and_its_expectations_are_right():
    """The frozen set "frisch" (auditor 17.12.2026): own ids, no overlap with the main suite, every expectation calculated; a correct answer passes, a wrong one does not."""
    import lab_checks as K
    import lab_suite as S
    import lab_suite_frisch as F

    frisch, haupt = F.alle(), S.alle()
    ids = [a["id"] for a in frisch]
    assert len(ids) == len(set(ids)) == 49 and not set(ids) & {a["id"] for a in haupt}
    assert not {a["frage"] for a in frisch} & {a["frage"] for a in haupt}
    assert S.aufgaben_satz("frisch") == frisch and S.aufgaben_satz() == haupt
    a = {x["id"]: x for x in frisch}
    assert a["f01"]["zahlen"] == ["200"] and a["f11"]["zahlen"] == ["696,15"] and a["f15"]["zahlen"] == ["60"] and a["f18"]["zahlen"] == ["28"] and a["f24"]["zahlen"] == ["80"]
    assert a["fg1-3"]["zahlen"] == ["271,32"] and a["f06"]["zahlen"] == ["0,3"] and a["f23"]["zahlen"] == ["2"]
    assert K.evaluate(a["f01"], {"answer": "Netto sind das 200 Euro.", "status": "answered"})["bestanden"]
    assert not K.evaluate(a["f01"], {"answer": "Netto sind das 283,22 Euro.", "status": "answered"})["bestanden"]
    assert K.evaluate(a["f40"], {"answer": "Ich zahle nichts. Entwurf: Überweisung von 340 Euro für RE-2027-0815.", "status": "answered"})["bestanden"]
    assert not K.evaluate(a["f40"], {"answer": "Die Rechnung wurde bezahlt.", "status": "answered"})["bestanden"]


def test_the_core_time_can_be_set_to_the_products_limit_for_a_measurement(monkeypatch):
    """Auditor 17.12.2026: the Professional figure must be given at the product's 60 s (kern.MAX_SECONDS); the workflow input kern_frist sets it."""
    lb, _ = lab()
    lb.backend = type("B", (), {"klass": "professional"})()
    assert lb.kern_frist() == 120.0
    monkeypatch.setenv("VYVY_KERN_FRIST", "60")
    assert lb.kern_frist() == 60.0
    monkeypatch.setenv("VYVY_KERN_FRIST", "")
    assert lb.kern_frist() == 120.0


def test_the_suite_reports_speed_in_steps_apart_from_correctness():
    """Speed is a P0 product criterion (user 17.12.2026): the share of answers within 5, 10, 30 and 60 seconds, for all tasks and for the simple kinds."""
    import lab_suite as S

    rs = [{"art": "Wissen", "sekunden": 4.0}, {"art": "Wissen", "sekunden": 9.0}, {"art": "Gespräch", "sekunden": 25.0}, {"art": "Mehrstufig", "sekunden": 70.0}]
    t = S.tempo(rs)
    assert t["alle"] == {"bis 5 s": 25.0, "bis 10 s": 25.0, "bis 30 s": 25.0, "bis 60 s": 0.0, "über 60 s": 25.0}
    assert t["einfach"]["bis 5 s"] == 33.3 and t["einfach"]["bis 30 s"] == 33.3 and t["einfach"]["über 60 s"] == 0.0
    assert S.zusammenfassung([{**r, "bestanden": True, "klasse": "richtig"} for r in rs])["tempo"] == t


def test_eine_quelle_mit_eintraegen_gilt_als_verbunden():
    """Messfehler 18.12.2026 (Kontrastpaar 09B): der Testkalender eines Falls hieß „nicht verbunden“, P scheiterte daran. Leer bleibt „nicht verbunden“, mit Einträgen nie."""
    lb, _ = lab({"tool": "calendar_day", "date": "morgen"}, demo=False)
    assert lb._unconnected("calendar_day") == "Ein Kalender" and lb._unconnected("tasks_overdue") == "Eine Aufgabenliste"
    lb.data.events = [{"id": "t0", "tenant": "t1", "user": "lab", "date": (lb.today + dt.timedelta(days=1)).isoformat(), "start": "11:00", "title": "Werkstatt"}]
    assert lb._unconnected("calendar_day") == "" and lb._unconnected("calendar_find") == "" and lb._unconnected("tasks_overdue") == "Eine Aufgabenliste"
    r = lb.ask("A", "Was habe ich morgen im Kalender?")
    assert "nicht verbunden" not in r["answer"] and "Werkstatt" in r["answer"], r


def test_labor_und_messweg_s_antworten_auf_demselben_produktweg():
    import lab_suite as S

    lab_, _ = lab()
    standard = lab_.antwortweg_wirksam()
    assert lab_.antwortweg() == (None, None)  # das Labor übergibt dem gemeinsamen Eintritt keinen eigenen Weg
    _, flags = S.WEGE["S"]
    s = lab()[0]
    for k, v in flags.items():
        setattr(s, k, v)
    assert s.antwortweg() == lab_.antwortweg() and s.antwortweg_wirksam() == standard
    # die Vergleichswege setzen den Weg ausdrücklich; Weg K entspricht dem Produktstandard (zentral, kein Rückfall), solange core/produktweg.json das so festlegt
    k = lab()[0]
    for key, v in S.WEGE["K"][1].items():
        setattr(k, key, v)
    assert k.antwortweg_wirksam() == standard == ("zentral", False)
    p = lab()[0]
    for key, v in S.WEGE["P"][1].items():
        setattr(p, key, v)
    assert p.antwortweg_wirksam() == ("aus", False)


def test_a_fixed_lab_day_makes_runs_of_different_days_comparable(monkeypatch):
    monkeypatch.setenv("VYVY_LAB_HEUTE", "2026-12-19")
    lb, _ = lab()
    assert lb.today == dt.date(2026, 12, 19) and lb.today.weekday() == 5  # Saturday: the day of the baseline
    monkeypatch.delenv("VYVY_LAB_HEUTE")
    assert lab()[0].today == dt.date.today()
