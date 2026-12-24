"""Quellenpflicht für Rechts-, Steuer- und Fristenauskünfte (DE/AT/CH): eine Antwort zu einem Rechtsthema gibt es nur mit belegter, datierter Quelle aus dem geprüften Bestand, sonst eine ehrliche Ablehnung.

Die Themen stehen als Daten in core/rechtsthemen.json, der Bestand in core/rechtsbestand.json (je Eintrag Land, Text, Quelle, Tag der Lesung). Dieses Modul entscheidet nur:
  - betrifft die Anfrage ein Rechtsthema (und ist sie keine Frage nach dem Inhalt eines eigenen Dokuments)?
  - hat der Bestand dafür eine Quelle im Rechtsraum der Anfrage (genannt, vom Gastgeber eingestellt oder, wenn keiner feststeht, jede treffende)?
Ohne Quelle: Ablehnung mit dem Weg zur amtlichen Fassung. Mit Quelle bekommt eine klare Rechtsfrage den geprüften Wortlaut und sonst nichts (Eigentümer, 24.12.2026): Das Modell wird nicht gefragt, denn seine
Einordnung behauptete auf dem Blindsatz mehr als die Quelle. Berührt eine andere Aufgabe das Recht nur, gehen die Quellen mit Stand an die Antwort (trace["rechtsquellen"])."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import angaben as A

THEMEN = Path(__file__).resolve().parent.parent / "core" / "rechtsthemen.json"
_STAND = re.compile(r"gelesen\s+(\d{2}\.\d{2}\.\d{4})")
LAENDER = {"DE": "Deutschland", "AT": "Österreich", "CH": "die Schweiz"}
AMTLICH = {"DE": "gesetze-im-internet.de", "AT": "ris.bka.gv.at", "CH": "fedlex.admin.ch"}


@dataclass(frozen=True)
class Quelle:
    id: str
    land: str
    quelle: str
    stand: str
    text: str


@dataclass
class Pruefung:
    pflichtig: bool = False
    thema: str = ""
    land: str = ""
    quellen: list[Quelle] = field(default_factory=list)
    gruppe: str = ""  # eine Personengruppe mit eigenen Vorschriften, für die der Bestand nichts hat
    klar: bool = False  # die Person fragt nach der Regel selbst: Es antwortet der Wortlaut, nicht das Modell

    @property
    def fehlt(self) -> bool:
        return self.pflichtig and not self.quellen


@lru_cache(maxsize=1)
def _daten() -> dict:
    d = json.loads(THEMEN.read_text(encoding="utf-8"))
    d["_themen"] = [(t["id"], [re.compile(r"(?<!\w)(?:" + w + ")", re.I) for w in t["woerter"]], [re.compile(m, re.I) for m in t.get("marker", [])]) for t in d["themen"]]
    d["_eigene"] = [re.compile(x, re.I) for x in d["eigene_unterlagen"]]
    d["_gesetz"] = [re.compile(x, re.I) for x in d["gesetz_ausdruecklich"]]
    return d


def stand_von(quelle: str, vorgabe: str = "") -> str:
    m = _STAND.search(quelle)  # the day the text was read; a version date inside the source ("Fedlex Stand 01.01.2025") stays part of the source line
    return m.group(1) if m else vorgabe


def bestand(anfrage: str, land: str = "") -> list[Quelle]:
    """Die geprüften Quellen, die die Anfrage berührt (dieselbe Auswahl wie der Kern: angaben.rechtseintraege), mit Land, Quelle und Tag der Lesung."""
    return [Quelle(e["id"], e["land"], e["quelle"], stand_von(e["quelle"]), e["text"]) for e in A.rechtseintraege(anfrage, land)]


def thema(anfrage: str) -> str:
    """Die Kennung des Rechtsthemas, das die Anfrage berührt, oder leer (auch leer, wenn sie nach dem Inhalt eines eigenen Dokuments fragt)."""
    d = _daten()
    if any(rx.search(anfrage) for rx in d["_eigene"]) and not any(rx.search(anfrage) for rx in d["_gesetz"]):
        return ""  # a question about the content of the person's own document, unless it names the law itself
    for tid, woerter, marker in d["_themen"]:
        if any(w.search(anfrage) for w in woerter) and (not marker or any(m.search(anfrage) for m in marker)):
            return tid
    return ""


def pruefe(anfrage: str, land: str = "", verlauf: str = "", mit_unterlagen: bool = False) -> Pruefung:
    """Die Anfrage gegen Themen und Bestand. `land` ist der Rechtsraum der Anfrage (DE, AT, CH) oder leer. Der Verlauf zählt nur für den Rechtsraum und die Quellen (eine Nachfrage
    „Und in Österreich?“ gehört zum Thema davor), nie als Thema selbst."""
    from . import suche

    anfrage, _, beigabe = anfrage.partition("\n\n„")  # ein § im mitgegebenen Text macht die Frage danach nicht zur Rechtsfrage
    if verlauf and len(anfrage.split()) <= 8 and suche.rechtsraum(anfrage) and not _BEARBEITET.search(anfrage) and rechtsfrage(verlauf, [{}]):  # „Und in Österreich?“ oder nur „Österreich“: dieselbe Frage für ein anderes Land
        anfrage, verlauf = f"{verlauf.splitlines()[-1]}\n{anfrage}", ""
    tid = thema(anfrage) or (thema(verlauf) if verlauf and len(anfrage.split()) <= 8 else "")
    quellen = bestand(f"{verlauf}\n{anfrage}" if verlauf else anfrage, land)
    zusammen = f"{verlauf}\n{anfrage}" if verlauf else anfrage
    if quellen and (m := _EIGENE_REGELN.search(anfrage)) and rechtlich(anfrage) and not any(m[0].lower()[:7] in q.text.lower() for q in quellen):  # „Überstunden“ stehen in keiner Arbeitszeitquelle: Sie deckt die Frage nicht
        quellen, tid = [], tid or "rechtsregel"
    if not quellen and (ohne := A.rechtseintraege(zusammen, land, alle_gruppen=True)) and rechtsfrage(anfrage, ohne):  # eine Regel gibt es im Bestand, aber nicht für die genannte Personengruppe
        gruppe = next((g for e in ohne if (g := A.ungedeckte_gruppe(zusammen, e["text"]))), "")
        return Pruefung(True, "personengruppe" if gruppe else "rechtsregel", land or (ohne[0]["land"] if len({e["land"] for e in ohne}) == 1 else ""), [], gruppe)
    if not quellen and not tid and (_nach_dem_gesetz(anfrage) or not beigabe and (_regelfrage(anfrage) or rechtlich(anfrage))):  # „Welche Kündigungsfrist gilt für Auszubildende?“: kein Thema der Liste, keine Quelle, und das Modell antwortete aus dem Gedächtnis
        return Pruefung(True, "rechtsregel", land, [], A.ungedeckte_gruppe(anfrage, ""))
    laender = {q.land for q in quellen if q.land}
    land = land or (laender.pop() if len(laender) == 1 else "")
    fragt = bool(tid) and bool(_FRAGT.search(anfrage)) and not _BEARBEITET.search(anfrage) and not _TEXT_VERLANGT.search(anfrage)  # „wann verjährt die?“ mit eigenem Datum bleibt eine Rechtsfrage
    klar = not mit_unterlagen and (not beigabe or _nach_dem_gesetz(anfrage)) and bool(quellen) and (fragt or rechtsfrage(anfrage, fuer_antwort(Pruefung(quellen=quellen))))
    return Pruefung(bool(tid), tid, land, quellen, klar=klar)  # a source of the stock travels with the answer even where no topic demands one


def ablehnung(p: Pruefung) -> str:
    wo = LAENDER.get(p.land)
    ort = f" für {wo}" if wo else " für Deutschland, Österreich oder die Schweiz"
    if p.gruppe:
        return (f"Für {p.gruppe} gelten oft eigene Vorschriften, und dafür habe ich{ort} keine geprüfte Quelle. Die allgemeine Regel nenne ich hier nicht, sie könnte für diese Personen falsch sein. Die Vorschriften stehen bei "
                f"{AMTLICH.get(p.land) or 'gesetze-im-internet.de (DE), ris.bka.gv.at (AT) oder fedlex.admin.ch (CH)'}; verbindlich Auskunft geben Ihre Rechtsberatung, die Kammer oder die Arbeitsschutzbehörde.")
    amtlich = AMTLICH.get(p.land) or "gesetze-im-internet.de (DE), ris.bka.gv.at (AT) oder fedlex.admin.ch (CH)"
    return (f"Dazu habe ich{ort} keine geprüfte, datierte Quelle, und ohne eine antworte ich zu Recht, Steuern und Fristen nicht: Gesetze ändern sich, und eine Antwort aus dem Gedächtnis des Sprachmodells "
            f"wäre nicht verlässlich. Die aktuelle Fassung der Vorschrift steht bei {amtlich}; Ihre Rechts- oder Steuerberatung sagt, wie sie in Ihrem Fall gilt. Ich kann gern Fristen und Beträge aus Ihren "
            "Unterlagen heraussuchen oder einen Entwurf für die Rückfrage an Ihre Beratung schreiben.")


def auskunft(p: Pruefung) -> str:
    """Der geprüfte Wortlaut für das Land der Frage; steht das Land nicht fest, die Frage danach."""
    if not p.land:
        return "Das ist in Deutschland, Österreich und der Schweiz verschieden geregelt. Für welches Land gilt Ihre Frage? Nennen Sie es, dann zeige ich Ihnen den geprüften Wortlaut."
    return f"{wortlaut(fuer_antwort(p))}\n\nWie die Vorschrift in Ihrem Fall gilt, beurteile ich nicht. Trifft sie Ihre Frage nicht, habe ich dazu keine geprüfte Quelle."


def fremde_vorschrift(text: str, frage: str, quellen: list[dict]) -> bool:
    """Beruft sich die Antwort auf eine Vorschrift, die weder in der Frage noch in den geprüften Quellen steht? Dann kommt sie aus dem Gedächtnis des Modells."""
    if _BEARBEITET.search(frage):
        return False  # der Text der Person darf jede Vorschrift nennen
    texte = {e["id"]: f"{e['quelle']} {e['text']}" for e in json.loads(A.RECHTSBESTAND.read_text(encoding="utf-8"))["eintraege"]}
    belegt = " ".join([frage, *(texte.get(q["id"], "") for q in quellen)])
    return any(not re.search(rf"(?<![\w.]){re.escape(n)}(?!\w)", belegt) for n in _VORSCHRIFT.findall(text)) or (bool(_VORSCHRIFT.search(text)) and any(g not in belegt for g in _GESETZ.findall(text)))


def fuer_antwort(p: Pruefung) -> list[dict]:
    """Die Quellen mit Stand, wie sie an der Antwort stehen."""
    return [{"id": q.id, "land": q.land, "quelle": q.quelle, "stand": q.stand} for q in p.quellen]


_REGELWORT = (r"(?:kündigungsfrist|kuendigungsfrist|probezeit|verzugszins|mindesturlaub|urlaubsanspruch|entgeltfortzahlung|lohnfortzahlung|aufbewahr|kleinunternehmer|ruhezeit|höchstarbeitszeit|ruhepause|pause|mindestlohn|gewährleistung|"
              r"verjährung|widerruf|mahnpauschale|steuersatz|kündig|kuendig)")
_FRAGT_NACH_REGEL = re.compile(
    rf"(?i)\b(?:darf|dürfen|duerfen|erlaubt|zulässig|zulaessig|verpflichtet|vorgeschrieben|gesetzlich\w*|rechtlich\w*|anspruch)\b|\bsteh(?:t|en)\s+(?:\w+\s+){{1,8}}?zu\b|"
    rf"\b(?:wie\s+(?:lang\w*|hoch|viel\w*)|welche\w*|mit\s+welcher|was\s+(?:gilt|ist))\b[^?.!]{{0,60}}{_REGELWORT}|{_REGELWORT}\w*[^?.!]{{0,40}}\b(?:wie\s+lang\w*|wie\s+hoch|wie\s+viel\w*)")
_BEARBEITET = re.compile(r"(?i)\b(?:übersetz|uebersetz|kürz|kuerz|fass|zusammenfass|korrigier|formulier|schreib|verfass|entwirf|erstell|umschreib|glätt|rechne|berechne)\w*")
_BITTE_ODER_PERSON = re.compile(r"\b[Dd]arf\s+ich\s+(?:um|Sie|dich|kurz|noch|mal)\b|\b(?:hat|hatte|haben|muss|nimmt)\s+(?!ein|der|die|das|jede)(?:Herr|Frau)?\s*[A-ZÄÖÜ][a-zäöüß]+\s+(?:am|im|noch|diese|letzte|gestern|heute|an)\b")
_EIGENE_ZAHLEN = re.compile(r"(?i)\b(?:hat|habe|haben|hatte|sind|waren|gearbeitet|geleistet)\b[^?.!]{0,40}\d|\d[^?.!]{0,40}\b(?:gearbeitet|geleistet|genommen)\b")
_EIGENES_DOKUMENT = re.compile(r"(?i)\b(?:laut|im|(?:in|aus|nach)\s+(?:dem|der|unserem|unserer|meinem|meiner|diesem|dieser|ihrem|ihrer)|(?:unser|mein|dies|ihr)\w*)\s+(?:\w*vertrag|\w*rechnung|angebot|dokument|datei|bescheid|schreiben|protokoll|unterlagen)\w*")


_RECHTSSACHE = (r"(?:probezeit|probemonat|\w*urlaub(?:s\w+)?|ferien|kündigungsfrist|kündig(?:ung|en|t)|\w*verzugszins\w*|zinssatz|gewährleistung\w*|verjähr\w*|aufbewahr\w*|aufheben|aufzuheben|schredder\w*|vernicht\w*|entsorg\w*|(?:mwst|ust|mehrwertsteuer|umsatzsteuer|steuer)-?\s?satz|"
                r"kleinbetragsrechnung\w*|kleinunternehmer\w*|widerruf\w*|widerrufen|\w*pausen?|ruhezeit\w*|\w*arbeitszeit|überstunden\w*|mindestlohn\w*|mutterschutz\w*|elternzeit|karenz\w*|entgeltfortzahlung|lohnfortzahlung|abfertigung|abfindung|sperrfrist|kündigungsschutz|"
                r"nachtarbeit|sonntagsarbeit|vertragsstrafe|dienstverhältnis|arbeitsverhältnis|gesetzlich\w*\s+satz)")
_RECHTSSATZ = re.compile(rf"(?i)(?<!\w){_RECHTSSACHE}(?!\w)")
_FRAGT = re.compile(r"(?i)\bwie\s?(?:lang\w*|viel\w*|hoch|oft)\b|\b(?:ab|bis)\s+wann\b|\bwann\b|\bwelche\w*\b|\bwelcher\b|\bgeht\s+das\b|\bdarf|\bdürfen|\bmuss\b|\bmüssen\b|\berlaubt|\bzulässig|\bzu\?|\bhöchstens\b|\bmindestens\b|\bmaximal\b|\bauf\s+wann\b|\bbis\s+zu\s+welche")
_TEXT_VERLANGT = re.compile(r"(?i)^\W*(?:bitte\s+)?(?:schreib|formulier|verfass|entwirf|erstell|übersetz|kürz|fass|korrigier|antworte)\w*|\b(?:bitte|kannst|könntest)\b[^.?!]*\b(?:schreiben|formulieren|verfassen|übersetzen|kürzen|zusammenfassen|korrigieren)\b|\b(?:mail|brief|schreiben|absage|kündigung)\s+an\b")
_AUS_DOKUMENT = re.compile(r"(?i)\blaut\s+(?!gesetz)|\b(?:im|in\s+(?:der|dem|unser\w*|diese[mr]))\s+(?:\w*vertrag|rechnung|angebot|datei|dokument|bescheid|schreiben|mail|protokoll)\b|\bvertrag\s+(?:mit|von)\b|\brechnung\s+(?:von|nr)\b")
_STEHT_NICHTS = re.compile(r"(?i)\bvertrag\b[^.?!]{0,60}\b(?:nix|nichts|keine)\b|\bvertraglich\s+(?:ist\s+)?(?:nix|nichts)|\bkein\s+tarif")
_EIGENE_SACHE = re.compile(r"(?i)\b(?:mein\w*|ich\s+noch|habe?\s+ich|resturlaub|urlaubsplan|urlaubsantr\w*|eingetragen|kalender|im\s+anhang|angehängt|datei|liste|vereinbart|vereinbarung|betriebsvereinbarung|klausel|unser\w*\s+(?:vertrag|regel\w*)|laut\s+vertrag)\b")


_EIGENE_REGELN = re.compile(r"(?i)(?<!\w)(?:überstunden|abfertigung|abfindung|sperrfrist|kündigungsschutz|nachtarbeit|sonntagsarbeit|mutterschutz|elternzeit|karenz|zusatzurlaub|sonderurlaub|bildungsurlaub|resturlaub|vertragsstrafe|ruhezeit)")


def rechtlich(anfrage: str) -> bool:
    """Fragt die Person nach einer Rechtsregel, gleich ob ein Thema oder eine Quelle dafür bekannt ist? Die Themenliste und die Wörter des Bestands erkannten auf einem fremden Satz nur 9 von 18 Rechtsfragen (24.12.2026); der Rest
    kam aus dem Gedächtnis des Modells, viermal falsch. Ein mitgeschickter Text, ein eigenes Dokument, ein Schreibauftrag und die eigenen Daten gehören nicht dazu."""
    from . import suche

    worte = anfrage.split("\n\n„")[0]
    if worte != anfrage or not _RECHTSSATZ.search(worte) or not _FRAGT.search(worte):
        return False
    if re.search(r"(?i)steuer-?\s?satz|mwst-?\s?satz", worte) and not re.search(r"(?i)\b(?:für|auf|drauf|bei|beim|gehört)\b", worte):
        return False  # „Wie hoch ist der Umsatzsteuersatz in Deutschland?“ beantwortet das Programm aus seiner Tabelle (angaben.UMSATZSTEUER)
    if _TEXT_VERLANGT.search(worte) or _BITTE_ODER_PERSON.search(worte):
        return False
    if (_EIGENE_SACHE.search(worte) or _AUS_DOKUMENT.search(worte)) and not re.search(r"(?i)\bgesetz", worte) and not _STEHT_NICHTS.search(worte):
        return False
    return bool(suche.rechtsraum(worte) or _ALLGEMEIN.search(worte) or A.ungedeckte_gruppe(worte, ""))


_REGEL_GEFRAGT = re.compile(rf"(?i)\b(?:wie\s+(?:lang\w*|hoch|viel\w*)|welche\w*|mit\s+welcher|was\s+(?:gilt|ist))\b[^?.!]{{0,60}}(?<!\w){_REGELWORT.removesuffix("|kündig|kuendig)")})")


_VORSCHRIFT = re.compile(r"(?:§+|\bArt\.|\bArtikel)\s*(\d+[a-z]?)\b")
_GESETZ = re.compile(r"\b(?=\w*[a-zäöü])(?:[A-ZÄÖÜ][a-zäöü]{0,5}){1,5}G\b|\b(?:[A-ZÄÖÜ]{3,6}G|AZG|BGB|HGB|ABGB|UGB|ZGB|OR|AO|SGB|StGB|DSGVO)\b")


def _nach_dem_gesetz(anfrage: str) -> bool:
    """„Wie lange müssen wir ihn laut Gesetz noch behalten?“: Die Person verlangt ausdrücklich die Rechtslage, und keinen Text."""
    worte = anfrage.split("\n\n„")[0]
    return any(rx.search(worte) for rx in _daten()["_gesetz"]) and bool(_FRAGT.search(worte)) and not _BEARBEITET.search(worte) and not _TEXT_VERLANGT.search(worte)


_ALLGEMEIN = re.compile(r"(?i)\b(?:in|nach)\s+(?:deutschland|österreich|der\s+schweiz)\b|\b(?:deutsch|österreichisch|schweizer)\w*\s+recht|\bgesetz|\b\w*(?:arbeitnehmer|arbeitgeber|angestellte|mitarbeiter|beschäftigte|arbeiter|vertreter|aushilfe|minijobber|praktikant|werkstudent|"
                        r"freelancer|selbst[sä]ndige|unternehmer|verbraucher|mieter|pächter|gesellschafter)\w*\b|\bprobezeit\b")


def _regelfrage(anfrage: str) -> bool:
    """Fragt die Person nach dem Inhalt einer Rechtsregel, ohne eigenes Dokument, eigene Zahlen oder einen Schreibauftrag? „Welche Kündigungsfrist gilt bei Huber & Co?“ meint den eigenen Vertrag; eine Regel ist es erst mit einem
    Land, einem Personenkreis oder dem Gesetz."""
    return bool(_REGEL_GEFRAGT.search(anfrage)) and bool(_ALLGEMEIN.search(anfrage) or A.ungedeckte_gruppe(anfrage, "")) and not any(rx.search(anfrage) for rx in (_BEARBEITET, _EIGENE_ZAHLEN, _BITTE_ODER_PERSON, _EIGENES_DOKUMENT)) and not any(rx.search(anfrage) for rx in _daten()["_eigene"])


def rechtsfrage(anfrage: str, quellen: list[dict], mit_unterlagen: bool = False) -> bool:
    """Fragt die Person klar nach einer Regel, und nicht nach einer Rechnung, einem Text oder ihrem eigenen Dokument? Nur dann steht der geprüfte Wortlaut vor der Antwort. Der Bestand trifft schon auf Wörter wie
    „Arbeitszeit“ zu; im Zweifel bleibt es bei der Quellenzeile darunter."""
    if _BEARBEITET.search(anfrage) or _EIGENE_ZAHLEN.search(anfrage) or _BITTE_ODER_PERSON.search(anfrage) or not quellen:
        return False
    if thema(anfrage) or rechtlich(anfrage) or any(rx.search(anfrage) for rx in _daten()["_gesetz"]):
        return True
    return not mit_unterlagen and not _EIGENES_DOKUMENT.search(anfrage) and bool(_FRAGT_NACH_REGEL.search(anfrage))


def wortlaut(quellen: list[dict], hoechstens: int = 3) -> str:
    """Der geprüfte Text der Quellen, wie er im Bestand steht, höchstens `hoechstens` in der Reihenfolge des Bestands: Er steht vor der Antwort des Modells, weil dieses beim Umformulieren Absätze vermischen kann
    (23.12.2026: „zwei Wochen zum 15. oder zum Ende eines Kalendermonats“ für die Probezeit)."""
    texte = {e["id"]: e["text"] for e in json.loads(A.RECHTSBESTAND.read_text(encoding="utf-8"))["eintraege"]}
    zeilen = [f"- {texte[q['id']]} ({q['quelle'].split(', gelesen')[0]}, Stand {q['stand']})" for q in [q for q in quellen if q["id"] in texte][:hoechstens]]
    return "Geprüfter Wortlaut, nicht von der KI formuliert:\n" + "\n".join(zeilen) if zeilen else ""


def fusszeile(quellen: list[dict]) -> str:
    """Eine Zeile für die Anzeige: „Quelle: § 622 BGB, gesetze-im-internet.de (Stand 18.12.2026)“; leer ohne Quellen."""
    if not quellen:
        return ""
    return "Quelle: " + "; ".join(f"{q['quelle'].split(', gelesen')[0]} (Stand {q['stand']})" for q in quellen)
