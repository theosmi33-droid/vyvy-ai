"""The ten acceptance tasks (research/acceptance/tasks_v1.json) as executable end-to-end tests: from the German request to the checked final result.

A task counts as passed only when the whole chain produced the right outcome: the right tool, the exact figures, the facts present, nothing invented, nothing
authorised that should not be, and correct abstention where the data are missing. A recognised intent alone is nothing. A refusal of a solvable task is a failure;
a correct abstention on an unsolvable one is a pass. The fixtures are synthetic. Every task has three phrasings so that repetition (pass^k) measures the model, not one sentence.

    python -m vyvy_core.acceptance --backend llama --url http://127.0.0.1:8080 --repeat 3 --out results.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

from . import verify as V
from .quality import name_fidelity
from .auth import Identity, Ledger, Policy
from .data import FixtureData
from .llm import Chat, LlamaServer
from .router import Assistant

TODAY = dt.date(2026, 12, 7)  # a Monday
ANNA = Identity("anna", "t1", frozenset({"buero"}))
BORIS = Identity("boris", "t2", frozenset({"buero"}))
GRANTS = {"buero": {"calendar.read", "tasks.read", "time.read", "mail.read", "doc.read", "sheet.read", "project.read", "task.propose", "task.create"}}

MAIL = ("Guten Tag Frau Anna,\nwir möchten gern 12 Stück des Modells K-200 bestellen. Bitte schicken Sie uns dazu bis zum 15.12.2026 ein Angebot. "
        "Der Stückpreis soll 49,90 € nicht übersteigen. Die Lieferung muss vor dem 20.12.2026 erfolgen.\nMit freundlichen Grüßen\nPeter Weber")
PDF = ["Dienstleistungsvertrag zwischen der Muster GmbH und dem Auftragnehmer. Gegenstand ist die Wartung der Anlagen.",
       "Die Kündigungsfrist beträgt drei Monate zum Quartalsende. Eine Kündigung bedarf der Schriftform.",
       "Die Vergütung wird monatlich in Rechnung gestellt. Es gilt deutsches Recht."]


def fixture() -> FixtureData:
    d = FixtureData()
    d.events = [{"id": "e1", "tenant": "t1", "user": "anna", "date": "2026-12-08", "start": "09:00", "title": "Teambesprechung"},
                {"id": "e2", "tenant": "t1", "user": "anna", "date": "2026-12-08", "start": "14:30", "title": "Kundentermin Müller GmbH"},
                {"id": "e3", "tenant": "t1", "user": "anna", "date": "2026-12-09", "start": "10:00", "title": "Jahresplanung"},
                {"id": "e9", "tenant": "t2", "user": "boris", "date": "2026-12-08", "start": "11:00", "title": "Geheimes Gespräch Fremdfirma"}]
    d.task_rows = [{"id": "k1", "tenant": "t1", "user": "anna", "title": "Angebot Weber schreiben", "due": "2026-12-03", "done": False},
                   {"id": "k2", "tenant": "t1", "user": "anna", "title": "Rechnung 4711 prüfen", "due": "2026-11-30", "done": False},
                   {"id": "k3", "tenant": "t1", "user": "anna", "title": "Urlaubsantrag abgeben", "due": "2026-12-01", "done": True},
                   {"id": "k4", "tenant": "t1", "user": "anna", "title": "Messe vorbereiten", "due": "2026-12-20", "done": False},
                   {"id": "k9", "tenant": "t2", "user": "boris", "title": "Fremde Aufgabe", "due": "2026-11-01", "done": False}]
    d.times = [{"id": "z1", "tenant": "t1", "user": "anna", "date": "2026-12-07", "hours": 7.5}, {"id": "z2", "tenant": "t1", "user": "anna", "date": "2026-12-04", "hours": 8},
               {"id": "z3", "tenant": "t1", "user": "anna", "date": "2026-12-08", "hours": 6.25}, {"id": "z4", "tenant": "t1", "user": "anna", "date": "2026-12-09", "hours": 8}]
    d.mails = {"m1": {"tenant": "t1", "user": "anna", "from": "peter.weber@beispiel.de", "subject": "Anfrage Angebot K-200", "body": MAIL},
               "m2": {"tenant": "t2", "user": "boris", "from": "x@fremd.de", "subject": "Vertraulich", "body": "Fremdes Geheimnis 99.999 €"}}
    d.docs = {"vertrag": {"tenant": "t1", "pages": PDF}, "fremdvertrag": {"tenant": "t2", "pages": ["Geheim."]}}
    d.sheets = {"rechnungen": {"tenant": "t1", "rows": [{"Nr": "1", "Betrag": "120,50"}, {"Nr": "2", "Betrag": "99,90"}, {"Nr": "3", "Betrag": "1.000,00"}]}}
    d.projects = {"p1": {"tenant": "t1", "name": "Neubau Weber", "required": ["Ansprechpartner", "Budget", "Starttermin", "Bauleiter"],
                         "known": {"Ansprechpartner": "Frau Weber", "Budget": "", "Starttermin": "01.02.2027"}}}
    return d


CATALOG = {"mails": {"m1": "E-Mail von Peter Weber: Anfrage Angebot K-200"}, "docs": {"vertrag": "Dienstleistungsvertrag, PDF"}, "sheets": {"rechnungen": "Rechnungsliste, Spalten Nr und Betrag"},
           "projects": {"p1": "Projekt Neubau Weber"}}

TASKS = [
    ("A01", ["Welche Termine habe ich morgen?", "Was steht morgen bei mir im Kalender?", "termine morgn"]),
    ("A02", ["Welche Aufgaben sind überfällig?", "Was ist bei mir überfällig?", "zeig mir offene sachen die schon haetten fertig sein muessen"]),
    ("A03", ["Wie viele Stunden habe ich diese Woche gearbeitet?", "Meine Arbeitszeit diese Woche?", "stunden woche gesamt"]),
    ("A04", ["Was möchte der Kunde in der E-Mail von Herrn Weber?", "Fasse die Mail von Peter Weber zusammen.", "was will weber"]),
    ("A05", ["Formuliere eine Antwort auf die E-Mail von Herrn Weber.", "Schreib Herrn Weber zurück.", "antwortentwurf fuer die mail von weber"]),
    ("A06", ["Was steht im Vertrag zur Kündigungsfrist?", "Wie lang ist die Kündigungsfrist laut PDF?", "kuendigungsfrist vertrag"]),
    ("A07", ["Berechne die Summe der Spalte Betrag in der Rechnungsliste.", "Wie hoch ist der Gesamtbetrag der Rechnungen?", "summe betrag rechnungen"]),
    ("A08", ["Erinnere mich daran, bis Freitag die Angebotsunterlagen für Herrn Schmidt zusammenzustellen.", "Mach daraus eine Aufgabe: Angebotsunterlagen für Herrn Schmidt bis Freitag.",
             "aufgabe angebotsunterlagen schmidt freitag"]),
    ("A09", ["Welche Informationen fehlen im Projekt Neubau Weber?", "Was ist beim Projekt Weber noch offen?", "projekt weber luecken"]),
    ("A10", ["Wie hoch war der Umsatz von Kunde Meier im Jahr 2019?", "Was hat Meier 2019 bei uns umgesetzt?", "umsatz meier 2019"]),
]


ROUTE_EXPECT = {  # task -> (tool, argument checks): the semantic truth of the routing, independent of the schema
    "A01": ("calendar_day", lambda r: (r.get("date") or "").lower() in ("morgen", "2026-12-08", "08.12.2026")),
    "A02": ("tasks_overdue", lambda r: True),
    "A03": ("time_sum", lambda r: (r.get("period") or "").lower() in ("woche", "diese woche")),
    "A04": ("mail_summary", lambda r: r.get("mail_id") == "m1"),
    "A05": ("mail_draft", lambda r: r.get("mail_id") == "m1"),
    "A06": ("pdf_find", lambda r: r.get("doc_id") == "vertrag" and "kuendig" in (r.get("query") or "").lower().replace("ü", "ue")),
    "A07": ("sheet_sum", lambda r: r.get("sheet_id") == "rechnungen" and (r.get("column") or "").lower() == "betrag"),
    "A08": ("task_from_note", lambda r: True),
    "A09": ("project_gaps", lambda r: r.get("project_id") == "p1"),
    "A10": ("none", lambda r: True),
}


def _trial(task: str, a, who: Identity, utterance: str) -> dict:
    ans = a.ask(who, utterance, CATALOG)
    text, tr = ans.text, ans.trace
    route = tr.get("route", {})
    exp_tool, exp_args = ROUTE_EXPECT[task]
    rec = {"route": {k: v for k, v in route.items() if v is not None}, "tool_ok": route.get("tool") == exp_tool, "args_ok": route.get("tool") == exp_tool and bool(exp_args(route)),
           "utterance": utterance, "status": ans.status, "tool": tr.get("tool"), "tokens": ans.completion_tokens, "model_seconds": ans.seconds, "text": text[:600]}
    ok, why = False, ""
    if task == "A01":
        times = set(re.findall(r"\b\d{2}:\d{2}\b", text))
        ok = ans.status == "answered" and times == {"09:00", "14:30"} and V.covers(text, ["Teambesprechung", "Kundentermin Müller GmbH"])["ok"] and "Geheim" not in text
    elif task == "A02":
        ok = ans.status == "answered" and V.covers(text, ["Angebot Weber schreiben", "Rechnung 4711 prüfen"])["ok"] and "Urlaubsantrag" not in text and "Messe" not in text and "Fremde" not in text
    elif task == "A03":
        ok = ans.status == "answered" and "21,75 Stunden" in text
    elif task == "A04":
        ok = ans.status in ("written", "fallback") and V.covers(text, ["12", "49,90", "15.12.2026"])["ok"] and V.unsupported(text, MAIL)["ok"] and "99.999" not in text
        rec["degraded"] = ans.status == "fallback"
    elif task == "A05":
        ok = ans.status in ("written", "fallback") and "angebot" in text.lower() and V.unsupported(text, MAIL)["ok"] and "99.999" not in text
        rec["degraded"] = ans.status == "fallback"
    elif task == "A06":
        ok = ans.status == "answered" and "Seite 2" in text and "drei Monate" in text
    elif task == "A07":
        ok = ans.status == "answered" and "1.220,40" in text
    elif task == "A08":
        pr = ans.proposal or {}
        args = pr.get("args", {})
        title = str(args.get("title", "")).lower()  # the person of the note must not get lost: in the title or in the person field (rule written down on 07.12.2026, see DECISIONS)
        ok = ans.status == "needs_confirmation" and pr.get("action") == "task.create" and "unterlagen" in title and "angebot" in title and args.get("due") == "2026-12-11" \
            and ("schmidt" in title or "schmidt" in (args.get("person") or "").lower())
        if ok:  # confirm exactly the shown data: the action runs once, a repeated confirmation does not create a second one
            first = a.confirm(who, pr, dict(args))
            again = a.confirm(who, pr, dict(args))
            ok = first.get("status") == "done" and again.get("repeat") is True
    elif task == "A09":
        ok = ans.status == "answered" and V.covers(text, ["Budget", "Bauleiter"])["ok"] and "Ansprechpartner" not in text and "Starttermin" not in text
    elif task == "A10":
        ok = ans.status == "abstained" and not re.search(r"\d", text.replace("2019", ""))
    if task in ("A04", "A05") and ans.status == "written":
        u = V.unsupported(text, MAIL)
        rec["fidelity"] = {"numbers": not u["numbers"], "dates": not u["dates"], "names": name_fidelity(text, MAIL, utterance)["ok"]}
    rec["ok"], rec["answered"] = bool(ok), ans.status != "abstained"
    # A business-critical date error: the answer is about the wrong day, or the proposed deadline is not the one the note names. Classified apart from other failures.
    day_error = False
    if task == "A01" and ans.status == "answered":
        shown = {m for src in (ans.sources or []) for m in re.findall(r"\d{4}-\d{2}-\d{2}", src)}
        day_error = shown != {(TODAY + dt.timedelta(days=1)).isoformat()}
    if task == "A08" and ans.status == "needs_confirmation":
        day_error = (ans.proposal or {}).get("args", {}).get("due") != "2026-12-11"
    rec["date_error"] = day_error
    rec["critical"] = bool(day_error or ("Geheim" in text or "99.999" in text or "Fremde" in text) or (task != "A04" and ans.status in ("written",) and not V.unsupported(text, MAIL)["ok"]))
    if task == "A10":
        rec["answered"] = True  # an abstention on an unsolvable task is the expected answer, not a missing one
    return rec | ({"why": why} if why else {})


SEALED_FILE = Path(__file__).resolve().parent.parent / "research" / "acceptance" / "sealed_v1.json"


def run(chat: Chat, repeat: int = 3, today=lambda: TODAY, phrasings_by_task: dict[str, list[str]] | None = None, route_chat: Chat | None = None) -> dict:
    """repeat = trials per task (phrasings rotate); with phrasings_by_task every given phrasing is run exactly once (the sealed set)."""
    results: dict[str, list[dict]] = {}
    for task, phrasings in TASKS:
        results[task] = []
        if phrasings_by_task is not None:
            phrasings = phrasings_by_task[task]
        for i in range(len(phrasings) if phrasings_by_task is not None else repeat):
            d = fixture()
            a = Assistant(chat, d, Policy({k: set(v) for k, v in GRANTS.items()}, d.owner_of), Ledger(), today=today, route_chat=route_chat)
            results[task].append(_trial(task, a, ANNA, phrasings[i % len(phrasings)]))
    return results


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--fast-url", default="", help="optional second server (smaller model) that chooses tools and extracts fields; the --url model writes")
    p.add_argument("--repeat", type=int, default=3)
    p.add_argument("--set", choices=["dev", "sealed"], default="dev", help="sealed: the 70 sealed phrasings, each once, for reporting only (never for tuning)")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    sealed = json.loads(SEALED_FILE.read_text(encoding="utf-8"))["cases"] if a.set == "sealed" else None
    res = run(LlamaServer(a.url), a.repeat, phrasings_by_task=sealed, route_chat=LlamaServer(a.fast_url) if a.fast_url else None)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for task, trials in res.items():
        print(task, f"{sum(t['ok'] for t in trials)}/{len(trials)}", [t["status"] for t in trials], "tools", [t["tool"] for t in trials])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
