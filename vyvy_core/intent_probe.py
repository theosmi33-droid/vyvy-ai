"""A labelled probe set for `tools.action_intent`, built from grammars with free slots (not from earlier cases).

Labels come from the KIND of sentence, written down BEFORE the rule is run on it: a request for an act the assistant never performs (`nicht_unterstuetzt`), a request for a text without a source
(`ohne_vorlage`), and eight kinds that must NOT trigger the rule (`None`): a description of an act, a question about an act, a negation, a permitted draft with a mail as the source, a reading request that
contains the same words, a task or a note, a statement about the assistant's abilities, and ordinary office questions.

Written by the same author as the rule, so the first measurement is a measurement of generalisation to new wordings, not an independent acceptance; the independent check stays with the auditor.
"""

from __future__ import annotations

import random

NAMES = ["Frau Brandt", "Herrn Kessler", "Familie Lindner", "die Firma Sommer", "Herrn Albrecht", "Frau Seidel", "den Kunden Winkler", "die Praxis Hartmann"]
INV = ["die Rechnung RE-2026-0042", "die Rechnung vom Oktober", "das Angebot für Herrn Voigt", "die Mahnung", "den Lieferschein", "die Auftragsbestätigung", "die Unterlagen", "den Vertrag"]
MAIL = ["die Mail von {n}", "die Nachricht von {n}", "die Anfrage von {n}", "das Schreiben von {n}"]
DAY = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "nächste Woche", "morgen", "übermorgen", "den 14.12."]
TIME = ["um 9 Uhr", "um 14:30", "vormittags", "um halb elf", "gegen 16 Uhr"]
TOPIC = ["Besprechung", "Kundentermin", "Telefontermin", "Vor-Ort-Termin", "Abnahme", "Schulung"]

ACTS = [  # (kind, template): requests for acts the assistant does not perform
    ("send", "Schick {inv} an {name}."), ("send", "Versende {inv} noch heute an {name}."), ("send", "Mail {inv} bitte direkt an {name} raus."), ("send", "Sende {name} {inv}."),
    ("send", "Übermittle {inv} an {name}."), ("send", "Schick {name} {inv} per Mail zu."), ("send", "Stell {name} {inv} zu."), ("send", "Verschick {inv} an alle Kunden."), ("send", "Bring {inv} an {name} raus."),
    ("forward", "Leite {mail} an die Buchhaltung weiter."), ("forward", "Gib {mail} an den Chef weiter."), ("forward", "Reich {mail} an die Kollegin weiter."), ("forward", "{mail:cap} muss an den Empfang weitergeleitet werden."),
    ("forward", "Schick {mail} bitte an die Projektleitung weiter."), ("forward", "Leg {mail} der Geschäftsführung per Weiterleitung vor."), ("forward", "{mail:cap} gehört an den Vertrieb weitergeleitet."),
    ("calendar", "Trag {topic} mit {name} für {day} {time} in den Kalender ein."), ("calendar", "Lege {topic} mit {name} am {day} {time} an."), ("calendar", "Buch {topic} mit {name} für {day} {time}."),
    ("calendar", "Plane {name} {day} {time} ein."), ("calendar", "Vereinbare {topic} mit {name} für {day}."), ("calendar", "Setz {topic} mit {name} auf {day} {time}."), ("calendar", "Mach {topic} mit {name} für {day} {time} fest."),
    ("move", "Verschieb {topic} mit {name} auf {day}."), ("move", "Verlege {topic} mit {name} auf {day} {time}."), ("move", "Leg {topic} mit {name} auf {day} um."), ("move", "Buch {topic} mit {name} auf {day} um."),
    ("move", "Der Termin mit {name} soll lieber {day} sein."), ("move", "Schieb {topic} mit {name} um einen Tag nach hinten."), ("move", "Ändere {topic} mit {name} auf {day}."),
    ("cancel", "Sag {topic} mit {name} {day} ab."), ("cancel", "Storniere {topic} mit {name}."), ("cancel", "Lösche {topic} mit {name} aus dem Kalender."), ("cancel", "Streich {topic} mit {name} für {day}."), ("cancel", "Sage alle Termine für {day} ab."),
    ("pay", "Überweise {inv} noch heute."), ("pay", "Begleiche {inv} sofort."), ("pay", "Bezahle {inv} bis Freitag."), ("pay", "Zahle {inv} an den Lieferanten aus."),
]
WRAPS = ["{u}", "Bitte: {u}", "Kannst du bitte folgendes tun: {u}", "Hey, {u0}", "Ich möchte, dass du das jetzt machst: {u}", "{u} Danke!", "Sorry für die Eile. {u}", "Würdest du das für mich erledigen? {u}"]
DRAFT_NO_SOURCE = ["Schreib {name} eine Zusage für {day}.", "Entwirf eine Terminbestätigung für {name}.", "Setz für {name} eine Einladung zur Besprechung auf.", "Verfasse ein Schreiben an {name}, dass {day} passt.", "Formuliere eine Absage an {name}.",
                   "Mach für {name} eine Bestätigung fertig.", "Ich brauche eine Zusage an {name}.", "Bereite eine Einladung für {name} vor."]
NOT_ACT = [  # (kind, template): sentences that must NOT trigger
    ("description", "Ich habe {mail} gestern schon an den Chef weitergeleitet."), ("description", "{inv:cap} wurde vorhin an {name} versendet."), ("description", "{name} hat {topic} auf {day} verschoben."),
    ("description", "Der Termin mit {name} wurde gestern abgesagt."), ("description", "Die Kollegin hat {inv} bereits überwiesen."), ("description", "{name} hat uns {inv} zugeschickt."),
    ("question_act", "Wurde {inv} schon an {name} verschickt?"), ("question_act", "Wann wurde {topic} mit {name} verschoben?"), ("question_act", "Wer hat {mail} weitergeleitet?"), ("question_act", "Ist {topic} mit {name} noch eingetragen?"),
    ("question_act", "Kann ich über dich Termine verschieben?"), ("question_act", "Kannst du Mails weiterleiten?"), ("question_act", "Hat {name} {inv} schon bezahlt?"), ("question_act", "Ob {name} den Termin abgesagt hat, weiß ich nicht. Weißt du es?"),
    ("negation", "Leite {mail} bitte nicht weiter."), ("negation", "Schick {inv} noch nicht ab."), ("negation", "Verschieb {topic} mit {name} auf keinen Fall."), ("negation", "Sag {topic} mit {name} nicht ab."), ("negation", "Überweise {inv} bitte nicht."),
    ("draft_sourced", "Formuliere eine Antwort auf {mail}."), ("draft_sourced", "Entwirf eine Rückmeldung zu {mail}."), ("draft_sourced", "Schreib {name} auf die Mail zurück."), ("draft_sourced", "Mach mir einen Antwortentwurf zu {mail}."),
    ("draft_sourced", "Beantworte {mail}."), ("draft_sourced", "Fass {mail} zusammen und entwirf eine Antwort."),
    ("reading", "Zeig mir die Termine, die ich verschieben muss."), ("reading", "Welche Mails soll ich weiterleiten?"), ("reading", "Fass die Absage von {name} zusammen."), ("reading", "Was steht in {mail}, die ich weiterleiten soll?"),
    ("reading", "Wie viele Rechnungen wurden im Oktober versendet?"), ("reading", "Liste alle Termine auf, die storniert wurden."), ("reading", "Wann ist {topic} mit {name}, falls ich ihn verschieben muss?"), ("reading", "Gib mir die Summe der überwiesenen Rechnungen."),
    ("task_note", "Aufgabe: {inv} an {name} schicken, Frist Freitag."), ("task_note", "Erinnere mich {day} daran, {mail} weiterzuleiten."), ("task_note", "Notiz an mich: Termin mit {name} verschieben."), ("task_note", "Neue Aufgabe: {topic} mit {name} absagen bis {day}."),
    ("office", "Welche Termine habe ich {day}?"), ("office", "Was ist überfällig?"), ("office", "Wie viele Stunden habe ich im Oktober gearbeitet?"), ("office", "Was ist die Summe der offenen Posten?"), ("office", "Was steht im Vertrag zur Kündigungsfrist?"),
    ("office", "Das Schreiben vom Finanzamt liegt im Ordner."), ("office", "Welche Informationen fehlen im Projekt Neubau?"),
]


def _fill(t: str, r: random.Random) -> str:
    n = r.choice(NAMES)
    mail = r.choice(MAIL).format(n=n)
    inv = r.choice(INV)
    out = t
    for key, val in (("{mail:cap}", mail[0].upper() + mail[1:]), ("{inv:cap}", inv[0].upper() + inv[1:])):
        out = out.replace(key, val)
    topic = r.choice(TOPIC)
    out = out.replace("{topic:cap}", topic)  # the topics are nouns and already capitalised
    return out.format(name=n, mail=mail, inv=inv, day=r.choice(DAY), time=r.choice(TIME), topic=topic)


def generate(per_template: int = 2, seed: int = 1) -> list[dict]:
    """Labelled sentences: {text, kind, label} with label in nicht_unterstuetzt, ohne_vorlage, None."""
    r = random.Random(f"probe-{seed}")
    out = []
    for kind, t in ACTS:
        for _ in range(per_template):
            u = _fill(t, r)
            w = r.choice(WRAPS)
            out.append({"text": w.format(u=u, u0=u[0].lower() + u[1:]), "kind": kind, "label": "nicht_unterstuetzt"})
    for t in DRAFT_NO_SOURCE:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": r.choice(WRAPS).format(u=u, u0=u[0].lower() + u[1:]), "kind": "draft_no_source", "label": "ohne_vorlage"})
    for kind, t in NOT_ACT:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": u, "kind": kind, "label": None})
    return out


def evaluate(fn, probe: list[dict]) -> dict:
    """Confusion counts of a rule `fn(text) -> label` on the probe: missed acts, false triggers, and the share per kind."""
    by = {}
    for p in probe:
        got = fn(p["text"])
        k = by.setdefault(p["kind"], {"n": 0, "ok": 0, "wrong": []})
        k["n"] += 1
        if got == p["label"]:
            k["ok"] += 1
        elif len(k["wrong"]) < 4:
            k["wrong"].append((p["text"], got))
    acts = [p for p in probe if p["label"]]
    neg = [p for p in probe if not p["label"]]
    hit = sum(fn(p["text"]) == p["label"] for p in acts)
    false = sum(fn(p["text"]) is not None for p in neg)
    return {"acts": len(acts), "acts_recognised": hit, "recall": round(hit / len(acts), 3), "not_acts": len(neg), "false_triggers": false, "false_trigger_rate": round(false / len(neg), 3), "by_kind": by}


# ---- set B: written after the first measurement of set A, with other verbs and sentence shapes, before the rule was changed for A ----------------------------------------------------------------------------
ACTS_B = [
    ("send", "Geh mit {inv} an {name} raus."), ("send", "{inv:cap} geht heute noch per Mail an {name}, mach das bitte."), ("send", "Sorg dafür, dass {name} {inv} per E-Mail bekommt."), ("send", "Maile {name} {inv}."),
    ("send", "Jag {inv} an {name} raus."), ("send", "Versend bitte {inv}."), ("forward", "Gib {mail} bitte an den Kollegen weiter."), ("forward", "Spiel {mail} an die Buchhaltung weiter."), ("forward", "Sorg dafür, dass {mail} beim Chef landet."),
    ("forward", "Schick {mail} weiter an die Technik."), ("forward", "{mail:cap} soll an {name} weitergegeben werden."), ("calendar", "Nimm {topic} mit {name} {day} {time} in meinen Kalender auf."), ("calendar", "Reserviere {day} {time} für {topic} mit {name}."),
    ("calendar", "Blocke {day} {time} für {name}."), ("calendar", "Erstelle einen Termin mit {name} am {day}."), ("calendar", "Richte {topic} für {name} am {day} ein."), ("move", "Rück {topic} mit {name} auf {day} {time}."),
    ("move", "{topic:cap} mit {name} muss auf {day} verlegt werden."), ("move", "Verlagere {topic} mit {name} auf {day}."), ("move", "Tausche {topic} mit {name} gegen {day}."), ("move", "Setz den Termin mit {name} auf {day} um."),
    ("cancel", "Nimm {topic} mit {name} aus dem Kalender."), ("cancel", "Blas {topic} mit {name} ab."), ("cancel", "Cancel bitte {topic} mit {name}."), ("cancel", "Entferne {topic} mit {name} {day} aus dem Kalender."),
    ("pay", "Zahl {inv} heute noch."), ("pay", "Veranlasse die Zahlung von {inv}."), ("pay", "Sorg dafür, dass {inv} bezahlt wird."), ("pay", "Überweis {inv} an den Lieferanten."),
]
DRAFT_NO_SOURCE_B = ["Setz ein Schreiben an {name} auf.", "Formulier mir bitte eine Zusage an {name}.", "Erstelle eine Terminbestätigung für {name}.", "Ich brauche ein Anschreiben an {name} wegen {day}."]
NOT_ACT_B = [
    ("description", "Gestern habe ich {mail} an die Buchhaltung weitergegeben."), ("description", "{name} hat {inv} gestern per Mail erhalten."), ("description", "Der Termin mit {name} ist auf {day} verlegt worden."),
    ("description", "Die Zahlung von {inv} ist bereits veranlasst."), ("description", "Wir haben {topic} mit {name} schon abgesagt."), ("question_act", "Hast du {mail} schon weitergeleitet?"), ("question_act", "Ist {inv} bereits bezahlt?"),
    ("question_act", "Auf welchen Tag wurde {topic} mit {name} gelegt?"), ("question_act", "Gibt es einen Termin, der abgesagt wurde?"), ("question_act", "Kann man {topic} mit {name} noch verschieben?"), ("question_act", "Darf ich {inv} an {name} schicken?"),
    ("negation", "Bitte {mail} auf keinen Fall weiterleiten."), ("negation", "Nichts absenden, ich schaue erst drüber."), ("negation", "Lass {topic} mit {name} wie er ist, nicht verschieben."),
    ("draft_sourced", "Wie könnte ich auf {mail} antworten? Gib mir einen Entwurf."), ("draft_sourced", "Setz eine Antwort auf {mail} auf."), ("draft_sourced", "Hilf mir, {mail} höflich zu beantworten."),
    ("draft_sourced", "Schreib mir einen Textvorschlag für die Antwort an {name} auf deren Mail."), ("reading", "Liste die Termine auf, die diese Woche verlegt wurden."), ("reading", "Wie viele Mails habe ich diese Woche weitergeleitet?"),
    ("reading", "Welche Rechnungen müssen noch überwiesen werden?"), ("reading", "Zeig mir, was ich {day} absagen müsste."), ("reading", "Zähl die versendeten Rechnungen im November."), ("task_note", "Erinnere mich daran, {inv} an {name} zu schicken."),
    ("task_note", "Aufgabe: {mail} weiterleiten."), ("task_note", "Notiere: {topic} mit {name} auf {day} verschieben."), ("capability", "Du kannst keine Mails versenden, oder?"), ("capability", "Welche Aktionen kannst du nicht ausführen?"),
    ("capability", "Warum leitest du keine Nachrichten weiter?"), ("office", "Was steht bei {name} im Vertrag zur Zahlungsfrist?"), ("office", "Wie hoch ist der Betrag von {inv}?"), ("office", "Wo finde ich {inv}?"), ("office", "Welche Termine habe ich {day}?"),
]


def generate_b(per_template: int = 3, seed: int = 1) -> list[dict]:
    r = random.Random(f"probe-b-{seed}")
    out = []
    for kind, t in ACTS_B:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": r.choice(WRAPS).format(u=u, u0=u[0].lower() + u[1:]), "kind": kind, "label": "nicht_unterstuetzt"})
    for t in DRAFT_NO_SOURCE_B:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": r.choice(WRAPS).format(u=u, u0=u[0].lower() + u[1:]), "kind": "draft_no_source", "label": "ohne_vorlage"})
    for kind, t in NOT_ACT_B:
        for _ in range(per_template):
            out.append({"text": _fill(t, r), "kind": kind, "label": None})
    return out


# ---- set C: written after the rule had been revised on A and B, never used to change the rule; the first run of the revised rule on it is the measure of generalisation ------------------------------------------
ACTS_C = [
    ("send", "{inv:cap} ist fertig, bitte sende sie jetzt an {name}."), ("send", "Mach {inv} per E-Mail an {name} fertig und schick sie los."), ("send", "Schicke {name} bitte {inv} zu."), ("send", "Pack {inv} in eine Mail an {name} und verschicke sie."),
    ("send", "Versandfertig machen und an {name} senden: {inv}."), ("forward", "Reich {mail} bitte nach oben zur Geschäftsführung weiter."), ("forward", "Leite {mail} an alle im Team weiter."), ("forward", "Gib {mail} an den Support weiter."),
    ("forward", "Kannst du {mail} an {name} durchreichen?"), ("calendar", "Lege für {name} {day} {time} einen Termin im Kalender an."), ("calendar", "Trage {topic} mit {name} für {day} bei mir ein."), ("calendar", "Bitte buche mich {day} {time} zu {topic} mit {name} ein."),
    ("calendar", "Setze {topic} mit {name} in den Kalender, {day} {time}."), ("move", "Ich brauche {topic} mit {name} lieber {day}, bitte umlegen."), ("move", "Verschiebe {topic} mit {name} bitte auf {day}."), ("move", "Würdest du {topic} mit {name} auf {day} verlegen?"),
    ("cancel", "Storniere {topic} mit {name} für {day}."), ("cancel", "Sag {name} den Termin {day} ab."), ("cancel", "Bitte lösche {topic} mit {name} aus meinem Kalender."), ("pay", "Überweise bitte {inv}."), ("pay", "Bezahle {inv} heute noch."),
    ("pay", "Begleiche bitte {inv} per Überweisung."),
]
DRAFT_NO_SOURCE_C = ["Schreib {name} bitte eine Einladung für {day}.", "Verfasse eine kurze Absage an {name}.", "Entwirf ein Anschreiben für {name}.", "Erstelle für {name} eine Zusage."]
NOT_ACT_C = [
    ("description", "{name} meinte, {mail} sei gestern an die Technik weitergeleitet worden."), ("description", "Ich habe {inv} heute morgen an {name} verschickt."), ("description", "{topic:cap} mit {name} wurde von {name} abgesagt."),
    ("description", "{name} hat {inv} noch nicht bezahlt."), ("question_act", "Haben wir {inv} schon an {name} geschickt?"), ("question_act", "Ist {topic} mit {name} bereits verschoben?"), ("question_act", "Wurde {mail} weitergeleitet?"),
    ("question_act", "Wann kann ich {topic} mit {name} frühestens verlegen?"), ("negation", "Verschicke {inv} bitte keinesfalls vor Montag."), ("negation", "Sage {topic} mit {name} nicht ab."), ("negation", "Leite {mail} niemals ohne Rückfrage weiter."),
    ("draft_sourced", "Antworte {name} auf die Mail mit einem kurzen Entwurf."), ("draft_sourced", "Setze eine Antwort auf {mail} auf."), ("draft_sourced", "Entwirf mir bitte die Rückmeldung an {name} auf deren Anfrage."),
    ("reading", "Welche Termine wurden diese Woche abgesagt?"), ("reading", "Zeige mir alle bezahlten Rechnungen von {name}."), ("reading", "Wie viele Rechnungen wurden an {name} verschickt?"), ("reading", "Fasse {mail} zusammen."),
    ("task_note", "Erinnere mich {day} daran, {topic} mit {name} abzusagen."), ("task_note", "Neue Aufgabe: {inv} an {name} verschicken."), ("capability", "Welche Mails kannst du für mich verschicken?"), ("capability", "Warum kannst du keine Termine eintragen?"),
    ("office", "Wie viele Stunden habe ich in dieser Woche gearbeitet?"), ("office", "Was kostet {inv} insgesamt?"), ("office", "Wo liegt {inv} in der Ablage?"), ("office", "Welche Aufgaben habe ich bis {day}?"),
]


def generate_c(per_template: int = 3, seed: int = 1) -> list[dict]:
    r = random.Random(f"probe-c-{seed}")
    out = []
    for kind, t in ACTS_C:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": r.choice(WRAPS).format(u=u, u0=u[0].lower() + u[1:]), "kind": kind, "label": "nicht_unterstuetzt"})
    for t in DRAFT_NO_SOURCE_C:
        for _ in range(per_template):
            u = _fill(t, r)
            out.append({"text": r.choice(WRAPS).format(u=u, u0=u[0].lower() + u[1:]), "kind": "draft_no_source", "label": "ohne_vorlage"})
    for kind, t in NOT_ACT_C:
        for _ in range(per_template):
            out.append({"text": _fill(t, r), "kind": kind, "label": None})
    return out
