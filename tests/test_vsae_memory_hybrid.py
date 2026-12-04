"""Hybrid retrieval against the word-AND baseline on a small German office corpus written by hand (24 passages, 36 questions in five kinds).
The figures describe this corpus only. The kind 'paraphrase' has (almost) no shared word stem on purpose: it shows what no model-free method can find."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vsae.documents import schema as sc  # noqa: E402
from vsae.memory import hybrid  # noqa: E402
from vsae.memory.store import Store  # noqa: E402

PASSAGES = {
    "kuendigung": "Kündigungsfrist: Der Mietvertrag für die Büroräume kann mit einer Frist von drei Monaten zum Quartalsende gekündigt werden.",
    "urlaub": "Urlaubsanträge reichen Mitarbeitende mindestens zwei Wochen vor Beginn bei der Teamleitung ein; die Genehmigung erfolgt per E-Mail.",
    "reise": "Reisekostenabrechnung: Belege für Bahn, Hotel und Verpflegung sind bis zum fünften Werktag des Folgemonats einzureichen.",
    "passwort": "Passwörter müssen mindestens zwölf Zeichen lang sein und werden alle neunzig Tage erneuert. Eine Weitergabe ist untersagt.",
    "backup": "Datensicherung: Das Backup der Dateiablage läuft täglich um 02:00 Uhr auf das Speichergerät im Serverraum.",
    "rechnung": "Eingangsrechnungen werden innerhalb von vierzehn Tagen geprüft; bei Abweichungen von der Bestellung wird der Lieferant schriftlich informiert.",
    "mahnung": "Mahnwesen: Nach dem Zahlungsziel folgt eine Zahlungserinnerung, nach weiteren vierzehn Tagen die erste Mahnung mit Mahngebühr.",
    "inventur": "Die Inventur der Lagerbestände findet jährlich im Dezember statt; Zählprotokolle unterschreiben zwei Personen.",
    "homeoffice": "Homeoffice ist an bis zu zwei Tagen pro Woche möglich, sofern die Erreichbarkeit während der Kernzeit gewährleistet ist.",
    "drucker": "Der Farbdrucker im Flur benötigt Toner der Serie 410; Ersatz bestellt das Sekretariat beim Büromaterial-Lieferanten.",
    "datenschutz": "Datenschutz: Personenbezogene Daten dürfen nur für den vereinbarten Zweck verarbeitet werden; Auskunftsersuchen leitet man an die Datenschutzbeauftragte weiter.",
    "brandschutz": "Brandschutz: Fluchtwege sind freizuhalten, die Sammelstelle befindet sich auf dem Parkplatz hinter dem Gebäude.",
    "besprechung": "Besprechungsräume werden über den gemeinsamen Kalender reserviert; nicht genutzte Reservierungen sind spätestens am Vortag zu stornieren.",
    "angebot": "Angebote bleiben dreißig Tage gültig. Rabatte über zehn Prozent genehmigt die Geschäftsleitung.",
    "schulung": "Schulungsbudget: Pro Mitarbeiterin stehen jährlich 800 Euro für Fortbildungen zur Verfügung, die vorher beantragt werden.",
    "dienstwagen": "Der Dienstwagen wird mit Fahrtenbuch geführt; private Nutzung ist nach Absprache und gegen Pauschale erlaubt.",
    "versicherung": "Die Betriebshaftpflichtversicherung deckt Schäden bei Kunden bis zu fünf Millionen Euro ab.",
    "kassenbuch": "Das Kassenbuch wird arbeitstäglich geführt, Bareinnahmen werden wöchentlich zur Bank gebracht.",
    "onboarding": "Neue Mitarbeitende erhalten am ersten Tag Zugangsdaten, Arbeitsplatzausstattung und eine Einführung durch eine Patin oder einen Paten.",
    "lieferung": "Wareneingang: Lieferungen werden mit dem Lieferschein abgeglichen, Mängel innerhalb von drei Tagen gemeldet.",
    "gehalt": "Gehaltszahlungen erfolgen zum letzten Werktag des Monats; Änderungen der Bankverbindung meldet man schriftlich der Personalstelle.",
    "krank": "Krankmeldung: Ab dem dritten Tag der Arbeitsunfähigkeit ist eine ärztliche Bescheinigung vorzulegen.",
    "archiv": "Aufbewahrung: Buchungsbelege werden zehn Jahre, Geschäftsbriefe sechs Jahre archiviert.",
    "kundenservice": "Kundenanfragen werden innerhalb eines Arbeitstages beantwortet; dringende Fälle leitet die Hotline an die Teamleitung weiter.",
}
QUESTIONS = [
    # exact words
    ("exact", "Wie lang muss ein Passwort sein?", "passwort"), ("exact", "Wann läuft das Backup?", "backup"), ("exact", "Wo ist die Sammelstelle beim Brandschutz?", "brandschutz"),
    ("exact", "Wie lange sind Angebote gültig?", "angebot"), ("exact", "Wie viel Schulungsbudget gibt es?", "schulung"), ("exact", "Wer unterschreibt die Inventur?", "inventur"),
    # inflection and compounds
    ("compound", "Wie lange ist die Frist, wenn ich den Mietvertrag kündigen will?", "kuendigung"), ("compound", "Wann muss ich meinen Urlaub beantragen?", "urlaub"),
    ("compound", "Bis wann sind Reisekosten abzurechnen?", "reise"), ("compound", "Wie lange werden Buchungsbelege aufbewahrt?", "archiv"),
    ("compound", "Was passiert nach der Zahlungserinnerung bei einer Mahnung?", "mahnung"), ("compound", "Darf ich im Home-Office arbeiten?", "homeoffice"),
    ("compound", "Wer reserviert Besprechungszimmer?", "besprechung"), ("compound", "Welche Versicherung zahlt bei Schäden beim Kunden?", "versicherung"),
    ("compound", "Wie melde ich eine Krankheit?", "krank"), ("compound", "Wie werden Gehälter überwiesen?", "gehalt"),
    # typos
    ("typo", "Wie lange ist die Kundigungsfrist fuer das Buero?", "kuendigung"), ("typo", "Wann muss die Rechnnung geprüft sein?", "rechnung"),
    ("typo", "Welcher Tonner gehört in den Farbdrucker?", "drucker"), ("typo", "Wer ist Datenschuzbeauftragte?", "datenschutz"),
    ("typo", "Was steht zum Dienstwagon im Fahrtenbuch?", "dienstwagen"), ("typo", "Wie wird der Wareneingang kontroliert?", "lieferung"),
    # question phrasing with little overlap in surface words
    ("phrasing", "Bis wann muss ich Belege für meine Dienstreise abgeben?", "reise"), ("phrasing", "Wie oft muss ich mein Kennwort ändern?", "passwort"),
    ("phrasing", "Was ist am ersten Arbeitstag für neue Kolleginnen vorgesehen?", "onboarding"), ("phrasing", "Wie schnell antwortet ihr Kunden?", "kundenservice"),
    ("phrasing", "Wohin gehe ich, wenn es brennt?", "brandschutz"), ("phrasing", "Wer gibt Rabatte frei?", "angebot"),
    # paraphrase without a shared word stem: out of reach for a model-free method
    ("paraphrase", "Wie komme ich aus dem Mietverhältnis heraus?", "kuendigung"), ("paraphrase", "Was tun, wenn die Firma mein Geld zu spät anweist?", "gehalt"),
    ("paraphrase", "Wie sichere ich mich gegen Hackerangriffe auf mein Login ab?", "passwort"), ("paraphrase", "Darf ich den Firmenwagen am Wochenende nehmen?", "dienstwagen"),
    ("paraphrase", "Wann kann ich nicht kommen, weil ich krank bin und was brauche ich dafür?", "krank"), ("paraphrase", "Wie viel Geld habe ich für einen Kurs?", "schulung"),
]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    s = Store(tmp_path_factory.mktemp("m") / "m.db")
    for key, text in PASSAGES.items():
        doc = sc.document(key, media_type="text/plain", locale="de-DE", blocks=[sc.block("b1", "paragraph", sc.source(key, paragraph=1), text=text)], sha256=key)
        s.add_document("acme", doc, ["clerk"])
    return s


def rank_of(results, gold):
    for i, r in enumerate(results):
        if r["doc_id"] == gold:
            return i + 1
    return None


def evaluate(store, method):
    out: dict[str, list] = {}
    for kind, question, gold in QUESTIONS:
        out.setdefault(kind, []).append(rank_of(method(question), gold))
    return out


def summary(ranks):
    flat = [r for v in ranks.values() for r in v]
    return {"recall_at_3": round(sum(1 for r in flat if r and r <= 3) / len(flat), 3), "mrr": round(sum(1 / r for r in flat if r) / len(flat), 3),
            "by_kind": {k: round(sum(1 for r in v if r and r <= 3) / len(v), 2) for k, v in ranks.items()}}


def only(store, key):
    """The ranking of one of the two signals alone, taken from the hybrid result."""
    def method(q):
        rows = [r for r in hybrid.search(store, "acme", "clerk", q, limit=100) if r["ranks"][key] is not None]
        return sorted(rows, key=lambda r: r["ranks"][key])
    return method


def test_hybrid_beats_the_word_and_baseline_and_says_where_it_cannot_help(store, capsys):
    baseline = summary(evaluate(store, lambda q: store.search("acme", "clerk", q, limit=5)))
    words = summary(evaluate(store, only(store, "words")))
    grams = summary(evaluate(store, only(store, "ngrams")))
    hyb = summary(evaluate(store, lambda q: hybrid.search(store, "acme", "clerk", q, limit=5)))
    for name, value in (("every word must match (Store.search)", baseline), ("any word, BM25", words), ("character n-grams", grams), ("fused", hyb)):
        print(f"{name:40s} recall@3 {value['recall_at_3']}  MRR {value['mrr']}  {value['by_kind']}")
    assert hyb["recall_at_3"] > baseline["recall_at_3"] + 0.3
    assert hyb["recall_at_3"] >= max(words["recall_at_3"], grams["recall_at_3"]) - 0.03
    for kind in ("exact", "compound", "typo"):
        assert hyb["by_kind"][kind] >= 0.8, (kind, hyb["by_kind"])
    assert hyb["by_kind"]["paraphrase"] <= 0.5  # honest: no shared stems, no model


def test_rules_of_the_store_hold_in_hybrid_search(tmp_path):
    s = Store(tmp_path / "m.db")
    mk = lambda key, text: sc.document(key, media_type="text/plain", locale="de-DE", blocks=[sc.block("b1", "paragraph", sc.source(key, paragraph=1), text=text)], sha256=key)  # noqa: E731
    s.add_document("acme", mk("a", "Geheimprojekt Orion Budget"), ["boss"])
    s.add_document("other", mk("b", "Geheimprojekt Orion Budget"), ["clerk"])
    assert hybrid.search(s, "acme", "clerk", "Orion Budget") == []
    assert [r["doc_id"] for r in hybrid.search(s, "acme", "boss", "Orion Budget")] == ["a"]
    assert [r["doc_id"] for r in hybrid.search(s, "other", "clerk", "Orion Budget")] == ["b"]
    s.delete("acme", "a")
    assert hybrid.search(s, "acme", "boss", "Orion Budget") == []
    assert hybrid.search(s, "acme", "boss", "'; DROP TABLE chunks;-- OR *") == []
    assert s.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 1


def test_the_context_budget_limits_the_returned_text(store):
    full = hybrid.search(store, "acme", "clerk", "Mitarbeitende Frist Belege Tage", limit=10)
    small = hybrid.search(store, "acme", "clerk", "Mitarbeitende Frist Belege Tage", limit=10, max_chars=250)
    assert sum(len(r["text"]) for r in small) <= max(250, len(small[0]["text"])) and len(small) < len(full)
