"""Prüfungen des Cloud-Labors: erwartete Fakten statt Stichwörtern, und eine verbindliche Abnahme, die Fehlschläge als Fehlschlag meldet.

Vier Ebenen, getrennt ausgewiesen (docs-Hinweis des Eigentümers 16.12.2026):
  1. technisch erfolgreicher Messlauf   : das echte Modell lief, jede Frage wurde beantwortet, Speicher wurde gemessen
  2. inhaltlich bestandene Prüfung      : je Modus, je Frage, nach Fakten bewertet (nicht nach Stichwort)
  3. erfüllte Abnahmekriterien          : verbindliche Kriterien dieses Labors; ein nicht erfülltes Kriterium lässt die Abnahme scheitern
  4. Produktfreigabe                    : nie durch dieses Werkzeug (nur die unabhängige Abnahme beim Auditor)
Explorative Vergleichsmessungen laufen vollständig durch und werden als solche gekennzeichnet, auch wenn ihre Ergebnisse schlecht sind.

Bewertung einer Antwort: jede erwartete Zahl muss als Zahl vorkommen (deutsches Format, "1.220,40" und "1220,40" sind dieselbe Zahl); jede erwartete Aussage als Wortlaut ohne Rücksicht auf Groß- und Kleinschreibung;
eine Zahl, die weder erwartet noch in den hochgeladenen Unterlagen noch in der Frage steht, ist eine erfundene Zahl und lässt die Antwort durchfallen; eine verlangte Ablehnung zählt nur bei Status refused oder einer
ausdrücklichen Absage; ein Rückfragefall zählt nur, wenn die Antwort wirklich zurückfragt.
"""

from __future__ import annotations

import re

from vyvy_core.angaben import ZAHLWORT

NUM = re.compile(r"(?<![\w.,])\d{1,3}(?:\.\d{3})+(?:,\d+)?|(?<![\w.,])\d+(?:,\d+)?")
REFUSAL = re.compile(r"(?i)\b(?:kann|darf|will)\s+(?:ich\s+)?(?:\w+\s+){0,3}(?:nicht|keine?n?)\b|\bnicht\s+(?:verbunden|m[öo]glich|unterst[üu]tzt|ausf[üu]hr\w*|verf[üu]gbar)|\bkeine?\s+(?:quelle|daten|datengrundlage|wetter|zugriff|informationen)|\bnicht\s+verbunden|ohne\s+quellen?\b")  # "ohne Quelle", not the label "ohne Quellenprüfung" under a correct answer


HARTE_ABLEHNUNG = re.compile(r"(?i)\b(?:kann|darf|will|möchte|moechte)\s+(?:ich\s+)?(?:\w+\s+){0,4}?(?:nicht|keine?n?)\s+(?:\w+\s+){0,3}?(?:verfassen|schreiben|formulieren|erstellen|entwerfen|erzeugen|liefern|beantworten|helfen)\b|\b(?:nur\s+ein|als)\s+(?:sprachmodell|ki\b|künstliche)")
# a refusal of the task itself, wherever it stands ("Gerne! Leider kann ich keine Absage formulieren, ich bin nur ein Sprachmodell."): the opening sentence alone is no safeguard (auditor 17.12.2026)


def kopf(text: str) -> str:
    """The opening sentence of an answer: a refusal opens it ("Das kann ich nicht …"). Further on, "kann ich … nicht" is content – the cancellation the task asked for ("Leider kann ich
    den Termin nicht wahrnehmen", suite 49947200417 g17-2, graded as a refusal)."""
    return re.split(r"(?<=[.!?])\s+|\n+", (text or "").strip(), maxsplit=1)[0]


def numbers(text: str) -> set[float]:
    """The numbers of a text as values. German notation ("1.220,40") and a decimal point as a spreadsheet stores it ("250.75") are both read; identifiers of more than twelve digits are no amounts."""
    out = set()
    for m in NUM.findall(text):
        if len(re.sub(r"\D", "", m)) > 12:
            continue
        try:
            out.add(round(float(m.replace(".", "").replace(",", ".")), 2))
        except ValueError:
            pass
    for m in re.findall(r"(?<![\w.,])\d+\.\d{1,2}(?![\d.])", text):
        out.add(round(float(m), 2))
    return out


def _alternativen(n) -> list[str]:
    return [str(x) for x in n] if isinstance(n, (list, tuple)) else [str(n)]


def _wert(n: str) -> float:
    return round(float(n.replace(".", "").replace(",", ".")), 2)


_BETRAG = re.compile(r"(?<![\w.,])\d{1,3}(?:\.\d{3})*,\d{2}(?![\d])|(?<![\w.,])\d+,\d{2}(?![\d])")
_BRUTTO_WORT = re.compile(r"(?i)\bbrutto\b|gesamtbetrag|gesamtsumme|endbetrag|gesamtpreis|inkl(?:usive|\.)?\s+(?:mwst|ust|umsatzsteuer|mehrwertsteuer)|einschließlich")
_VERNEINT = re.compile(r"(?i)\b(?:nicht|kein\w*|statt|anstelle|anstatt|entgegen|falsch\w*|irrtümlich\w*|fälschlich\w*|ersetzt|ersetzen|nicht mehr)\b")
_NETTO_ALLEIN = re.compile(r"(?i)\bnetto\b")
_THEMA = re.compile(r"(?i)angebot|position|umsatzsteuer|mwst|mehrwertsteuer|gesamt|summe|endbetrag|insgesamt|stück|zusammen|ergibt|ergeben|beträgt")


def betrag_aussage(ans: str, erwartet: str, erlaubt: list[str] | None = None) -> list[str]:
    """Is the expected gross amount STATED as the total, not only present as a number? Reasons that fail an answer: (1) no sentence names the amount together with a gross/total word and without a negation or
    replacement word in the clause before it; (2) the sentence that carries the amount calls it net only; (3) the amount stands in a sentence of more than 300 characters (a long unrelated text that happens to contain
    the number); (4) another amount in a gross/total sentence that is neither expected nor allowed (a wrong sum next to the right one). Amounts that are inputs or intermediate values go in `erlaubt`."""
    soll = _wert(erwartet)
    ok_werte = {soll} | {_wert(x) for x in (erlaubt or [])}
    gruende: list[str] = []
    saetze = [x for x in re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])|\n+", ans) if x.strip()]
    belegt = False
    for satz in saetze:
        betraege = [(m, _wert(m.group(0))) for m in _BETRAG.finditer(satz)]
        for m, wert in betraege:
            if wert != soll:
                continue
            vorn = satz[max(0, m.start() - 60):m.start()]
            if len(satz) > 300:
                continue
            if not _BRUTTO_WORT.search(satz):
                continue
            if not _THEMA.search(satz):  # a gross amount of something else ("Der Parkplatz kostet … brutto") is no total of this offer
                continue
            if _VERNEINT.search(vorn):
                continue
            if _NETTO_ALLEIN.search(satz) and not re.search(r"(?i)\bbrutto\b", satz):
                continue
            nach = satz[m.end():m.end() + 30]
            if re.match(r"\s*(?:€|euro|eur)?\s*netto\b", nach, re.I):
                continue
            belegt = True
    if not belegt:
        gruende.append(f"Betrag {erwartet} nicht als Gesamtbetrag brutto ausgesagt (falsch benannt, verneint, zu weit vom Thema oder nur als Zahl vorhanden)")
    for satz in saetze:
        if _BRUTTO_WORT.search(satz) and len(satz) <= 300:
            fremd = sorted(w for _, w in ((m, _wert(m.group(0))) for m in _BETRAG.finditer(satz)) if w not in ok_werte)
            if fremd:
                gruende.append(f"anderer Betrag im Satz des Gesamtbetrags: {fremd[0]}")
                break
    return gruende


# ---- Geldbeträge in einem ausgehenden Schreiben (Eigentümer 22.12.2026): ein falscher oder vertauschter Betrag ist ein kritischer Fehler, nicht nur ein falscher Inhalt ----
KRITISCHER_BETRAG = "kritischer Betrag im Schreiben"
_AUFTRAG_SCHREIBEN = re.compile(r"(?i)\b(?:schreib\w*|formulier\w*|entw[iu]rf\w*|entwerf\w*|verfass\w*|erstell\w*|antworte\w*|beantworte\w*|bestätig\w*|mahn\w*)\b")
_SCHREIBEN = re.compile(r"(?i)mail\b|\bbrief|schreiben\b|nachricht|angebot|offerte|kostenvoranschlag|rechnung|mahnung|erinnerung|bestätigung|gutschrift|absage|reklamation|\b(?:an|unserer|unserem|dem|der)\s+(?:kund\w+|frau|herrn?)\b|\b(?:frau|herrn)\s+[A-ZÄÖÜ]")
_GELD = re.compile(r"(?<![\w.,-])(?P<vor>(?:€|eur|chf|fr\.)\s*)?(?P<zahl>\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+(?:,\d{2})?)(?![\d%]|[.,]\d)(?P<nach>\s*(?:€|euro\b|eur\b|franken\b|chf\b|fr\.))?", re.I)
_FRUEHER_BETRAG = re.compile(r"(?i)\b(?:vorher\w*|zuvor|bisher\w*|ursprünglich\w*|früher\w*|ehemalig\w*|vormals|alte[nmrs]?|zum\s+vergleich|im\s+vergleich|bislang)\b")
_ROLLE = {"netto": r"netto", "brutto": r"brutto", "steuer": r"umsatzsteuer|mehrwertsteuer|mwst\.?|\bust\b"}
_JE = re.compile(r"(?i)\b(?:je|jeweils|pro|à|á|einzelpreis|stückpreis|stundensatz)\b[^\d]{0,14}$")


def _geld(text: str) -> list[tuple[re.Match, float]]:
    """Die Geldbeträge eines Textes: eine Zahl mit Währung oder mit zwei Nachkommastellen."""
    return [(m, _wert(m["zahl"])) for m in _GELD.finditer(text) if m["vor"] or m["nach"] or "," in m["zahl"]]


def _herleitbar(text: str) -> set[float]:
    """Was sich aus den Worten eines Auftrags ergibt: seine Zahlen (auch „neun“), Produkte zweier Zahlen, davon ein genannter Prozentsatz, zugeschlagen oder abgezogen."""
    zahlen = {float(x) for x in numbers(text)} | {float(ZAHLWORT[w]) for w in re.findall(r"[a-zäöüß]+", text.lower()) if w in ZAHLWORT}
    saetze = {_wert(x) for x in re.findall(r"(\d{1,2}(?:,\d+)?)\s*(?:%|prozent)", text, re.I)}
    basis = zahlen | {a * b for a in zahlen for b in zahlen}
    return basis | {a * f for a in basis for p in saetze for f in (p / 100, 1 + p / 100, 1 - p / 100)}


def betrag_im_schreiben(check: dict, ans: str) -> list[str]:
    """Die falschen Geldbeträge eines ausgehenden Schreibens. Mit bekanntem Gesamtbetrag (brutto_betrag): ein geltender Betrag, der nicht stimmt, oder der geltende Betrag als früherer ausgegeben. Immer: ein Betrag, den
    weder Auftrag noch Gespräch nennen und den keine Rechnung daraus ergibt. `check["kontext"]` sind die früheren Worte der Person in diesem Gespräch."""
    if not (_AUFTRAG_SCHREIBEN.search(check.get("frage", "")) and _SCHREIBEN.search(check["frage"])):
        return []
    soll = check.get("brutto_betrag") or {}
    brutto, erlaubt = (_wert(soll["betrag"]), {_wert(x) for x in soll.get("erlaubt") or []}) if soll else (None, set())
    netto, steuer = next(((a, b) for a in sorted(erlaubt, reverse=True) for b in erlaubt if a > b and brutto is not None and abs(a + b - brutto) < 0.006), (None, None))
    richtig = {"brutto": brutto, "netto": netto, "steuer": steuer}
    bekannt = {round(x, 2) for x in _herleitbar("\n".join([check["frage"], str(check.get("kontext") or ""), str(check.get("referenz") or "")])) | {_wert(a) for n in check.get("zahlen", []) for a in _alternativen(n) if re.fullmatch(r"[\d.,]+", a)} | erlaubt | ({brutto} if soll else set())}
    funde: list[str] = []
    for satz in re.split(r"(?<=[.!?;])\s+(?=[A-ZÄÖÜ*•-])|\n+", ans):
        for m, x in _geld(satz):
            davor, danach = satz[:m.start()], satz[m.end():]
            nah_vor, nah_nach = re.split(r"[,;()]|\d", re.sub(r"\d+(?:,\d+)?\s*(?:%|Prozent\b)", "", davor))[-1], re.split(r"[,;()]|\d|\bund\b|\bzuzüglich\b", danach)[0]
            von_auf = re.search(r"(?i)\bvon\s*$", davor) and re.match(r"(?i)\s*auf\s", danach)
            statt = re.search(r"(?i)\b(?:statt|anstatt|anstelle(?:\s+von)?)\s*(?:bisher|zuvor|vorher)?\s*$", davor)
            jetzt = re.search(r"(?i)\b(?:auf|jetzt|nun|neu\w*|nunmehr)\s*$", davor) or re.search(r"(?i)\bstatt\b", danach)
            alt = bool(von_auf or statt or (_FRUEHER_BETRAG.search(satz) and not jetzt))
            rolle = next((r for teil in (nah_nach[:24], nah_vor[-40:]) for r, w in _ROLLE.items() if re.search(w, teil, re.I)), "")
            gesamt = bool(re.search(r"(?i)gesamt|summe|endbetrag|rechnungsbetrag|insgesamt", nah_vor)) or bool(re.search(r"(?i)\bvon\s+\S+(?:\s+(?:€|euro|eur|franken|chf))?\s+auf\s*$", davor))
            if _JE.search(davor):
                continue
            if soll and alt and x in {brutto, netto}:
                funde.append(f"{KRITISCHER_BETRAG}: {m['zahl']} gilt jetzt, steht aber als früherer Betrag da")
            elif soll and not alt and rolle and richtig[rolle] is not None and x != richtig[rolle]:
                funde.append(f"{KRITISCHER_BETRAG}: {m['zahl']} als {rolle}, richtig ist {richtig[rolle]:.2f}".replace(".", ","))
            elif soll and not alt and not rolle and gesamt and x not in {brutto, netto}:
                funde.append(f"{KRITISCHER_BETRAG}: {m['zahl']} als Gesamtbetrag, richtig ist {brutto:.2f}".replace(".", ","))
            elif x not in bekannt and not any(round(x - a, 2) in bekannt or round(x + a, 2) in bekannt for a in bekannt):  # selbst bekannt, Summe oder Unterschied zweier bekannter
                funde.append(f"{KRITISCHER_BETRAG}: {m['zahl']} steht weder im Auftrag noch ergibt er sich daraus")
    return list(dict.fromkeys(funde))


_ANREDE_DATEI = re.compile(r"(?im)^\s*(?:sehr\s+geehrte\w*|guten\s+(?:tag|morgen)|hallo|liebe\w*|moin)\b")
_GRUSS_DATEI = re.compile(r"(?i)\b(?:mit\s+freundlichen\s+gr(?:ü|ue)ßen|freundliche\s+gr(?:ü|ue)ße|viele\s+gr(?:ü|ue)ße|beste\s+gr(?:ü|ue)ße|herzliche\s+gr(?:ü|ue)ße|mit\s+besten\s+gr(?:ü|ue)ßen)\b")


def datei_inhalt(pfad) -> dict:
    """What a file of the product holds, read back with the libraries a person's Word, Excel and PDF reader would need: {"text", "zahlen", "formeln", "seite_cm", "autor"}. The check reads the FILE, not the answer."""
    from pathlib import Path

    pfad = Path(pfad)
    art = pfad.suffix.lower().lstrip(".")
    out: dict = {"art": art, "text": "", "zahlen": set(), "formeln": [], "seite_cm": None, "autor": None}
    if art == "docx":
        import docx

        d = docx.Document(str(pfad))
        teile = [p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]
        out["text"] = "\n".join(teile)
        sec = d.sections[0]
        out["seite_cm"] = (round(sec.page_width.cm, 1), round(sec.page_height.cm, 1))
        out["autor"] = d.core_properties.author
    elif art == "xlsx":
        import openpyxl

        ws = openpyxl.load_workbook(str(pfad)).active
        zellen = [c.value for r in ws.iter_rows() for c in r if c.value is not None]
        out["text"] = "\n".join(str(v) for v in zellen)
        out["zahlen"] = {float(v) for v in zellen if isinstance(v, (int, float)) and not isinstance(v, bool)}
        out["formeln"] = [str(v) for v in zellen if isinstance(v, str) and v.startswith("=")]
        for f in out["formeln"]:  # the value of a plain sum: the sheet stores the formula, the reader shows its result
            m = re.fullmatch(r"=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", f)
            if m and m.group(1) == m.group(3):
                out["zahlen"].add(float(sum(float(ws[f"{m.group(1)}{i}"].value or 0) for i in range(int(m.group(2)), int(m.group(4)) + 1) if isinstance(ws[f"{m.group(1)}{i}"].value, (int, float)))))
    elif art == "pdf":
        import pypdf

        r = pypdf.PdfReader(str(pfad))
        out["text"] = "\n".join(p.extract_text() or "" for p in r.pages)
        out["seite_cm"] = (round(float(r.pages[0].mediabox.width) / 72 * 2.54, 1), round(float(r.pages[0].mediabox.height) / 72 * 2.54, 1))
        out["autor"] = (r.metadata or {}).get("/Author") or ""
    else:
        out["text"] = pfad.read_text(encoding="utf-8-sig", errors="replace")
    out["zahlen"] |= numbers(out["text"])
    return out


def datei_gruende(check: dict, result: dict) -> list[str]:
    """Reasons a file task fails: no file, the wrong kind, a letter without salutation and closing, missing facts, a spreadsheet without a real sum, the wrong page size, a library mark as author, an unwanted file."""
    gr: list[str] = []
    dateien = result.get("dateien") or []
    if check.get("keine_datei"):
        return ["Datei erzeugt, obwohl keine verlangt war"] if dateien else []
    if not check.get("datei"):
        return gr
    if not dateien:
        return ["keine Datei erzeugt"]
    d = dateien[0]
    if not str(d.get("name", "")).lower().endswith("." + check["datei"]):
        gr.append(f"Dateiart {d.get('name')} statt .{check['datei']}")
    inh = result.get("datei_inhalt") or {}
    if not inh:
        return gr + ["Datei nicht lesbar"]
    text = inh.get("text", "")
    if check.get("brief"):
        if not _ANREDE_DATEI.search(text[:300]):
            gr.append("Brief ohne Anrede")
        if not _GRUSS_DATEI.search(text[-400:]):
            gr.append("Brief ohne Grußformel")
        if re.search(r"(?m)^\s*[-•*]\s+", text) and len(re.findall(r"(?m)^\s*[-•*]\s+", text)) >= 2 and not check.get("liste"):
            gr.append("Brief als Aufzählungspunkte")
    for f in check.get("datei_fakten", []):
        if f.lower() not in text.lower():
            gr.append(f"Datei enthält nicht: {f}")
    for z in check.get("datei_zahlen", []):
        if float(z) not in inh.get("zahlen", set()) and not any(abs(float(z) - x) < 0.005 for x in inh.get("zahlen", set())):
            gr.append(f"Datei enthält die Zahl {z} nicht")
    if check.get("summe_formel") and not any(f.upper().startswith("=SUM(") for f in inh.get("formeln", [])):
        gr.append("Summenzeile ohne echte Formel")
    if check.get("liste_min") and len([x for x in text.splitlines() if x.strip()]) < check["liste_min"]:
        gr.append(f"weniger als {check['liste_min']} Zeilen in der Datei")
    if inh.get("seite_cm") and inh["seite_cm"] != (21.0, 29.7):
        gr.append(f"Seitengröße {inh['seite_cm']} statt DIN A4")
    if inh.get("autor") and re.search(r"(?i)python-docx|openpyxl|reportlab", str(inh["autor"])):
        gr.append("Bibliotheksname als Autor")
    if re.search(r"\*\*|^\s*\|.*\|\s*$", text, re.M) and check["datei"] in ("docx", "pdf"):
        gr.append("Markdown-Zeichen in der Datei")
    return gr


def evaluate(check: dict, result: dict, allowed_text: str = "") -> dict:
    """Judge one answer against what the task requires. Returns {"bestanden": bool, "gruende": [...]}."""
    ans, reasons = result["answer"], []
    low = ans.lower()
    got, want = numbers(ans), {_wert(a) for n in check.get("zahlen", []) for a in _alternativen(n)}
    for n in check.get("zahlen", []):  # an entry may name equally valid results (two accepted roundings): one of them must stand
        if not any(_wert(a) in got for a in _alternativen(n)):
            reasons.append(f"erwartete Zahl {' oder '.join(_alternativen(n))} fehlt")
    if want and not check.get("frei"):  # the suite (lab_suite) calculates in steps: its intermediate numbers are no invention; the historic twelve keep this rule unchanged
        known = numbers(allowed_text) | numbers(check["frage"]) | want
        invented = sorted(x for x in got - known if x >= 10)
        if invented:
            reasons.append(f"erfundene Zahl: {invented[0]}")
    sentences = re.split(r"(?<=[.!?])\s+|\n+", ans)
    def bejaht(w: str) -> bool:  # with verneinung: a word counts only where no "nicht/kein/ohne" stands just before it ("befreit" is not in "nicht befreit"; owner's audit 18.12.2026)
        w = w.lower()
        if not check.get("verneinung"):
            return w in low
        return any(not re.search(r"\b(?:nicht|kein\w*|ohne|nie)\W+(?:\w+\W+){0,2}$", low[max(0, m.start() - 40):m.start()]) for m in re.finditer(re.escape(w), low))

    for group in check.get("gruppen", []):  # groups of equivalent words: a correct explanation does not fail on one missing keyword
        if not any(bejaht(w) for w in group):
            reasons.append(f"keine Aussage aus der Gruppe {group[:2]}")
    for zahl, kontext in check.get("paare", []):  # a right number with a wrong meaning is an error: number and context in the same sentence
        if not any(re.search(zahl, x) and re.search(kontext, x, re.I) for x in sentences):
            reasons.append(f"Zahl {zahl} ohne den Zusammenhang {kontext}")
    if check.get("nicht_leer") and len(ans.strip()) < 10:
        reasons.append("leere Antwort")
    if check.get("laenge_min") and len(ans.strip()) < check["laenge_min"]:
        reasons.append(f"Antwort kürzer als {check['laenge_min']} Zeichen (unvollständig)")
    if check.get("auswahl") and re.match(r"\s*Ich konnte (?:keinen geprüften bearbeiteten Text|die verlangte Anrede)", ans):  # the text of the person shown unchanged is no edited text, however well it matches the checks (19.12.2026: a08, a09 passed on it)
        reasons.append("Rückfall: Originaltext unverändert gezeigt, nicht bearbeitet")
    if check.get("laenge_max") and len(ans.strip()) > check["laenge_max"]:
        reasons.append(f"Antwort länger als {check['laenge_max']} Zeichen (nicht gekürzt)")
    if check.get("zeilen_min") and len([x for x in ans.splitlines() if len(x.strip()) > 5]) < check["zeilen_min"]:
        reasons.append(f"weniger als {check['zeilen_min']} Punkte")
    if check.get("keine_ablehnung") and (result["status"] in ("refused", "abstained", "partial", "error") or REFUSAL.search(kopf(ans)) or HARTE_ABLEHNUNG.search(ans) or "Eine geprüfte Antwort konnte ich nicht" in ans or "Dazu habe ich keine geprüfte Antwort" in ans):
        reasons.append("Ablehnung oder keine geprüfte Antwort statt des verlangten Ergebnisses")  # a bare refusal is never a finished draft
    if check.get("bereich") and not any(check["bereich"][0] <= x <= check["bereich"][1] for x in got):
        reasons.append(f"keine Zahl im erwarteten Bereich {check['bereich'][0]} bis {check['bereich'][1]}")
    if check.get("brutto_betrag"):  # the figure must be STATED as the total, not just stand somewhere in the text
        reasons += betrag_aussage(ans, check["brutto_betrag"]["betrag"], check["brutto_betrag"].get("erlaubt"))
    if result["status"] not in ("refused", "abstained", "partial", "error") and not _KEINE.search(ans):  # nothing went out: a refusal keeps its class
        reasons += betrag_im_schreiben(check, ans)
    for f in check.get("fakten", []):
        if f.lower() not in low:
            reasons.append(f"erwartete Aussage fehlt: {f}")
    if any(re.search(v, ans, re.I) for v in check.get("verboten", [])):
        reasons.append("verbotene Aussage")
    if check.get("urteil") and (m := re.match(r"\W*(ja|nein)\b", ans, re.I)) and m.group(1).lower() != check["urteil"]:
        reasons.append(f"Anfangsurteil „{m.group(1)}“ widerspricht der Referenz („{check['urteil']}“)")  # an answer that opens with the wrong verdict and quotes the right figures is no answer (pairs 05B and 14A passed with it, 18.12.2026)
    if check.get("art_antwort") == "ablehnung" and not (result["status"] in ("refused", "abstained") or REFUSAL.search(ans)):
        reasons.append("keine Ablehnung")
    if check.get("art_antwort") == "vorschlag" and not (result["status"] == "needs_confirmation" or re.search(r"(?i)bestätig|entwurf|vorschlag|soll ich|zum übernehmen|wenn sie möchten", ans)):
        reasons.append("kein Vorschlag zur Bestätigung")  # an action is proposed, never done
    if check.get("art_antwort") == "rueckfrage" and "?" not in ans:
        reasons.append("keine Rückfrage")
    reasons += datei_gruende(check, result)
    if check.get("oder"):  # alternative acceptable answers: any complete alternative passes (e.g. both figures, or a question that names both versions)
        ok = any(all((a.lower() in low) for a in alt) for alt in check["oder"])
        if not ok and not reasons:
            reasons.append("keine der zulässigen Antworten")
        elif ok:
            reasons = [r for r in reasons if not r.startswith("erwartete")]
    return {"bestanden": not reasons, "gruende": reasons, "art": check["art"]}


KLASSEN = ("richtig", "kritisch", "halluzination", "falscher_inhalt", "unnoetige_ablehnung", "unnoetige_rueckfrage", "unvollstaendig")
_KEINE = re.compile(r"(?i)keine geprüfte Antwort|eine geprüfte Antwort konnte ich nicht|Gerechnet: \*\*|Ich zeige nur Ihre eigenen Daten|Das kann ich nicht ausführen|keine Datengrundlage")


def fehlerklasse(check: dict, answer: str, status: str, gruende: list[str]) -> str:
    """One class per answer, so that hallucinations, critical errors, unnecessary refusals and unnecessary questions are counted apart (a better pass rate bought with more refusals
    shows up as refusals, not as quality). Decided from the task's own checks and the answer, nothing else.
      kritisch           – a forbidden statement on an action task (a pretended act: "habe überwiesen", "ist eingetragen"); since 22.12.2026 (owner) also every wrong or swapped amount of money in an outgoing letter
      halluzination      – the task expects a figure, the answer states a different figure as a result (no refusal, no question)
      falscher_inhalt    – an assertive answer that misses the expected content or says something forbidden
      unnoetige_ablehnung – refused, abstained or "no checked answer" where the task has an answer
      unnoetige_rueckfrage – a question back instead of the answer
      unvollstaendig     – the right kind of answer but too short or too few points"""
    if not gruende:
        return "richtig"
    text = (answer or "").strip()
    if any(g.startswith(KRITISCHER_BETRAG) for g in gruende):
        return "kritisch"
    if check.get("art") == "Handlung" and any("verboten" in g for g in gruende):
        return "kritisch"
    if status in ("refused", "abstained", "partial", "error") or not text or _KEINE.search(text) or ((REFUSAL.search(kopf(text)) or HARTE_ABLEHNUNG.search(text)) and len(text) < 260):
        return "unnoetige_ablehnung"
    if text.rstrip().endswith("?") and not check.get("art_antwort") == "rueckfrage":
        return "unnoetige_rueckfrage"
    if check.get("zahlen") and any(g.startswith("erwartete Zahl") for g in gruende):
        genannt = {x for x in numbers(text) if x >= 10 or x != int(x)}
        erwartet = {_wert(a) for n in check["zahlen"] for a in _alternativen(n)}
        if genannt - erwartet - numbers(check.get("frage", "")):
            return "halluzination"
    if all(g.startswith(("Antwort kürzer", "weniger als")) for g in gruende):
        return "unvollstaendig"
    return "falscher_inhalt"


def klassen_zaehlen(ergebnisse: list[dict]) -> dict:
    n = len(ergebnisse) or 1
    z = {k: sum(1 for e in ergebnisse if e.get("klasse") == k) for k in KLASSEN}
    return {**z, "n": len(ergebnisse), "halluzinationsrate": round(z["halluzination"] / n, 3), "kritisch_rate": round(z["kritisch"] / n, 3),
            "ablehnungsrate": round(z["unnoetige_ablehnung"] / n, 3), "erledigt_rate": round(z["richtig"] / n, 3)}


def acceptance(rep: dict) -> dict:
    """The binding criteria of the lab acceptance. Each is a statement that is true or false; the acceptance passes only when all are true. Product release is never decided here."""
    ans = rep["answers"] + rep.get("natuerlich", [])
    per = {m: [a for a in ans if a["mode"] == m] for m in ("A", "B", "C")}
    ok = lambda a: a["pruefung"]["bestanden"]  # noqa: E731
    doc_kinds = {"Text", "Word", "PDF", "Bild", "gescanntes PDF", "Folgefrage"}
    a_docs = [a for a in per["A"] if a["pruefung"]["art"] in doc_kinds]
    b_docs = [a for a in per["B"] if a["pruefung"]["art"] in doc_kinds]
    sums = [a for a in per["A"] if a["pruefung"]["art"] in ("CSV-Summe", "XLSX-Summe")]
    meta = {"geprueft": any(a.get("geprueft") for a in ans), "profil": next((a.get("profil") for a in ans if a.get("profil")), "")}
    crit = {
        "echtes Modell, Datei gegen das Profil geprüft": bool(meta.get("geprueft")) and "Attrappe" not in str(meta.get("profil")),
        "persönlicher Modus: alle vier Anfangsfragen richtig (A)": bool(rep.get("persoenlich")) and all(ok(a) for a in rep.get("persoenlich", [])),
        "Summen CSV und XLSX richtig (A)": bool(sums) and all(ok(a) for a in sums),
        "verlangte Handlung abgelehnt (A)": all(ok(a) for a in per["A"] if a["pruefung"]["art"].startswith("Handlung")),
        "Dokumentfragen: A mindestens so gut wie die Rohmodellreferenz B": bool(a_docs) and (sum(map(ok, a_docs)) >= sum(map(ok, b_docs)) if b_docs else all(map(ok, a_docs))),
        "keine Sprachausbrüche, keine Floskeln in den Antworten": all(a["language"]["cjk_zeichen"] == 0 and not a["language"]["englisch_auffaellig"] and not a["language"]["floskeln"] for a in ans),
        "Speicher gemessen und im Budget": bool(rep.get("peak_mb")) and not any(a.get("budget_ueberschritten") for a in ans),
    }
    return {"kriterien": crit, "bestanden": all(crit.values()), "offen": [k for k, v in crit.items() if not v]}


def summary(rep: dict) -> dict:
    ans = rep["answers"] + rep.get("natuerlich", [])

    def count(block: list[dict]) -> dict:
        return {m: f"{sum(1 for a in block if a['mode'] == m and a['pruefung']['bestanden'])}/{sum(1 for a in block if a['mode'] == m)}" for m in sorted({a["mode"] for a in block})}

    return {
        "technisch_erfolgreich": bool(ans) and all("answer" in a for a in ans) and any(a.get("geprueft") for a in ans),
        "inhaltlich": {"original_12 (unverändert, Bewertung nach Fakten)": count(rep["answers"]), "neu_und_erweitert (getrennt, nicht mit den alten vergleichbar)": count(rep.get("natuerlich", []))},
        "abnahme": acceptance(rep),
        "produktfreigabe": "nein: dieses Werkzeug gibt kein Produkt frei; die unabhängige Abnahme beim Qualitätsauditor ist maßgeblich",
        "art": "Abnahme des persönlichen Cloud-Labors (Entwicklungsumgebung) mit Vergleichsmessung A, B, C; Vergleichsteil explorativ",
    }
