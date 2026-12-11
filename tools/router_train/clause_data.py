#!/usr/bin/env python3
"""Training data for the CLAUSE ROLE classifier: is a sentence of a longer request a work REQUEST, CHATTER (politeness, thanks, hope, an explanation, a remark: no new work) or a FRAGMENT that refers to something said
before ("Und morgen?")? Today wordlists decide this (router._parts, _GREETING, _request_like); a politeness sentence that was routed to a tool made the answer appear twice (office run 48636778989).

Labels by construction, no model answer is taken as truth. REQUEST sentences come from tools/router_train/generate.py (real work requests of all tools, templates and names disjoint per split, every acceptance request
dropped); CHATTER and FRAGMENT sentences are composed here from phrase families. Splits are SEMANTIC families, not random variants of known sentences:

  TRAIN                chatter families thanks, hope, novice, time_pressure, apology, greeting, domain_remark (a remark that names an object: "Die Mail war ziemlich lang.", the hard negatives);
                       fragments of the family follow_up; requests of the generator split train
  VALIDATION           the same families, other phrases and other generator templates (hyperparameters and the threshold are chosen here, nowhere else)
  INDEPENDENT_HOLDOUT  families the model never saw: conditional_politeness, emotion, meta_remark; fragments of the family repeat_with_change; requests in other sentence forms (polite modal, infinitive,
                       "ich hätte gern"); looked at once per candidate, never used to tune
  DEV_REGRESSION       research/screening/clause_set_v1.json, written by hand (not generated), the same file for every candidate

    python tools/router_train/clause_data.py --stats
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

LABELS = ["REQUEST", "CHATTER", "FRAGMENT"]
LEAD = ["", "", "", "", "Also, ", "Ach ja, ", "Übrigens, ", "Ah, ", "Hm, ", "Okay, ", "Na ja, ", "Ja, "]
TAIL = ["", "", ".", ".", "!", " :)".strip(), " bitte"]

# (family, split of phrase list: train phrases, validation phrases)
CHATTER = {
    "thanks": (["Danke", "Vielen Dank", "Danke schön", "Dankeschön", "Besten Dank", "Merci", "Danke dir", "Danke im Voraus", "Vielen Dank für die Hilfe"], ["Danke sehr", "Herzlichen Dank", "Danke für die Mühe", "Ich danke Ihnen"]),
    "hope": (["Hoffentlich passt das so", "Ich hoffe, das geht klar", "Ich hoffe, das reicht", "Hoffe, es ist nicht zu viel verlangt", "Hoffentlich klappt das"], ["Ich hoffe, das ist verständlich", "Hoffentlich ist das nicht zu kompliziert", "Ich hoffe auf eine schnelle Antwort"]),
    "novice": (["Ich bin neu hier", "Ich kenne mich noch nicht so gut aus", "Das ist alles noch ungewohnt für mich", "Ich arbeite erst seit Kurzem damit", "Ich bin noch Anfänger", "Ich muss mich noch einarbeiten"],
               ["Ich habe das Programm noch nie benutzt", "Für mich ist das alles Neuland", "Ich lerne das gerade erst"]),
    "time_pressure": (["Das ist eilig", "Es hat Zeit", "Ich brauche das gleich", "Das eilt nicht", "Ich bin gleich im Termin", "Ich habe wenig Zeit"], ["Das hat keine Eile", "Ich muss gleich los", "Das wäre gut bis heute Mittag"]),
    "apology": (["Entschuldigung für die Störung", "Sorry für die Umstände", "Tut mir leid, wenn das umständlich ist", "Verzeihung", "Sorry, ich bin unterwegs"], ["Entschuldigen Sie die Frage", "Pardon, ich bin etwas hektisch", "Es tut mir leid, dass ich so viel frage"]),
    "greeting": (["Guten Morgen", "Hallo", "Servus", "Grüezi", "Moin", "Grüß Gott", "Hallo zusammen", "Guten Tag", "Hi", "Griaß di"], ["Guten Abend", "Hallo liebes Team", "Schönen Tag", "Hey", "Salü"]),
    "domain_remark": (["Ich habe heute viele Termine", "Die Mail war ziemlich lang", "Die Rechnung ist wichtig für mich", "Die Aufgaben stapeln sich", "Der Kunde ist etwas ungeduldig", "Das Angebot war nett gemeint", "Der Vertrag liegt mir am Herzen"],
                      ["Die Stunden sind jedes Monat ein Thema", "Der Kalender ist diese Woche voll", "Die Mail kam gestern Abend", "Das Projekt macht mir Freude"]),
}
CHATTER_HOLDOUT = {
    "conditional_politeness": ["Falls es nicht stört", "Wenn es Ihnen nichts ausmacht", "Sofern das möglich ist", "Wenn Sie mögen", "Falls Sie einen Moment haben", "Wenn es nicht zu viel Mühe macht"],
    "emotion": ["Ich bin etwas nervös deswegen", "Das stresst mich ein bisschen", "Ich freue mich schon darauf", "Das macht mich unruhig", "Ich bin gespannt", "Mir ist das etwas unangenehm"],
    "meta_remark": ["Ich probiere das Programm gerade aus", "Das ist mein erster Tag mit dem Assistenten", "Ich teste das nur kurz", "Das ist ein Versuch", "Ich schaue mir an, was das kann", "Das war nur eine Probe"],
}
FRAGMENT = {"follow_up": (["Und morgen?", "Und die andere?", "Und im Januar?", "Das auch noch", "Und bei der zweiten?", "Genauso für Freitag", "Noch einmal bitte", "Und davor?"], ["Und übermorgen?", "Und der Rest?", "Und die davor?", "Das auch"])}
FRAGMENT_HOLDOUT = {"repeat_with_change": ["Dasselbe bitte für nächste Woche", "Wie vorhin, aber für Montag", "Auch für den Kunden Huber", "Analog dazu die Mail", "Das Gleiche mit der Rechnung", "Wie eben, nur für Dienstag"]}
# hard negative pairs for TRAIN and VALIDATION: requests that begin like a remark ("Ich brauche das gleich" is chatter, "Ich brauche die Termine am Freitag" is work); other objects than the holdout objects
REQUEST_PAIR_OBJECTS = ["die Termine am Freitag", "die offenen Aufgaben", "meine Stunden im November", "die Rechnungsliste", "die Mail von Frau Berger", "den Vertrag mit der Firma Lindner", "die Summe der Spalte Kosten", "den Stand im Projekt Lagerhalle"]
REQUEST_PAIR_FORMS = (["Ich brauche {o}", "Ich möchte {o} sehen", "Ich will wissen: {o}", "Ich suche {o}"], ["Ich benötige {o}", "Ich möchte gern {o} haben", "Ich bräuchte kurz {o}"])
REQUEST_HOLDOUT_FORMS = ["Könnten Sie mir bitte {o} zeigen?", "Wären Sie so freundlich, {o} herauszusuchen?", "Ich hätte gern {o}.", "{o} bitte", "Bräuchte {o}", "Dürfte ich {o} sehen?", "Mir wäre {o} wichtig"]
REQUEST_HOLDOUT_OBJECTS = ["die Termine für morgen", "die überfälligen Aufgaben", "meine Stunden diese Woche", "eine Zusammenfassung der Mail von Herrn Aigner", "die Summe der Spalte Betrag", "die Kündigungsfrist im Mietvertrag", "was im Projekt Neubau Ostring fehlt"]


def _variant(text: str, rng: random.Random, lead: bool = True) -> str:
    s = (rng.choice(LEAD) if lead else "") + text
    s = s + rng.choice(TAIL)
    r = rng.random()
    if r < 0.12:
        s = s.lower()
    elif r < 0.2 and len(s) > 8:  # a typo: swap two neighbouring letters
        i = rng.randrange(2, len(s) - 2)
        s = s[:i] + s[i + 1] + s[i] + s[i + 2:]
    return s.strip()


def _row(text: str, label: str, family: str, split: str) -> dict:
    return {"text": text, "label": label, "family": family, "split": split}


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def generate(split: str, n: int, seed: int = 1, forbid: set[str] | None = None) -> list[dict]:
    """`n` rows of a split (55 % requests, 35 % chatter, 10 % fragments), deduplicated by their folded text; a text in `forbid` (the folded texts of the splits that came before) is never used again."""
    from tools.router_train import generate as G

    rng = random.Random(f"clauses-{split}-{seed}")
    taken = set(forbid or ())
    rows: dict[str, dict] = {}

    def add(r: dict) -> bool:
        key = _norm(r["text"])
        if key in taken or key in rows:
            return False
        rows[key] = r
        return True

    want_req, want_ch = int(n * 0.55), int(n * 0.35)
    want_fr = n - want_req - want_ch
    k = 0 if split == "train" else 1
    if split == "holdout":
        pools = {f: [(p, f) for p in ps] for f, ps in CHATTER_HOLDOUT.items()}
        frag_phrases = [(p, f) for f, ps in FRAGMENT_HOLDOUT.items() for p in ps]
        frag_forms = ["Dasselbe bitte {d}", "Wie vorhin, aber {d}", "Auch {d}", "Das Gleiche {d}", "Wie eben, nur {d}"]
        for o in REQUEST_HOLDOUT_OBJECTS:
            for f in REQUEST_HOLDOUT_FORMS:
                t = f.format(o=o)
                add(_row(t[0].upper() + t[1:], "REQUEST", "request_other_forms", split))
    else:
        pools = {f: [(p, f) for p in ps[k]] for f, ps in CHATTER.items()}
        frag_phrases = [(p, f) for f, ps in FRAGMENT.items() for p in ps[k]]
        frag_forms = ["Und {d}?", "Und {d} auch?", "Das auch {d}", "Genauso {d}"] if split == "train" else ["Und {d} dann?", "Gilt das auch {d}?", "Ebenso {d}"]
    flat = [x for v in pools.values() for x in v]
    days = ["morgen", "übermorgen", "am Freitag", "am Montag", "nächste Woche", "im Januar", "diese Woche", "für den Kunden"]
    tries = 0
    while sum(1 for r in rows.values() if r["label"] == "CHATTER") < want_ch and tries < want_ch * 60:
        tries += 1
        (t1, f1) = rng.choice(flat)
        text = t1
        if rng.random() < 0.4:  # two remarks in one sentence: "Danke, ich bin neu hier"
            (t2, f2) = rng.choice(flat)
            text = f"{t1}{rng.choice([', ', ', und ', '. '])}{t2[0].lower() + t2[1:]}" if t2 != t1 else t1
        add(_row(_variant(text, rng), "CHATTER", f1, split))
    tries = 0
    while sum(1 for r in rows.values() if r["label"] == "FRAGMENT") < want_fr and tries < want_fr * 60:
        tries += 1
        if rng.random() < 0.5:
            t, f = rng.choice(frag_phrases)
            add(_row(_variant(t, rng, lead=False), "FRAGMENT", f, split))
        else:
            form = rng.choice(frag_forms)
            add(_row(_variant(form.format(d=rng.choice(days)), rng, lead=False), "FRAGMENT", "follow_up" if split != "holdout" else "repeat_with_change", split))
    if split != "holdout":
        for o in REQUEST_PAIR_OBJECTS:
            for f in REQUEST_PAIR_FORMS[k]:
                for _ in range(2):
                    add(_row(_variant(f.format(o=o), rng), "REQUEST", "request_pairs", split))
    exclude = G.acceptance_utterances()
    gsplit = {"train": "train", "validation": "val", "holdout": "test"}[split]
    for r in G.generate(gsplit, want_req * 2, rng.randrange(10**6), exclude):
        if sum(1 for x in rows.values() if x["label"] == "REQUEST") >= want_req + (len(REQUEST_HOLDOUT_OBJECTS) * len(REQUEST_HOLDOUT_FORMS) if split == "holdout" else 0):
            break
        if r["target"].split("|")[0] == "none":
            continue  # the generator's `none` rows are thanks and vague words ("Danke", "Mach es", "Hm, was meinst du dazu?"): no work request, measured as wrongly labelled in the first training run
        if r.get("earlier"):
            add(_row(r["utterance"], "FRAGMENT", "generator_follow_up", split))  # a request that the generator made WITH an earlier request ("und gestern?") depends on it: a fragment, not a request of its own
            continue
        add(_row(r["utterance"], "REQUEST", "generator_" + r["group"], split))
    return list(rows.values())


def stats(rows: list[dict]) -> dict:
    texts = [" ".join(r["text"].lower().split()) for r in rows]
    toks = [t for x in texts for t in x.split()]
    return {"rows": len(rows), "labels": dict(Counter(r["label"] for r in rows)), "families": len(Counter(r["family"] for r in rows)), "duplicates": len(texts) - len(set(texts)),
            "vocabulary": len(set(toks)), "mean_words": round(len(toks) / max(len(rows), 1), 2), "type_token_ratio": round(len(set(toks)) / max(len(toks), 1), 3)}


def overlap(a: list[dict], b: list[dict]) -> int:
    """Number of identical texts (case and spacing folded) in both lists: must be 0 between TRAIN and anything that is evaluated."""
    norm = lambda r: " ".join(r["text"].lower().split())  # noqa: E731
    return len({norm(r) for r in a} & {norm(r) for r in b})


def digest(rows: list[dict]) -> str:
    return hashlib.sha256("\n".join(json.dumps([r["text"], r["label"]], ensure_ascii=False) for r in rows).encode()).hexdigest()[:16]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--n", type=int, default=6000)
    a = ap.parse_args(argv)
    sets, seen = {}, set()
    for s in ("train", "validation", "holdout"):
        sets[s] = generate(s, a.n if s == "train" else a.n // 3, 1, seen)
        seen |= {_norm(r["text"]) for r in sets[s]}
    print(json.dumps({s: {**stats(r), "digest": digest(r)} for s, r in sets.items()}, ensure_ascii=False, indent=1))
    print(json.dumps({"overlap_train_validation": overlap(sets["train"], sets["validation"]), "overlap_train_holdout": overlap(sets["train"], sets["holdout"]), "overlap_validation_holdout": overlap(sets["validation"], sets["holdout"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
