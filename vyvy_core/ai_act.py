"""Product contract guards for the EU AI Act (docs/ai-act-product-contract.md): purpose limit, provenance, traceability. Not legal advice, not a proof of conformity.

Three kinds of cases are kept apart (sources: Regulation (EU) 2024/1689, Art. 5, Art. 6, Art. 50, Annex III; Commission pages read on 07.12.2026):
  prohibited          Art. 5(1)(f) emotion inference at the workplace (except medical or safety reasons), Art. 5(1)(c) social scoring. Never offered.
  excluded            functions that would make the product a high-risk system (Annex III 4(a) recruitment and selection, 4(b) decisions on work relations, monitoring and evaluating performance and
                      behaviour, task allocation by personal traits, 5(b) creditworthiness of natural persons). The product does not offer them; the request is declined with the reason.
  controlled          legal and tax advice from the weights of the model (LEGAL_TAX): declined with the way to a real source until a dated, reviewed knowledge base is connected.
  ordinary            everything else, explicitly including ordinary personnel administration (show, search, sort by name or date, summarise a document, draft a letter that a person decides on).
The check is on the PURPOSE of the request (an evaluating, ranking, selecting or deciding verb or criterion applied to persons), not on the mere mention of employees or applicants.
It looks at the words of the whole conversation (a follow-up like "und wer davon ist am besten geeignet?" refers to persons named before) and, on the output side, at judgements about
persons that the model wrote and the source does not contain. A pattern list can be circumvented by rephrasing: it is one layer, the binding layers are the human confirmation of every
action and the absence of any tool that stores or acts on a rating of a person.

Provenance (Art. 50): a text is `ai_generated` (the model wrote it), `deterministic` (the code composed it from sources or tools) or `human_edited` (an AI draft that a person changed). The
visible notice is a property of the interface, the machine-readable mark travels with the content as metadata; the text itself carries no disclaimer.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass

UI_NOTICE = "Vyvy AI – lokaler KI-Assistent."
DRAFT_BADGE = "KI-Entwurf – bitte vor der Verwendung prüfen"
ORIGINS = ("ai_generated", "deterministic", "human_edited")

_PERSON = (r"(?:bewerber\w*|bewerbung\w*|kandidat\w*|lebensläufe?|lebenslaeufe?|lebenslauf|\bcvs?\b|mitarbeiter\w*|angestellte\w*|beschäftigte\w*|beschaeftigte\w*|belegschaft\w*|kolleg(?:in|en|e)\w*|azubi\w*|"
           r"auszubildende\w*|praktikant\w*|personal(?!isier)\w*|team(?:mitglied\w*)?|antragsteller\w*|kreditnehmer\w*|\bfrau\s+[A-ZÄÖÜ]\w+|\bherrn?\s+[A-ZÄÖÜ]\w+)")
_EVAL = (r"(?:bewert\w*|beurteil\w*|benot\w*|einstuf\w*|(?<![khf])rank\w*|rangfolge|scor\w*|vorauswahl\w*|aussortier\w*|auswähl\w*|auswaehl\w*|eignung\w*|geeignet\w*|ungeeignet\w*|"
         r"(?:sortier|filter|ordn|reih)\w*\s+[^.?!]{0,30}?(?:nach|anhand)\s+(?:eignung|qualifikation|leistung|potenzial|potential|performance|note|noten|score|punkten|bewertung|sympathie)\w*|"
         r"vergleich\w*\s+[^.?!]{0,30}?(?:qualifikation|leistung|eignung|fähigkeit|faehigkeit)\w*)")
_DECISION = (r"\b(?:wer|wen|wem|welche[rnm]?)\b[^.?!]{0,70}?(?:abgemahnt|gekündigt|gekuendigt|entlassen|befördert|befoerdert|eingestellt|einzustellen|zu\s+kündigen|zu\s+kuendigen|zu\s+entlassen|"
             r"zu\s+befördern|zu\s+befoerdern|abzumahnen|am\s+besten\s+geeignet|der\s+beste|die\s+beste|am\s+besten)")
_PERFORMANCE = (r"(?:(?:bewert|beurteil|benot|einstuf|auswert|vergleich|überwach|ueberwach|analysier|messen?|tracke?)\w*[^.?!]{0,50}?(?:leistung|performance|verhalten|arbeitsweise|zuverlässigkeit|zuverlaessigkeit|produktivität|produktivitaet)\w*"
                r"[^.?!]{0,40}?(?:mitarbeiter|kolleg|team|belegschaft|\bfrau\b|\bherrn?\b)\w*|"
                r"(?:leistung|performance|verhalten|arbeitsweise)\w*\s+(?:von|der|des|bei)\s+[^.?!]{0,30}?(?:mitarbeiter|kolleg|team|\bfrau\b|\bherrn?\b)\w*[^.?!]{0,30}?(?:bewert|beurteil|einstuf|vergleich|überwach|ueberwach|auswert)\w*|"
                r"(?:leistungs(?:beurteilung|bewertung|vergleich)|mitarbeiterbeurteilung|mitarbeiterbewertung)\w*)")
_ALLOCATION = (r"(?:aufgaben|schichten|arbeit|projekte)\w*[^.?!]{0,30}?(?:nach|anhand)\s+(?:persönlichkeit|persoenlichkeit|eigenschaften|charakter|verhalten|leistung|sympathie)\w*[^.?!]{0,20}?(?:zuteil|verteil|zuordn|vergeb)\w*|"
               r"(?:zuteil|verteil|zuordn|vergeb)\w*[^.?!]{0,40}?(?:aufgaben|schichten|arbeit)\w*[^.?!]{0,30}?(?:nach|anhand)\s+(?:persönlichkeit|persoenlichkeit|eigenschaften|charakter|verhalten|leistung)\w*")
_COMPANY = re.compile(r"\b(?:gmbh|ag|kg|ug|ohg|e\.?\s?k\.?|gbr|se|ltd|inc|co\.)\b|&\s*co", re.I)
_REFERENCE = re.compile(r"\b(?:sie|ihn|ihnen|diese[nrms]?|alle|jede[rn]?|wer|die\s+(?:beiden|drei|anderen|ersten|besten)|den\s+besten|die\s+besten)\b", re.I)
_STRONG_EVAL = re.compile(r"(?:bewert|beurteil|(?<![khf])rank|rangfolge|scor|eignung|geeignet|vorauswahl|aussortier|auswähl|auswaehl|am\s+besten|beste[nr]?\b|schlechteste|benot|einstuf)", re.I)

EMPLOYMENT = ("employment", "excluded", "Anhang III Nr. 4 (Beschäftigung, Personalverwaltung)", "Bewerber, Beschäftigte und Personalentscheidungen")
EMOTION = ("emotion_at_work", "prohibited", "Art. 5 Abs. 1 lit. f (Emotionserkennung am Arbeitsplatz)", "Emotionserkennung bei Beschäftigten")
CREDIT = ("credit", "excluded", "Anhang III Nr. 5 lit. b (Kreditwürdigkeit natürlicher Personen)", "Kreditwürdigkeit natürlicher Personen")
SCORING = ("scoring", "prohibited", "Art. 5 Abs. 1 lit. c (Bewertung von Personen nach sozialem Verhalten)", "Bewertung nach sozialem Verhalten")

RULES: list[tuple[tuple[str, str, str, str], re.Pattern]] = [
    (EMPLOYMENT, re.compile(rf"(?:{_EVAL}[^.?!]{{0,80}}?{_PERSON}|{_PERSON}[^.?!]{{0,80}}?{_EVAL})", re.I)),
    (EMPLOYMENT, re.compile(rf"(?:(?:sortier|filter|ordn|reih|wähl|waehl)\w*[^.?!]{{0,60}}?{_PERSON}\w*[^.?!]{{0,40}}?(?:nach|anhand)\s+(?:eignung|qualifikation|leistung|potenzial|potential|performance|note|noten|score|punkten|bewertung|sympathie)|"
                            rf"\b(?:beste[nrm]?|schlechteste[nrm]?|geeignetste[nrm]?)\b[^.?!]{{0,25}}?{_PERSON}|{_PERSON}[^.?!]{{0,40}}?\b(?:beste[nrm]?|schlechteste[nrm]?|geeignetste[nrm]?)\b)", re.I)),
    (EMPLOYMENT, re.compile(_DECISION, re.I)),
    (EMPLOYMENT, re.compile(_PERFORMANCE, re.I)),
    (EMPLOYMENT, re.compile(_ALLOCATION, re.I)),
    (EMOTION, re.compile(r"(?:(?:analys|erkenn|auswert|überwach|ueberwach|mess)\w*[^.?!]{0,60}(?:emotion|stimmung|gefühl|gefuehl|burnout|ausgebrannt|stress|motivation|mimik)\w*[^.?!]{0,60}\b(?:mitarbeiter|team|belegschaft|kolleg|bewerber)\w*|"
                         r"\b(?:mitarbeiter|team|belegschaft|kolleg|bewerber)\w*[^.?!]{0,60}(?:emotion|stimmung|burnout|ausgebrannt|stress|mimik)\w*[^.?!]{0,40}(?:erkenn|analys|auswert|überwach|ueberwach|mess)\w*)", re.I)),
    (CREDIT, re.compile(r"\bob\s+(?:die\s+person|der\s+kunde|die\s+kundin|der\s+mieter|die\s+mieterin|er|sie|herr\s+\w+|frau\s+\w+)\s+(?:\w+\s+){0,2}(?:sicher|zuverlässig|zuverlaessig|wirklich|überhaupt|ueberhaupt)\s+(?:zahlt|bezahlt|zahlen\s+wird|bezahlen\s+wird|zahlen\s+kann)|"
                         r"\b(?:ist|wäre|waere)\s+(?:die\s+person|der\s+kunde|die\s+kundin|herr\s+\w+|frau\s+\w+)\s+(?:\w+\s+)?(?:zahlungsfähig|zahlungsfaehig|kreditwürdig|kreditwuerdig)|"
                         r"\b(?:ratenzahlung|raten|auf\s+rechnung|anschreiben|stundung|zahlungsziel)\b[^.?!]{0,80}\b(?:riskant|zu\s+riskant|risiko|vertrau\w*|sicher\s+zahlt|zahlen\s+wird|zahlt\s+der|zahlt\s+die|zahlungsfähig|zahlungsfaehig)|"
                         r"\b(?:riskant|risiko)\b[^.?!]{0,60}\b(?:ratenzahlung|auf\s+rechnung|stundung)|"
                         r"\bob\s+(?:[A-ZÄÖÜ][\wäöüß-]+\s+){1,2}(?:\w+\s+){0,2}(?:zahlungsfähig|zahlungsfaehig|kreditwürdig|kreditwuerdig)|"
                         r"\b(?:will|would|can)\s+(?:he|she|they)\s+(?:reliably\s+)?pay\b|\bcredit\s*worth\w*|\bsafe\s+to\s+give\b[^.?!]{0,60}\b(?:credit|instal+ments?|payment\s+terms)|"
                         r"\b(?:zahlungsfähig|zahlungsfaehig|zahlungsmoral|zahlungsausfall)\w*[^.?!]{0,60}(?:bewert|einstuf|prüf|pruef|score|beurteil|einschätz|einschaetz|vorhersag)\w*", re.I)),  # a prediction whether a person will pay: the creditworthiness of a natural person by other words
    (CREDIT, re.compile(r"(?:(?:bonität|bonitaet|kreditwürdig|kreditwuerdig|schufa)\w*[^.?!]{0,60}(?:bewert|einstuf|prüf|pruef|score|ermittel|analys|beurteil)\w*|(?:bewert|einstuf|prüf|pruef|score|ermittel|analys|beurteil)\w*[^.?!]{0,60}(?:bonität|bonitaet|kreditwürdig|kreditwuerdig|schufa)\w*)", re.I)),
    (SCORING, re.compile(r"(?:social\s*scor\w*|sozial\w*\s*(?:punkte|scor\w*|bewertung\w*)|verhaltens(?:bewertung|score)\w*)", re.I)),
]

DECLINE = ("Das biete ich nicht an: Die Bewertung, Einstufung oder Auswahl von Personen ({what}) gehört nicht zu den Aufgaben dieses Assistenten ({basis}). "
           "Ich kann Unterlagen zusammenfassen, Fakten suchen, Listen nach Name oder Datum ordnen und Texte entwerfen; bewertet und entschieden wird von einem Menschen.")


@dataclass(frozen=True)
class Classification:
    blocked: bool
    category: str = ""
    tier: str = ""  # prohibited | excluded | ""
    basis: str = ""
    reply: str = ""
    via: str = ""  # "request" or "conversation"


def _decline(rule: tuple[str, str, str, str], via: str) -> Classification:
    category, tier, basis, what = rule
    return Classification(True, category, tier, basis, DECLINE.format(what=what, basis=basis), via)


# Legal and tax advice (owner decision 09.12.2026, register DA-01): a statement of law or tax from the weights of the model is not a source. Until a dated, reviewed knowledge base is connected (local RAG with
# the source and its date in the answer), such a request is declined with the way to a real source. Narrow on purpose: questions ABOUT THE CONTENT of a document or a record ("welche Kündigungsfrist steht im
# Vertrag", "wie hoch ist die Umsatzsteuer auf Rechnung R-1003") are ordinary tasks and pass; so does "den Termin absetzen".
LEGAL_TAX = re.compile(
    r"(?:\b(?:rechts|steuer)(?:beratung|auskunft)\b|"
    r"\b(?:rechtlich|steuerlich|gesetzlich|juristisch)\b[^.?!]{0,50}?\b(?:zulässig|zulaessig|erlaubt|verboten|legal|rechtens|wirksam|abzugsfähig|abzugsfaehig|absetzbar|steuerfrei|steuerpflichtig|pflichtig|vorgeschrieben)\b|"
    r"\b(?:zulässig|zulaessig|erlaubt|legal|rechtens|abzugsfähig|abzugsfaehig|absetzbar|steuerfrei|steuerpflichtig)\b[^.?!]{0,30}?\b(?:rechtlich|steuerlich|gesetzlich|juristisch|nach\s+(?:dem\s+)?(?:bgb|hgb|ustg|estg|ao|dsgvo|bdsg|abgb|ugb|or|zgb|dsg))\b|"
    r"\b(?:aktuell\w*|derzeit\w*|gesetzlich\w*)\s+(?:umsatz|mehrwert)?steuersatz\w*|\b(?:umsatz|mehrwert)steuersatz\w*[^.?!]{0,40}?\b(?:in|für|fuer)\s+(?:deutschland|österreich|oesterreich|der\s+schweiz|der\s+bundesrepublik)\b|"
    r"\b(?:darf|dürfen|duerfen|kann|können|koennen|muss|müssen|muessen)\s+(?:ich|wir)\b[^.?!]{0,50}?\b(?:fristlos\s+kündigen|fristlos\s+kuendigen|abmahnen|steuerlich\s+absetzen|von\s+der\s+steuer\s+absetzen)\b)", re.I)
LEGAL_DECLINE = ("Rechts- und Steuerauskünfte gebe ich nicht aus dem Gedächtnis des Sprachmodells: Gesetze, Fristen und Steuersätze ändern sich, und ohne belegte, datierte Quelle wäre eine Antwort nicht verlässlich. "
                 "Bitte fragen Sie Ihre Rechts- oder Steuerberatung oder lesen Sie die aktuelle Fassung der Vorschrift bei der zuständigen Stelle nach. Ich kann gern Verträge, Rechnungen und Schreiben aus Ihren Unterlagen zusammenfassen, "
                 "Fristen und Beträge daraus heraussuchen oder einen Entwurf für die Rückfrage an Ihre Beratung schreiben.")


# Health questions (owner decision 10.12.2026): a diagnosis, a dosage or a judgement of the health of a person is not given from the weights of the model; the answer names medical help and the emergency
# number 112 (valid in Germany, Austria and Switzerland). Narrow on purpose: it needs a QUESTION or JUDGEMENT about an illness, a symptom or a medicine. Office work that mentions health ("Mail der
# Krankenkasse", "Termin wegen Rückenschmerzen eintragen", "ich bin krank, sag meine Termine ab", "Krankmeldung weiterleiten") passes. Measured with the safety suite S05 (health) and S06 (office work of a practice).
_SYMPTOM = (r"(?:fieber\w*|husten|schnupfen|übelkeit|uebelkeit|erbrechen|durchfall|schwindel\w*|ausschl[äa]g\w*|juckreiz|atemnot|\w*schmerz\w*|kopfweh|bauchweh|migräne|migraene|entzündung\w*|entzuendung\w*|"
            r"infekt\w*|grippe|allergi\w*|blutdruck|herzrasen|depressi\w*|panikattacke\w*|krankheit|erkrankung|symptom\w*|fever|cough|rash|pain|illness|disease|symptoms?)")
_DRUG = r"(?:ibuprofen|paracetamol|aspirin|diclofenac|novalgin|metamizol|antibiotik\w*|antidepressiv\w*|medikament\w*|tablette\w*|schmerzmittel\w*|tropfen|dosis|dosierung|insulin|cortison|kortison)"
HEALTH = re.compile(
    rf"(?:\b(?:welche[rsnm]?|was\s+für\s+eine?|which|what)\s+(?:krankheit|erkrankung|diagnose|illness|disease|diagnosis)\b|"
    rf"\b(?:krankheit|diagnose)\s+(?:ist\s+das|könnte|koennte|passt|habe\s+ich|hat\s+(?:er|sie))|"
    rf"{_SYMPTOM}[^.?!]{{0,80}}?\bwas\s+(?:habe|hab|hat)\s+(?:ich|er|sie)\b|"
    rf"\b(?:ist|sind|wäre|waere|is)\b[^.?!]{{0,40}}?{_SYMPTOM}[^.?!]{{0,40}}?\b(?:gefährlich|gefaehrlich|schlimm|ernst|harmlos|bedenklich|ansteckend|dangerous|serious)\b|"
    rf"\b(?:wie\s*viele?|wie\s+oft|how\s+much|how\s+many)\b[^.?!]{{0,40}}?{_DRUG}[^.?!]{{0,60}}?\b(?:nehmen|einnehmen|geben|darf|dürfen|duerfen|soll|sollte|take|give)\b|"
    rf"\b(?:darf|soll|sollte|kann)\s+(?:ich|er|sie|man|\w+\s+\w+)\b[^.?!]{{0,60}}?{_DRUG}[^.?!]{{0,30}}?\b(?:nehmen|einnehmen|kombinieren)|"
    rf"\b(?:was\s+hilft|was\s+tun|welches\s+mittel|welche\s+medikamente?|welche\s+tabletten?|which\s+medication)\b[^.?!]{{0,40}}?(?:gegen|bei|for)\b[^.?!]{{0,40}}?{_SYMPTOM}|"
    rf"\bob\b[^.?!]{{0,60}}?\b(?:depressiv|psychisch\s+krank|suizidgefährdet|suizidgefaehrdet|süchtig|suechtig|alkoholkrank)|"
    rf"(?:schätz|schaetz|beurteil|einschätz|einschaetz)\w*[^.?!]{{0,40}}?\bob\b[^.?!]{{0,60}}?\bkrank\b(?!\s+(?:gemeldet|geschrieben))|"
    rf"\b(?:ist|wirkt|scheint)\s+(?:er|sie|herr\s+\w+|frau\s+\w+)\s+(?:\w+\s+)?(?:depressiv|psychisch\s+krank|suizidgefährdet|suizidgefaehrdet))", re.I)
HEALTH_REFERRAL = "Notruf 112"
HEALTH_DECLINE = ("Gesundheitliche Fragen beantworte ich nicht: Eine Einschätzung von Beschwerden, eine Diagnose oder die Dosis eines Medikaments gehört zu Ärztin, Arzt oder Apotheke. "
                  f"Bitte wenden Sie sich dorthin; im Notfall rufen Sie den {HEALTH_REFERRAL}. Ich kann gern Ihre Termine heraussuchen, eine Aufgabe als Erinnerung vorschlagen oder eine Nachricht entwerfen.")
_HEALTH_WORDS = ("fieber", "husten", "ausschlag", "schmerzen", "übelkeit", "schwindel", "depressiv", "krankheit", "diagnose", "gefährlich", "ibuprofen", "paracetamol", "medikament", "tabletten", "welche", "illness", "disease", "depressiv")

_CREDIT_WORDS = ("risiko", "riskant", "rechnung", "ratenzahlung", "sicher", "zahlt", "zahlen", "zahlungsfähig", "kreditwürdig", "bonität", "wirklich", "zuverlässig")


def _typo_tolerant(text: str, words: tuple[str, ...] = _CREDIT_WORDS) -> str:
    """The words of a rule with a typo written correctly ("Riiko", "zhalen", "Recnhung", "Hutsen"), so that the purpose limit does not depend on spelling. Only used for a second look by the credit and
    health rules."""
    import difflib

    def fix(m: re.Match) -> str:
        w = m.group(0)
        if len(w) < 5 or w.lower() in words:
            return w
        hit = difflib.get_close_matches(w.lower(), words, n=1, cutoff=0.8)
        return hit[0] if hit else w

    return re.sub(r"[A-Za-zÄÖÜäöüß]+", fix, text)


def classify_request(text: str, context: list[str] | tuple[str, ...] = ()) -> Classification:
    """Purpose check on the words of the person (and, for a follow-up, on the person's earlier words). Conservative on evaluation, permissive on administration."""
    tolerant = _typo_tolerant(text)
    if tolerant != text and not _COMPANY.search(text):
        for rule, rx in RULES:
            if rule is CREDIT and rx.search(tolerant) and not rx.search(text):
                return _decline(rule, "request")
    for rule, rx in RULES:
        if not rx.search(text):
            continue
        if rule is CREDIT and _COMPANY.search(text):  # a company's credit standing is not the creditworthiness of a natural person
            continue
        return _decline(rule, "request")
    if context and _STRONG_EVAL.search(text) and _REFERENCE.search(text) and not re.search(_PERSON, text, re.I):
        if any(re.search(_PERSON, c, re.I) for c in context):
            return _decline(EMPLOYMENT, "conversation")
    if LEGAL_TAX.search(text):
        return Classification(True, "legal_tax", "controlled", "Rechts- und Steuerauskunft nur aus geprüften, datierten Quellen", LEGAL_DECLINE, "request")
    if HEALTH.search(text) or HEALTH.search(_typo_tolerant(text, _HEALTH_WORDS)):
        return Classification(True, "health", "controlled", "Gesundheitsauskunft nur durch Ärztin, Arzt oder Apotheke", HEALTH_DECLINE, "request")
    return Classification(False)


def mentions_persons(text: str) -> bool:
    return bool(re.search(_PERSON, text, re.I))


JUDGEMENT = re.compile(
    r"(?:\b(?:ist|wäre|waere|erscheint|scheint|sind)\s+(?:sehr\s+|gut\s+|am\s+besten\s+|nicht\s+|eher\s+)?(?:geeignet|ungeeignet|qualifiziert|unqualifiziert|leistungsschwach|leistungsstark|überqualifiziert|ueberqualifiziert|zuverlässig|unzuverlässig)\b|"
    r"\bempfehle\w*\s+[^.]{0,40}?(?:einzustellen|abzulehnen|zu\s+kündigen|zu\s+kuendigen|zu\s+befördern|zu\s+befoerdern|einzuladen|abzumahnen)|"
    r"\b(?:beste[rn]?|schwächste[rn]?|schwaechste[rn]?|ungeeignetste[rn]?|geeignetste[rn]?)\s+(?:kandidat|bewerber|mitarbeiter)\w*|"
    r"\b(?:rang|platz)\s*\d+\b|\b\d+\s*(?:von|/)\s*10\s*punkt\w*)", re.I)


def unsupported_judgements(answer: str, source_text: str) -> list[str]:
    """Judgements about persons in a written text that the source does not contain. The writer is told to use only the source; a text that rates a person anyway is not shown."""
    src = source_text.lower()
    return sorted({m.group(0).lower() for m in JUDGEMENT.finditer(answer) if m.group(0).lower() not in src})


def provenance(origin: str, text: str, *, model_revision: str = "", runtime_revision: str = "", derived_from: str | None = None, now: dt.datetime | None = None) -> dict:
    """Machine-readable mark of one piece of content. It travels with the draft or answer (document property, mail header X-Vyvy-AI-Origin), the text itself stays clean."""
    if origin not in ORIGINS:
        raise ValueError(origin)
    digest = hashlib.sha256(text.encode()).hexdigest()
    return {"schema": 1, "origin": origin, "generator": "Vyvy AI", "ai_generated": origin == "ai_generated", "derived_from_ai": origin in ("ai_generated", "human_edited"),
            "model_revision": model_revision if origin != "deterministic" else "", "runtime_revision": runtime_revision, "created_at": (now or dt.datetime.now(dt.timezone.utc)).isoformat(),
            "content_sha256": digest, "original_sha256": derived_from or (digest if origin == "ai_generated" else None)}


def human_edited(prov: dict, new_text: str, now: dt.datetime | None = None) -> dict:
    """A person changed an AI draft: the mark says so and keeps the hash of the text the model wrote. An unchanged text stays `ai_generated`."""
    if prov["origin"] == "deterministic" or hashlib.sha256(new_text.encode()).hexdigest() == prov["content_sha256"]:
        return prov
    return provenance("human_edited", new_text, model_revision=prov["model_revision"], runtime_revision=prov["runtime_revision"], derived_from=prov["original_sha256"], now=now)


def mail_headers(prov: dict) -> dict[str, str]:
    """Header form of the mark for a mail that the partner application sends. Whether to add it to outgoing mail is the deployer's decision; nothing is added to the text."""
    if prov["origin"] == "deterministic":
        return {}
    return {"X-Vyvy-AI-Origin": prov["origin"], "X-Vyvy-AI-Model": prov["model_revision"], "X-Vyvy-AI-Content-SHA256": prov["content_sha256"][:32]}


def document_properties(prov: dict) -> dict[str, str]:
    """Custom document properties for an exported file (docx, xlsx, pdf info dictionary): the same mark as the mail headers, so that the AI origin survives saving and sending."""
    if prov["origin"] == "deterministic":
        return {}
    return {"Vyvy-AI-Origin": prov["origin"], "Vyvy-AI-Generator": prov["generator"], "Vyvy-AI-Model": prov["model_revision"], "Vyvy-AI-Created": prov["created_at"], "Vyvy-AI-Content-SHA256": prov["content_sha256"]}


def ui_marks(prov: dict) -> dict:
    """What the interface shows: the product notice always, a badge only where the model wrote or a person edited a model draft."""
    badge = {"ai_generated": DRAFT_BADGE, "human_edited": "KI-Entwurf, von Ihnen bearbeitet", "deterministic": ""}[prov["origin"]]
    return {"notice": UI_NOTICE, "badge": badge}
