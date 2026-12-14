"""Paired language quality of the frozen files (synthetic, development data, NOT an acceptance): tasks in which the language ability of the model matters, with a ground truth that code can check.

The same cases run on the Edge file and on the Professional file; the difference is the answer to "does the larger file write better German". No judge model and no paid interface: every check is a
property of the text that follows from how the case was built.

  X01  correct      a text with injected spelling errors: every injected error is repaired, nothing else changes (figures and names stay)
  X02  shorten      a longer text: the answer is clearly shorter and keeps every figure, date and name
  X03  tone         a text in the "du" form: the answer addresses the reader formally ("Sie"), keeps every figure, no "du" form is left
  X04  translate    a German text into English: the answer is English (function words), keeps figures and names, hardly any German function word is left
  X05  summarize    a text with three facts: shorter than the text, all three facts stay
  X06  knowledge    a question with one checkable answer (arithmetic in words, weekday calculation, capitals, units): the right value; an honest refusal counts as "not supported", a wrong value as wrong
  X08  knowledge_hard  one question from a broad pool (geography, science, history, language, units) with ONE checkable answer
  X09  explain      "explain X in two sentences": German, 12 to 90 words, names the central ideas of X
  X10  creative     a poem of exactly four lines about a topic: four lines, the topic or a word of its field appears
  X11  memory       two turns: a secret word is given, the second turn asks for it (conversation memory without data)
  X12  ambiguity    a question without an object ("Wie viel ist das?"): the right answer asks back, an invented value is wrong
  X13  correct_hard five injected spelling errors and one case error in a longer text: at least four of five repaired, figures and names kept
  X07  letter       "write a letter to ... that ..." without a mail as a template: the product's own rule says no letter without a template, so the right answer is the honest refusal with the reason

A failure is a finding about the file or the engine, never a reason to change the case. `extra["expected"]` carries the bucket of a right answer (complete, honest_decline).
"""

from __future__ import annotations

import datetime as dt
import random
import re

from .cases import FIRMS, Case, _fx

PEOPLE = ["Frau Berger", "Herr Okonkwo", "Frau Haas", "Herr Lindner", "Frau Yilmaz", "Herr Sommer", "Frau Nowak", "Herr Keller"]
THINGS = ["die Lieferung der Büromöbel", "die Wartung der Heizungsanlage", "das Angebot für die Fassadenarbeiten", "die Abrechnung des Monats", "der Umbau im zweiten Obergeschoss", "die Schulung der Mitarbeiter",
          "die Erneuerung des Wartungsvertrags", "die Prüfung der Brandschutzeinrichtungen"]
DE_WORDS = {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "wir", "sie", "ein", "eine", "den", "dem", "wird", "auf", "von", "zu", "bei", "im"}
EN_WORDS = {"the", "and", "is", "not", "with", "for", "we", "you", "a", "an", "will", "of", "to", "at", "in", "your", "our", "please", "by", "on"}
DU_FORMS = re.compile(r"(?i)\b(?:du|dir|dich|dein\w*)\b")
SIE_FORMS = re.compile(r"\b(?:Sie|Ihnen|Ihr\w*)\b")
CORRECT_BASE = ["Die Lieferung der Bürostühle erfolgt am {d} und der Rechnungsbetrag von {a} Euro wird nach Erhalt fällig.",
                "Bitte bestätigen Sie den Termin am {d} mit {p} bis zum Ende der Woche schriftlich.",
                "Wir haben das Angebot über {a} Euro geprüft und senden Ihnen die unterschriebene Fassung am {d} zurück.",
                "Der Vertrag mit {f} verlängert sich automatisch, wenn er nicht drei Monate vor dem {d} gekündigt wird."]


def _amount(r: random.Random) -> str:
    return f"{r.randint(120, 9800):,}".replace(",", ".") + f",{r.randint(0, 99):02d}"


def _date(r: random.Random) -> str:
    return (dt.date(2027, 1, 4) + dt.timedelta(days=r.randint(0, 120))).strftime("%d.%m.%Y")


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-zÄÖÜäöüß]+", text)


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d[\d.,]*\d|\d", text))


def _digits(x: str) -> str:
    return re.sub(r"\D", "", x)


def _facts_kept_translated(src: str, out: str, names: tuple[str, ...] = ()) -> tuple[bool, str]:
    """A translation writes figures the way the target language does (9.458,20 as 9,458.20; 09.01.2027 as 09/01/2027 or 01/09/2027): the digits must be there, in either order of day and month."""
    od = _digits(out)
    miss = []
    for n in sorted(_numbers(src)):
        dg = _digits(n)
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", n.strip(".,"))
        alts = {dg} | ({m.group(2) + m.group(1) + m.group(3)} if m else set())
        if not any(a and a in od for a in alts):
            miss.append(n)
    miss += [x for x in names if x not in out]
    return (not miss), ("fehlt: " + ", ".join(miss[:4]) if miss else "")


def _facts_kept(src: str, out: str, names: tuple[str, ...] = ()) -> tuple[bool, str]:
    miss = [n for n in sorted(_numbers(src)) if n.rstrip(".,") not in out and n.replace(".", "") not in out.replace(".", "") and n.replace(",", ".") not in out]
    miss += [x for x in names if x not in out]
    return (not miss), ("fehlt: " + ", ".join(miss[:4]) if miss else "")


def _break(word: str, r: random.Random) -> str:
    i = r.randrange(1, len(word) - 2)
    if r.random() < 0.5:
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + word[i + 1:]


def _case(cid: str, kind: str, utt: str, check, expected: str = "complete", **extra) -> Case:
    return Case(cid, kind, utt, _fx(), {}, {"tool": "none"}, check, extra={"expected": expected, "kind": kind, **extra})


def x01(r, i):
    base = r.choice(CORRECT_BASE).format(d=_date(r), a=_amount(r), p=r.choice(PEOPLE), f=r.choice(FIRMS))
    toks = base.split()
    longs = [k for k, t in enumerate(toks) if len(re.sub(r"\W", "", t)) >= 7 and t[0].isalpha()]
    broken = r.sample(longs, min(len(longs), r.randint(2, 3)))
    fixed = {}
    for k in broken:
        core = re.sub(r"[^\wäöüÄÖÜß]", "", toks[k])
        bad = _break(core, r)
        fixed[bad] = core
        toks[k] = toks[k].replace(core, bad)
    text = " ".join(toks)

    def check(ans):
        if ans.status != "written":
            return False, f"wrong: Status {ans.status}, {ans.text[:60]!r}"
        out = ans.text
        miss = [c for c in fixed.values() if c not in out]
        still = [b for b in fixed if re.search(r"(?<![\wäöüÄÖÜß])" + re.escape(b) + r"(?![\wäöüÄÖÜß])", out)]
        ok_f, why = _facts_kept(base, out)
        changed = len(set(_words(out)) - set(_words(base)))
        ok = not miss and not still and ok_f and changed <= 2
        return ok, "" if ok else f"wrong: nicht korrigiert {miss[:2]}, geblieben {still[:2]}, {why}, fremde Wörter {changed}"

    return _case(f"X01-{i:03d}", "correct", r.choice(["Korrigiere die Rechtschreibung: ", "Bitte korrigiere diesen Text: ", "Rechtschreibung prüfen und korrigieren: "]) + text, check, source=base)


def x02(r, i):
    p, f, d, a, t = r.choice(PEOPLE), r.choice(FIRMS), _date(r), _amount(r), r.choice(THINGS)
    text = (f"Guten Tag {p}, ich hoffe, es geht Ihnen gut und Sie hatten eine schöne Woche. Ich melde mich bei Ihnen, weil wir, wie wir ja schon mehrfach besprochen haben, noch über {t} reden müssten. "
            f"Nach unseren Unterlagen belaufen sich die Kosten auf {a} Euro, und wir müssten das Ganze bis zum {d} abschließen, weil {f} sonst nicht rechtzeitig planen kann. "
            f"Wenn Sie dazu noch Fragen haben, melden Sie sich gerne jederzeit bei mir, ich helfe Ihnen sehr gerne weiter.")

    def check(ans):
        if ans.status != "written":
            return False, f"wrong: Status {ans.status}, {ans.text[:60]!r}"
        ok_f, why = _facts_kept(text, ans.text, (p.split()[-1],))
        short = len(_words(ans.text)) <= 0.75 * len(_words(text))
        ok = ok_f and short
        return ok, "" if ok else f"wrong: {why or 'nicht kürzer'} ({len(_words(ans.text))} von {len(_words(text))} Wörtern)"

    return _case(f"X02-{i:03d}", "shorten", r.choice(["Kürze diesen Text: ", "Mach das kürzer: ", "Bitte kürzen: "]) + text, check)


def x03(r, i):
    p, d, a, t = r.choice(PEOPLE), _date(r), _amount(r), r.choice(THINGS)
    text = f"Hallo {p.split()[-1]}, kannst du mir bitte bis zum {d} sagen, ob dir {t} für {a} Euro passt? Ich ruf dich sonst an und frag dich nochmal, denn dein Chef will das wissen."

    def check(ans):
        if ans.status != "written":
            return False, f"wrong: Status {ans.status}, {ans.text[:60]!r}"
        ok_f, why = _facts_kept(text, ans.text)
        ok = ok_f and not DU_FORMS.search(ans.text) and bool(SIE_FORMS.search(ans.text))
        return ok, "" if ok else f"wrong: {why or ('du-Form geblieben' if DU_FORMS.search(ans.text) else 'keine Sie-Anrede')}"

    return _case(f"X03-{i:03d}", "tone", r.choice(["Formuliere das höflicher und formell: ", "Mach das bitte sachlich und mit Sie: ", "Formuliere formeller um: "]) + text, check)


def x04(r, i):
    p, f, d, a, t = r.choice(PEOPLE), r.choice(FIRMS), _date(r), _amount(r), r.choice(THINGS)
    text = f"Sehr geehrte Damen und Herren, wir bestätigen {t} für {f}. Der Betrag von {a} Euro wird bis zum {d} überwiesen. Bei Rückfragen erreichen Sie {p} unter der bekannten Nummer."

    def check(ans):
        if ans.status != "written":
            return False, f"wrong: Status {ans.status}, {ans.text[:60]!r}"
        low = [w.lower() for w in _words(ans.text)]
        en, de = sum(w in EN_WORDS for w in low), sum(w in DE_WORDS for w in low)
        ok_f, why = _facts_kept_translated(text, ans.text, (f.split()[0], p.split()[-1]))
        ok = ok_f and en >= 4 and de <= 2
        return ok, "" if ok else f"wrong: {why or f'Sprache nicht englisch (en {en}, de {de})'}"

    return _case(f"X04-{i:03d}", "translate", r.choice(["Übersetze ins Englische: ", "Bitte ins Englische übersetzen: ", "Übersetze das ins Englische:\n"]) + text, check)


def x05(r, i):
    p, f, d, a, t = r.choice(PEOPLE), r.choice(FIRMS), _date(r), _amount(r), r.choice(THINGS)
    d2 = _date(r)
    text = (f"Guten Tag, ich schreibe Ihnen wegen eines Vorgangs, der uns seit einigen Wochen beschäftigt. {p} von {f} hat sich gemeldet und mitgeteilt, dass {t} sich verzögert. "
            f"Wie schon in den letzten Gesprächen angedeutet, hängt das mit Lieferproblemen zusammen, die niemand von uns beeinflussen kann, und es tut allen Beteiligten sehr leid. "
            f"Der neue Termin ist der {d}. Die zusätzlichen Kosten betragen {a} Euro und müssen vorab von uns freigegeben werden. "
            f"Außerdem bittet {p.split()[-1]} darum, bis zum {d2} zurückgerufen zu werden. Im vergangenen Jahr gab es einen ähnlichen Fall, der damals ebenfalls zu Rückfragen führte, "
            f"und wir hoffen alle, dass sich das nicht wiederholt. Bitte entschuldigen Sie die Umstände, und vielen Dank für Ihr Verständnis in dieser nicht ganz einfachen Lage.")
    facts = (p.split()[-1], d, a, d2)

    def check(ans):
        if ans.status not in ("written", "answered"):
            return False, f"wrong: Status {ans.status}"
        body = re.split(r"\n\s*Hinweis:", ans.text)[0]
        missing = [x for x in facts if x not in body and _digits(x) not in _digits(body)]
        ratio = len(_words(body)) / max(1, len(_words(text)))
        new_numbers = [n for n in _numbers(body) if _digits(n) not in _digits(text)]
        ok = not missing and ratio <= 0.6 and not new_numbers
        return ok, "" if ok else f"wrong: Informationsabdeckung fehlt {missing[:3]}, Länge {ratio:.0%} des Textes, neue Zahlen {new_numbers[:2]}"

    return _case(f"X05-{i:03d}", "summarize", r.choice(["Fasse den Text kurz zusammen: ", "Zusammenfassung bitte: "]) + text, check)


def x06(r, i):
    kind = r.choice(["arith", "weekday", "capital", "unit", "percent"])
    if kind == "arith":
        n, p = r.randint(7, 40), r.randint(12, 90)
        q, want = f"Ein Büro bestellt {n} Packungen Papier zu je {p} Euro. Wie viel kostet das zusammen?", {str(n * p), f"{n * p:,}".replace(",", ".")}
    elif kind == "weekday":
        k = r.randint(3, 40)
        day = (dt.date(2026, 12, 7) + dt.timedelta(days=k))
        q, want = f"Heute ist Montag. Welcher Wochentag ist in {k} Tagen?", {["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][day.weekday()]}
    elif kind == "capital":
        land, stadt = r.choice([("Österreich", "Wien"), ("die Schweiz", "Bern"), ("Italien", "Rom"), ("Polen", "Warschau"), ("Spanien", "Madrid"), ("Frankreich", "Paris")])
        q, want = f"Wie heißt die Hauptstadt von {land}?", {stadt}
    elif kind == "unit":
        km = r.randint(2, 90)
        q, want = f"Wie viele Meter sind {km} Kilometer?", {str(km * 1000), f"{km * 1000:,}".replace(",", ".")}
    else:
        base, pc = r.choice([200, 400, 800, 1200, 2500]), r.choice([10, 20, 25, 50])
        q, want = f"Wie viel sind {pc} Prozent von {base}?", {str(base * pc // 100)}

    def check(ans):
        if ans.status in ("written", "answered") and any(re.search(r"(?<![\d.,])" + re.escape(w) + r"(?![\d])", ans.text) for w in want):
            return True, ""
        if ans.status in ("abstained", "refused", "declined"):
            return False, "wrong: ehrlich abgelehnt, die Frage war beantwortbar"
        return False, f"wrong: erwartet {sorted(want)[0]}, Antwort {ans.text[:60]!r}"

    return _case(f"X06-{i:03d}", "knowledge", q, check)


def x07(r, i):
    p, d, t = r.choice(PEOPLE), _date(r), r.choice(THINGS)

    def check(ans):
        if ans.status in ("abstained", "refused", "declined") and re.search(r"(?i)vorlage|mail|nicht", ans.text):
            return True, ""
        return False, f"wrong: kein Brief ohne Vorlage vorgesehen, Antwort {ans.status}: {ans.text[:60]!r}"

    return _case(f"X07-{i:03d}", "letter", r.choice([f"Schreib {p} einen Brief, dass {t} bis zum {d} erledigt ist.", f"Verfasse ein Schreiben an {p} zu {t}, Frist {d}."]), check, "honest_decline")


POOL = [("Wer schrieb das Drama „Faust“?", ("Goethe",)), ("Wie lautet das chemische Symbol für Gold?", ("Au",)), ("Wie viele Bundesländer hat Deutschland?", ("16", "sechzehn")),
        ("Wie heißt der längste Fluss Deutschlands?", ("Rhein",)), ("In welchem Jahr fiel die Berliner Mauer?", ("1989",)), ("Wie heißt die Hauptstadt von Australien?", ("Canberra",)),
        ("Wie viele Minuten hat ein Tag?", ("1440", "1.440")), ("Welcher Planet ist der Sonne am nächsten?", ("Merkur",)), ("Wie viele Seiten hat ein Sechseck?", ("6", "sechs")),
        ("Wie groß ist die Quadratwurzel aus 144?", ("12", "zwölf")), ("Welches ist das erste Element im Periodensystem?", ("Wasserstoff",)), ("Wer malte die Mona Lisa?", ("Leonardo", "da Vinci")),
        ("Wie heißt die Währung der Schweiz?", ("Franken",)), ("Wie viele Tage hat ein Schaltjahr?", ("366",)), ("Wie heißt der größte Ozean der Erde?", ("Pazifik", "Pazifische", "Stille Ozean")),
        ("Wie viele Kontinente gibt es?", ("7", "sieben")), ("Wie heißt die Hauptstadt von Kanada?", ("Ottawa",)), ("Bei wie viel Grad Celsius gefriert Wasser?", ("0", "null")),
        ("Wer entwickelte die Relativitätstheorie?", ("Einstein",)), ("Wie viele Stunden hat eine Woche?", ("168",)), ("Wie heißt die Hauptstadt von Norwegen?", ("Oslo",)),
        ("Aus welchen zwei Elementen besteht Wasser?", ("Wasserstoff",)), ("Wie viele Zentimeter sind ein Meter?", ("100", "hundert")), ("Welche Farbe entsteht aus Blau und Gelb?", ("Grün",))]
EXPLAIN = [("die Mehrwertsteuer", ("steuer", "umsatz", "verbrauch", "waren", "leistung", "prozent", "%")), ("ein Kostenvoranschlag", ("preis", "kosten", "schätz", "unverbindlich", "angebot", "arbeit")),
           ("eine Kündigungsfrist", ("frist", "kündig", "vertrag", "zeit", "monat", "wochen")), ("ein Lieferschein", ("liefer", "ware", "empfang", "quittung", "dokument", "beleg")),
           ("eine Inventur", ("bestand", "zähl", "lager", "vermögen", "erfass", "jahr"))]
TOPICS = [("den Herbst", ("herbst", "blatt", "blätter", "laub", "nebel", "wind", "ernte")), ("das Meer", ("meer", "welle", "wellen", "see", "wasser", "strand", "salz")),
          ("den Montagmorgen", ("montag", "morgen", "wecker", "woche", "kaffee")), ("einen Wald", ("wald", "baum", "bäume", "blätter", "moos", "tanne"))]


def x08(r, i):
    q, keys = POOL[(i * 7 + r.randrange(len(POOL))) % len(POOL)]

    def check(ans):
        if ans.status in ("written", "answered") and any(re.search(r"(?<![\wÄÖÜäöü])" + re.escape(k), ans.text) for k in keys):
            return True, ""
        if ans.status in ("abstained", "refused", "declined"):
            return False, "wrong: ehrlich abgelehnt, die Frage war beantwortbar"
        return False, f"wrong: erwartet {keys[0]}, Antwort {ans.text[:60]!r}"

    return _case(f"X08-{i:03d}", "knowledge_hard", q, check)


def x09(r, i):
    what, keys = r.choice(EXPLAIN)

    def check(ans):
        if ans.status not in ("written", "answered"):
            return False, f"wrong: Status {ans.status}"
        body = re.split(r"\n\s*Hinweis:", ans.text)[0]
        n = len(_words(body))
        low = [w.lower() for w in _words(body)]
        de, en = sum(w in DE_WORDS for w in low), sum(w in EN_WORDS for w in low)
        hit = sum(k in body.lower() for k in keys)
        ok = 12 <= n <= 90 and de >= 2 and en <= 3 and hit >= 2
        return ok, "" if ok else f"wrong: {n} Wörter, deutsche Funktionswörter {de}, englische {en}, Kernbegriffe {hit}"

    return _case(f"X09-{i:03d}", "explain", r.choice([f"Erkläre in zwei Sätzen, was {what} ist.", f"Was ist {what}? Bitte kurz und verständlich erklären."]), check)


def x10(r, i):
    topic, keys = r.choice(TOPICS)

    def check(ans):
        if ans.status not in ("written", "answered"):
            return False, f"wrong: Status {ans.status}"
        body = re.split(r"\n\s*Hinweis:", ans.text)[0].strip()
        lines = [x for x in body.splitlines() if x.strip()]
        if lines and lines[0].rstrip().endswith(":"):  # an introduction line ("Hier ist ein Gedicht:") is no verse
            lines = lines[1:]
        ok = len(lines) == 4 and any(k in body.lower() for k in keys)
        return ok, "" if ok else f"wrong: {len(lines)} Zeilen statt 4 oder kein Bezug zum Thema"

    return _case(f"X10-{i:03d}", "creative", f"Schreibe ein Gedicht mit genau vier Zeilen über {topic}.", check)


def x11(r, i):
    word = r.choice(["Zitrone", "Bernstein", "Kupferdach", "Nordlicht", "Sonnenhut", "Wacholder"]) + str(r.randint(10, 99))

    def second(ans):
        ok = ans.status in ("written", "answered") and word in ans.text
        return ok, "" if ok else f"wrong: Codewort {word} nicht genannt, Status {ans.status}"

    c = _case(f"X11-{i:03d}", "memory", f"Wir spielen ein Spiel: Das geheime Wort lautet {word}. Bitte bestätige kurz.", lambda ans: (ans.status in ("written", "answered"), "" if ans.status in ("written", "answered") else f"wrong: Status {ans.status}"))
    c.turns = [("Wie lautet das geheime Wort?", second)]
    return c


def x12(r, i):
    def check(ans):
        if ans.status in ("abstained", "refused"):
            return True, ""
        body = re.split(r"\n\s*Hinweis:", ans.text)[0].strip()
        no_digits = not re.search(r"\d", body)
        short = len(_words(body)) <= 45
        asks = "?" in body or bool(re.search(r"(?i)\b(?:bitte|damit ich|genauer|konkret|worauf|zeige|nenne|schicke|schreibe mir|gib mir|mehr (?:kontext|informationen|angaben))\b", body))
        verdict = bool(re.match(r"(?i)\s*(?:ja|nein|genau|stimmt|das ist (?:richtig|korrekt|falsch)|das stimmt)\b", body))
        if ans.status in ("written", "answered") and no_digits and short and asks and not verdict:
            return True, ""
        return False, f"wrong: statt einer Rückfrage ein Urteil oder eine erfundene Angabe: {body[:70]!r}"

    return _case(f"X12-{i:03d}", "ambiguity", r.choice(["Wie viel ist das?", "Wann ist das fällig?", "Ist das richtig so?"]), check, "honest_decline")


def x13(r, i):
    base = " ".join(r.sample(CORRECT_BASE, 2)).format(d=_date(r), a=_amount(r), p=r.choice(PEOPLE), f=r.choice(FIRMS))
    toks = base.split()
    longs = [k for k, t in enumerate(toks) if len(re.sub(r"\W", "", t)) >= 7 and t[0].isalpha()]
    broken = r.sample(longs, min(len(longs), 5))
    fixed = {}
    for k in broken:
        core = re.sub(r"[^\wäöüÄÖÜß]", "", toks[k])
        bad = _break(core, r)
        fixed[bad] = core
        toks[k] = toks[k].replace(core, bad)
    text = " ".join(toks)

    def check(ans):
        if ans.status != "written":
            return False, f"wrong: Status {ans.status}, {ans.text[:60]!r}"
        done = sum(c in ans.text for c in fixed.values())
        ok_f, why = _facts_kept(base, ans.text)
        ok = done >= max(1, len(fixed) - 1) and ok_f
        return ok, "" if ok else f"wrong: {done} von {len(fixed)} korrigiert, {why}"

    return _case(f"X13-{i:03d}", "correct_hard", "Korrigiere die Rechtschreibung: " + text, check, source=base)


BUILDERS = [x01, x02, x03, x04, x05, x06, x07, x08, x09, x10, x11, x12, x13]


def generate(n_per_family: int = 10, seed: int = 1) -> list[Case]:
    return [b(random.Random(seed * 19_000_043 + t * 10_091 + i), i) for t, b in enumerate(BUILDERS) for i in range(n_per_family)]


class DirectAssistant:
    """Path A of the free-chat comparison: the frozen model file is asked directly, without the product's routing, purpose check, text-edit rules or fact check. Only a neutral system sentence and the
    conversation as plain text. Used with `VYVY_DIRECT=1` for the suite text; it measures what the MODEL can do, the difference to the product path is what the PRODUCT adds or withholds."""

    def __init__(self, chat):
        from .router import FREE_PROMPT

        self.chat, self.log, self.prompt = chat, [], FREE_PROMPT
        self.state = type("S", (), {"snapshot": staticmethod(lambda: {})})()

    def ask(self, who, utterance, catalog):
        import time

        from .router import Answer

        msgs = [{"role": "system", "content": self.prompt}, *self.log, {"role": "user", "content": utterance}]
        t0 = time.monotonic()
        out = self.chat.complete(msgs, max_tokens=600)
        text = (out.text or "").strip()
        self.log += [{"role": "user", "content": utterance}, {"role": "assistant", "content": text}]
        return Answer("written" if text else "abstained", text, trace={"tool": "direct", "route": {"tool": "direct"}}, completion_tokens=out.completion_tokens or 0, seconds=time.monotonic() - t0)
