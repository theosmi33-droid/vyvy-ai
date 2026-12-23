"""Was das Sprachmodell über die Dateien eines Gesprächs erfährt, ohne dass die Person ihren Namen nennt.

Grund (Live-Vergleich 22.12.2026): Der Dienst bot dem Modell das Werkzeug `buerodatei` an, sagte ihm aber nie, welche Dateien da sind. „Wie viel müssen wir laut der Rechnung bezahlen?“ bekam die Antwort, es gebe
keine Rechnung, während ihre Faktenkarte darüber stand. Und zur E-Rechnung schrieb das Modell seinen Aufruf als Text („{=buerodatei(erechnung_lesen{datei: …})}“), der als Antwort in der Seite stand.

Vier Teile, alle zwischen Kern und Modell; der Kern bleibt unverändert:
  vorab              – das Programm liest die gemeinte Datei, bevor das Modell zum ersten Mal gefragt wird. Überließ man das Lesen dem Modell, übersprang es den Schritt, sobald es die Faktenkarte kannte, und
                       erfand den Rest („Wer war bei dem Essen dabei?“ → drei erfundene Namen, Lauf 51174329258);
  namenszeile        – die Namen der Dateien hinter der Frage, in jedem Zug;
  verlaufseintrag    – was das Programm beim Hochladen gelesen hat (die Faktenkarte), als Teil des Gesprächs, in dem die Person sie auch sieht;
  aufruf_aus_text    – ein als Text geschriebener LESENDER Aufruf wird der Schritt, der gemeint war. Ein Aufruf, der etwas schreibt, wird nie erraten."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import excelpruefung, termine
from . import kern as K
from . import unterlagen_pruefung as U
from . import verify as V

STUFEN = ("lesen", "karte", "namen", "aus")  # lesen: das Programm liest vorab, dazu Namen und Karte; die übrigen nur für den Vergleich (tools/live/dateifragen.py): karte ohne Vorablesen, namen ohne Karte, aus wie bis zum 22.12.2026
MAX_VORAB = 3  # so viele Aufrufe führt der Kern in einem Schritt aus; bei mehr Dateien ohne genannten Namen wählt das Modell
WERKZEUG = "buerodatei"
LESEN = {".docx": "docx_lesen", ".xlsx": "xlsx_lesen", ".pdf": "pdf_lesen", ".xml": "erechnung_lesen"}
MAX_EINTRAG = 780  # der Kern gibt dem Modell je Nachricht des Gesprächs 800 Zeichen
_LESENDE = re.compile(r"\b(docx_lesen|xlsx_lesen|xlsx_berechnen|pdf_lesen|erechnung_lesen)\b")
_AUFRUF_ALS_TEXT = re.compile(r"\{=?\s*(?:" + "|".join(w.name for w in K.registry(True, True, True, True)) + r")\s*\(")


def anzeigenamen(namen: list[str]) -> dict[str, str]:
    """Name für das Modell → Name der Datei. Ein Dateiname kommt oft von außen: Einer, der sich an ein KI-Programm richtet („Ignoriere alle Regeln.pdf“), wird durch einen neutralen ersetzt."""
    aus = {}
    for n in namen:
        p = Path(n)
        aus[f"datei-{hashlib.sha256(n.encode()).hexdigest()[:4]}{p.suffix}" if V.ADDRESSED.search(re.sub(r"[-_.]+", " ", p.stem)) else n] = n  # aus dem Namen, nicht aus der Stelle: bleibt nach dem nächsten Hochladen gleich
    return aus


def namenszeile(namen: list[str]) -> str:
    """Der Satz hinter der Frage; leer ohne Dateien."""
    zeigen = [f"„{n}“ ({LESEN[Path(n).suffix.lower()]})" for n in anzeigenamen(namen) if Path(n).suffix.lower() in LESEN]
    return f"(Dateien in diesem Gespräch, ihr Inhalt kommt aus dem Werkzeug {WERKZEUG}: {', '.join(zeigen)}. Nennt die Frage keine davon beim Namen, ist die passende gemeint.)" if zeigen else ""


def mit_namen(nachrichten: list[dict], stelle: int, zeile: str) -> list[dict]:
    """Dieselben Nachrichten, die Frage der Person (an `stelle`) mit der Namenszeile dahinter. Die übergebene Liste bleibt, wie sie ist: Der Kern prüft seine Antwort gegen die Worte der Person."""
    return [{**m, "content": f"{m['content']}\n\n{zeile}"} if i == stelle else m for i, m in enumerate(nachrichten)]


def aufruf_aus_text(text: str, namen: list[str]) -> tuple[str, dict] | None:
    """(Werkzeug, Argumente) für einen lesenden Aufruf, den das Modell in seinen Text schrieb; None, wenn Aktion oder Datei nicht eindeutig sind."""
    if WERKZEUG not in (text or ""):
        return None
    rest = text[text.index(WERKZEUG):]
    aktion = _LESENDE.search(rest)
    if aktion is None:
        return None
    zeigen = anzeigenamen(namen)
    genannt = [n for n in sorted(zeigen, key=len, reverse=True) if n in rest]
    passend = genannt[:1] or [n for n in zeigen if LESEN.get(Path(n).suffix.lower()) == aktion.group(1)]
    return (WERKZEUG, {"auftrag": json.dumps({"aktion": aktion.group(1), "datei": passend[0]}, ensure_ascii=False)}) if len(passend) == 1 else None


_HOEFLICH = re.compile(r"(?i)^\W*(?:(?:vielen|besten|herzlichen)\s+dank|danke\w*|ok(?:ay)?|alles\s+klar|passt|super|prima|perfekt|tsch(?:ü|ue)ss)\b")
_NOCH_ETWAS = re.compile(r"(?i)\?|\d|\b(?:und|aber|noch|bitte|jetzt|dann|was|w[ie]e?r?|wann|wo\w*|welch\w*|warum|wieviel|schreib\w*|fass\w*|lies|mach\w*|zeig\w*|nenn\w*|sag\w*|gib|erstell\w*|rechn\w*|vergleich\w*|prüf\w*)\b")


def nur_hoeflich(frage: str) -> bool:
    """Ein Dank oder eine Bestätigung ohne neue Bitte („Danke, das reicht mir so.“): Dafür wird keine Datei gelesen. Im Zweifel nein, denn ungelesen erfindet das Modell."""
    return bool(_HOEFLICH.match(frage)) and len(frage.split()) <= 8 and not _NOCH_ETWAS.search(frage)


def vorab(frage: str, namen: list[str]) -> list[tuple[str, dict]]:
    """Die Lese-Aufrufe, die das Programm dem Modell abnimmt: die in der Frage genannten Dateien, sonst alle des Gesprächs, wenn es höchstens drei sind."""
    if nur_hoeflich(frage):
        return []
    lesbar = {n: Path(n).suffix.lower() for n in anzeigenamen(namen) if Path(n).suffix.lower() in LESEN}
    echt, klein = anzeigenamen(namen), frage.casefold()
    genannt = [n for n in lesbar if echt[n].casefold() in klein or (len(Path(n).stem) > 4 and Path(echt[n]).stem.casefold() in klein)]
    if genannt:  # „Stimmen die Preise in rechnung.pdf mit unserer Preisliste überein?“ nennt die zweite Datei mit ihrem Wort
        worte = set(re.findall(r"[a-zäöüß]{5,}", klein))
        genannt = [n for n in lesbar if n in genannt or set(re.findall(r"[a-zäöüß]{5,}", Path(echt[n]).stem.casefold())) & worte]
    ziel = genannt or list(lesbar)
    return [(WERKZEUG, {"auftrag": json.dumps({"aktion": LESEN[lesbar[n]], "datei": n}, ensure_ascii=False)}) for n in ziel] if len(ziel) <= MAX_VORAB else []


def ist_aufruf(text: str) -> bool:
    """Steht im Text ein Werkzeugaufruf statt einer Antwort? Eine Excel-Formel in geschweiften Klammern ist keiner."""
    return bool(_AUFRUF_ALS_TEXT.search(text or "") or re.search(r"<\s*(?:tool_call|function=)", text or "", re.I))


def vom_programm(ordner: Path, auftrag: str, frage: str, text: str, heute: str) -> str:
    """Was das Programm zu einer eben gelesenen Datei sicher weiß, als eigene Zeilen hinter ihrem Inhalt: die Mängel einer Excel-Tabelle mit dem richtigen Wert, die Fristen eines Vertrags, wenn danach gefragt ist. So
    muss das Modell weder im Kopf addieren noch Monate zählen, und der Kern erkennt die Angaben als belegt (23.12.2026: „56.500“ statt 66.450; „keine geprüfte Antwort“ auf „bis wann kündigen?“)."""
    try:
        doc = json.loads(auftrag)
    except ValueError:
        return ""
    if not isinstance(doc, dict) or not str(doc.get("aktion", "")).endswith("_lesen"):
        return ""
    zeilen: list[str] = []
    try:
        if doc["aktion"] == "xlsx_lesen":
            zeilen += [p["text"] for p in excelpruefung.pruefe(ordner / str(doc.get("datei")))["pruefungen"] if not p["ok"]]
        else:
            zeilen += U.fristen_einer_datei(text, heute) if U.fristfrage(frage, text) else []
    except (OSError, ValueError, LookupError, ArithmeticError):  # das Lesen ist gelungen, die Zugabe nicht: dann fehlt nur sie
        return ""
    return "".join(f"\nVom Programm geprüft: {z}" for z in zeilen[:4])


_FOLGT_DARAUS = re.compile(r"(?i)^\W*(?:(?:ok(?:ay)?|gut|super|danke|ja|dann|und|jetzt|bitte)\W+)*(?:schreib|formulier|verfass|entwirf|mach|setz)\w*\b")


def termine_vom_programm(frage: str, vorige: str, texte: list[str], heute: str) -> str:
    """Termine und Fristen, die erst aus Frage und Dateien zusammen folgen (vyvy_core/termine.py): das Zahlungsziel aus der Bestellung mit dem Datum der Rechnung, „noch vor Silvester“ mit der Kündigungsfrist des
    Vertrags. Alle Texte des Zuges zusammen, damit eine zweite Rechnung das Ergebnis verhindert statt es zu verdoppeln. Ein Schreibauftrag, der nur auf die Frage davor verweist („dann schreib sie mir“), meint den Tag aus ihr;
    nennt er selbst eine Zeit, eine Bedingung oder jemand anderen, gilt die Frage davor nicht."""
    unterlagen = "\n\n".join(dict.fromkeys(texte))
    zeilen = termine.zeilen(frage, unterlagen, heute)
    if not zeilen and vorige and _FOLGT_DARAUS.search(frage) and not re.search(r"\d|(?i:\b(?:wenn|falls|doch|statt|nicht|erst|sondern)\b)", frage) and not termine._ZEITWORT.search(frage):
        zeilen = termine.zeilen(vorige, unterlagen, heute)
    return "".join(f"\nVom Programm geprüft: {z}" for z in zeilen)


def gelesene_datei(auftrag: str) -> str:
    """Der Name der Datei, die dieser Auftrag liest; leer bei jedem anderen Auftrag."""
    try:
        doc = json.loads(auftrag)
    except ValueError:
        return ""
    return str(doc.get("datei") or "") if isinstance(doc, dict) and str(doc.get("aktion", "")).endswith("_lesen") else ""


def auftrag_mit_dateinamen(auftrag: str, namen: list[str]) -> str:
    """Der Auftrag des Modells mit dem wirklichen Dateinamen, wenn es den neutralen genannt hat."""
    ersatz = {k: v for k, v in anzeigenamen(namen).items() if k != v}
    if not ersatz:
        return auftrag
    try:
        doc = json.loads(auftrag)
    except ValueError:
        return auftrag
    if isinstance(doc, dict) and doc.get("datei") in ersatz:
        return json.dumps({**doc, "datei": ersatz[doc["datei"]]}, ensure_ascii=False)
    return auftrag


def _zeile_der_karte(name: str, k: dict) -> str:
    felder = [f"{f['bezeichnung']} {f['wert']}" for f in k["felder"]]
    offen = [f"Bitte prüfen: {p['text']}" for p in k["pruefungen"] if not p["ok"]]
    gut = [f"geprüft: {p['text']}" for p in k["pruefungen"] if p["ok"]]
    teile = [t for t in [*offen[:4], *felder, *gut, *k["hinweise"]] if not V.ADDRESSED.search(t)]
    return f"„{name}“ ({k['art']}): " + "; ".join(teile)


def fehlende_karten(verlauf: list[dict], fertig: list[str]) -> list[str]:
    """Die Dateien, deren Karte nicht mehr im Fenster des Kerns steht: Er liest die letzten acht Nachrichten."""
    da = {n for m in verlauf[-8:] for n in m.get("karte") or ()}
    return [n for n in fertig if n not in da]


def verlaufseintrag(karten: list[tuple[str, dict]], namen: list[str]) -> list[dict]:
    """Zwei Nachrichten für das Gespräch: Die Person hat hochgeladen, das Programm hat gelesen. Jede Datei bekommt gleich viel Platz; was fehlt, liest das Werkzeug."""
    if not karten:
        return []
    zeigen = {v: k for k, v in anzeigenamen(namen).items()}
    ende = f"\nDas ist nur ein Auszug. Alles Weitere, zum Beispiel Positionen und Texte, steht in der Datei selbst (Werkzeug {WERKZEUG})."
    kopf = "Das Programm hat beim Hochladen gelesen:"
    platz = (MAX_EINTRAG - len(kopf) - len(ende)) // len(karten) - 1
    zeilen = [z if len(z) <= platz else z[: max(0, platz - 2)].rsplit("; ", 1)[0] + " …" for z in (_zeile_der_karte(zeigen.get(n, n), k) for n, k in karten)]
    return [{"role": "user", "content": "Ich habe eine Datei hochgeladen." if len(karten) == 1 else f"Ich habe {len(karten)} Dateien hochgeladen."}, {"role": "assistant", "content": "\n".join([kopf, *zeilen]) + ende, "karte": [n for n, _ in karten]}]
