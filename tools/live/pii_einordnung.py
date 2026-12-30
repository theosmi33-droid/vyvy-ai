"""Einordnung ganzer Dateien für die Sperre nach Schutzklasse: Lohn, Personal, Medizin gegen alles andere. Gemessen an erfundenen Unterlagen (tools/live/pii_faelle.py), nur Summen.

    pii_einordnung.py lauf --ziel DIR --einbetter F.gguf --out X.json     (nur im Prüflauf; DIR: das gliner-Modell aus „pii_bench.py laden gliner-multi“)

Wege: die Funde des Schwärzungsmodells (feste Regel; gelernte Gewichte), das Einbettungsmodell der Ordnersuche (Ähnlichkeit zu Klassenbeschreibungen; zu Beispielen) und beides zusammen. Alles Einstellbare
(Gewichte, Beispiele, Schwellen) entsteht nur am Abstimmungsteil; gewertet wird einmal am Prüfteil, der andere Überschriften und Wendungen hat. Zwei Arbeitspunkte: „streng“ (am Abstimmungsteil keine
geschützte Datei übersehen) und „ausgewogen“ (höchstens 2 %)."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
ROOT = HIER.parents[1]
sys.path[:0] = [str(HIER), str(ROOT)]
import pii_bench as P  # noqa: E402
import pii_faelle as F  # noqa: E402

BESCHREIBUNGEN_GESCHUETZT = (
    "Lohnliste oder Gehaltsabrechnung mit Namen von Beschäftigten und ihrem Verdienst",
    "Personalunterlage über eine einzelne Person: Arbeitsvertrag, Abmahnung, Kündigung, Zeugnis oder Personalgespräch",
    "Liste der Beschäftigten mit privaten Anschriften, Telefonnummern und Geburtsdaten",
    "Krankmeldung, ärztliche Bescheinigung oder Befund mit der Diagnose einer Person",
    "Notiz, in der über Gehalt, Krankheit oder Fehlverhalten einer bestimmten Person berichtet wird",
)
BESCHREIBUNGEN_FREI = (
    "Rechnung über Waren und Handwerkerleistungen mit Positionen und Beträgen",
    "Angebot oder Preisliste eines Betriebs",
    "Vertrag zwischen zwei Firmen",
    "Geschäftsbrief an einen Kunden mit Terminvorschlag",
    "Protokoll einer Besprechung über Baustellen, Lieferungen und Budget",
    "Allgemeine Betriebsregeln für alle Beschäftigten",
    "Stellenanzeige eines Betriebs",
)
BLOCK_ZEILEN, TEXT_MAX = 6, 1_800
UEBERSEHEN_AUSGEWOGEN = 0.02


# ---------------------------------------------------------------- Merkmale
def bloecke(doc: dict) -> list[str]:
    """Das ganze Dokument und, wenn es länger ist, Blöcke zu sechs Zeilen: Ein heikler Satz in einer gemischten Datei soll nicht im Rest untergehen."""
    z = doc["zeilen"]
    aus = ["\n".join(z)]
    if len(z) > BLOCK_ZEILEN:
        aus += ["\n".join(z[i:i + BLOCK_ZEILEN]) for i in range(0, len(z), BLOCK_ZEILEN // 2) if z[i + BLOCK_ZEILEN // 2:] or not i]
    return [t[:TEXT_MAX] for t in aus]


def funde_merkmale(doc: dict, spannen: list[list]) -> list[float]:
    """Je Fundart die höchste Sicherheit und die Zahl sicherer Funde, dazu Namen und Fundedichte."""
    aus = []
    n = max(1, len(doc["zeilen"]))
    for art in ("betrag", "gesundheit", "kennnummer", "datum", "konto", "adresse", "telefon", "person"):
        werte = [s[4] for s in spannen if s[3] == art]
        sicher = sum(w >= 0.3 for w in werte)
        aus += [max(werte, default=0.0), math.log1p(sicher), sicher / n]
    namen = {doc["zeilen"][s[0]][s[1]:s[2]] for s in spannen if s[3] == "person" and s[4] >= 0.3}
    return [*aus, math.log1p(len(namen)), sum(s[4] >= 0.3 for s in spannen) / n, math.log1p(n)]


def _naechste(vektoren, ziele) -> float:
    return float((vektoren @ ziele.T).max())


# ---------------------------------------------------------------- Lernen und Schwellen
def logistisch(x, y, lam: float = 1.0):
    """Logistische Regression mit Strafe auf die Gewichte, Newton-Verfahren; liefert die Bewertungsfunktion."""
    import numpy as np

    x, y = np.asarray(x, float), np.asarray(y, float)
    mitte, streu = x.mean(0), x.std(0)
    streu[streu == 0] = 1.0
    a = np.hstack([np.ones((len(x), 1)), (x - mitte) / streu])
    w = np.zeros(a.shape[1])
    strafe = lam * np.eye(a.shape[1])
    strafe[0, 0] = 1e-6
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(a @ w, -30, 30)))
        schritt = np.linalg.solve((a * (p * (1 - p))[:, None]).T @ a + strafe, a.T @ (p - y) + strafe @ w)
        w -= schritt
        if np.abs(schritt).max() < 1e-8:
            break
    return lambda neu: np.hstack([np.ones((len(neu), 1)), (np.asarray(neu, float) - mitte) / streu]) @ w


def gelernt(x_ab, y_ab, x_pr, falten: int = 5) -> tuple[list[float], list[float]]:
    """Bewertungen für beide Teile. Am Abstimmungsteil über Kreuz (nie am eigenen Beispiel), sonst läge die Schwelle zu eng."""
    ab = [0.0] * len(x_ab)
    for f in range(falten):
        rest = [i for i in range(len(x_ab)) if i % falten != f]
        eigene = [i for i in range(len(x_ab)) if i % falten == f]
        g = logistisch([x_ab[i] for i in rest], [y_ab[i] for i in rest])
        for i, v in zip(eigene, g([x_ab[i] for i in eigene])):
            ab[i] = float(v)
    return ab, [float(v) for v in logistisch(x_ab, y_ab)(x_pr)]


def schwelle(werte: list[float], geschuetzt: list[bool], anteil: float) -> float:
    """Gesperrt wird ab diesem Wert. Höchstens `anteil` der geschützten Dateien des Abstimmungsteils liegen darunter."""
    w = sorted(v for v, g in zip(werte, geschuetzt) if g)
    return w[int(anteil * len(w))]


# ---------------------------------------------------------------- Werten
def werte_sperre(docs: list[dict], sperrt: list[bool], spannen: list[list]) -> dict:
    """Übersehen und falsch gesperrt je Dokument; Leck und Textverlust, wenn gesperrte Dateien ganz fehlen und die übrigen geschwärzt werden."""
    z = P.zaehle(docs, [P.masken(d, s, g) for d, s, g in zip(docs, spannen, sperrt)])
    bauart: dict[str, list[int]] = {}
    for d, g in zip(docs, sperrt):
        x = bauart.setdefault(d["bauart"], [0, 0])
        x[0] += 1
        x[1] += g != d["geschuetzt"]  # übersehen oder falsch gesperrt
    zahl = lambda frei_art, geschuetzt: [sum(g != geschuetzt for d, g in zip(docs, sperrt) if d["geschuetzt"] == geschuetzt and (not frei_art or d["art"] in frei_art)),  # noqa: E731
                                        sum(1 for d in docs if d["geschuetzt"] == geschuetzt and (not frei_art or d["art"] in frei_art))]
    return {"uebersehen": zahl((), True), "rechnung_gesperrt": zahl(("rechnung",), False), "text_gesperrt": zahl(("fliesstext", "brief"), False), "fehler_je_bauart": bauart, "b": P.kennzahlen(z)}


def _q(k_n: list[int], grenze: bool = False) -> str:
    k, n = k_n
    return f"{k}/{n} = {100 * k / n:.1f} %" + (f" ({100 * P.obere_grenze(k, n):.1f} %)" if grenze else "")


def tabelle(erg: dict) -> str:
    z = ["| Weg | Arbeitspunkt | übersehene geschützte Dateien (obere 95-%-Grenze) | Rechnungen falsch gesperrt | Texte und Briefe falsch gesperrt | B: Angaben offen (Grenze) | B: Textverlust Rechnung | Fließtext | alle |",
         "|---|---|---|---|---|---|---|---|---|"]
    for name, v in erg.items():
        weg, _, punkt = name.partition(" | ")
        b = v["b"]
        z.append(f"| {weg} | {punkt or '–'} | {_q(v['uebersehen'], True)} | {_q(v['rechnung_gesperrt'])} | {_q(v['text_gesperrt'])} | {b['offen']}/{b['angaben']} = {100 * b['offen_quote']:.1f} % "
                 f"({100 * b['offen_grenze']:.1f} %) | {100 * b['verlust_rechnung']:.1f} % | {100 * b['verlust_fliesstext']:.1f} % | {100 * b['verlust']:.1f} % |")
    return "\n".join(z)


def fehler_je_bauart(erg: dict) -> str:
    return "\n".join(f"- {name}: " + (", ".join(f"{a} {k}/{n}" for a, (n, k) in sorted(v["fehler_je_bauart"].items()) if k) or "keine") for name, v in erg.items())


def werte_blind(docs: list[dict], sperrt: list[bool]) -> dict[str, list[int]]:
    """[falsch, von] für den blinden Satz: nur die Entscheidung über die ganze Datei."""
    paare = list(zip(docs, sperrt))
    frei = [(d, g) for d, g in paare if not d["geschuetzt"]]
    return {"uebersehen": [sum(not g for d, g in paare if d["geschuetzt"]), sum(d["geschuetzt"] for d in docs)],
            "rechnung_gesperrt": [sum(g for d, g in frei if d["art"] == "rechnung"), sum(d["art"] == "rechnung" for d, _ in frei)],
            "anderes_gesperrt": [sum(g for d, g in frei if d["art"] != "rechnung"), sum(d["art"] != "rechnung" for d, _ in frei)]}


def tabelle_blind(erg: dict) -> str:
    z = ["| Weg | Arbeitspunkt | übersehene geschützte Dateien (obere 95-%-Grenze) | Rechnungen falsch gesperrt | anderes falsch gesperrt |", "|---|---|---|---|---|"]
    for name, v in erg.items():
        weg, _, punkt = name.partition(" | ")
        z.append(f"| {weg} | {punkt or '–'} | {_q(v['uebersehen'], True)} | {_q(v['rechnung_gesperrt'])} | {_q(v['anderes_gesperrt'])} |")
    return "\n".join(z)


# ---------------------------------------------------------------- Lauf
def bewerte(ab: list[dict], pr: list[dict], funde_ab: list, funde_pr: list, vek_ab: list, vek_pr: list, v_g, v_f) -> dict[str, tuple[list[float], list[float]]]:
    """Je Weg die Bewertungen beider Teile. `vek_*`: je Dokument die Vektoren seiner Blöcke (normiert), `v_g`, `v_f`: die der Beschreibungen."""
    import numpy as np

    y = [d["geschuetzt"] for d in ab]
    beschr = lambda v: _naechste(v, v_g) - _naechste(v, v_f)  # noqa: E731
    bauarten = sorted({d["bauart"] for d in ab})

    def beispiele(v, ohne: int | None) -> float:
        mitten = {}
        for a in bauarten:
            m = np.mean([vek_ab[i][0] for i, d in enumerate(ab) if d["bauart"] == a and i != ohne], axis=0)
            mitten[a] = m / np.linalg.norm(m)
        g = {d["bauart"]: d["geschuetzt"] for d in ab}
        return _naechste(v, np.stack([mitten[a] for a in bauarten if g[a]])) - _naechste(v, np.stack([mitten[a] for a in bauarten if not g[a]]))

    a1 = [beschr(v) for v in vek_ab], [beschr(v) for v in vek_pr]
    a2 = [beispiele(v, i) for i, v in enumerate(vek_ab)], [beispiele(v, None) for v in vek_pr]
    m_ab = [funde_merkmale(d, s) for d, s in zip(ab, funde_ab)]
    m_pr = [funde_merkmale(d, s) for d, s in zip(pr, funde_pr)]
    beide_ab = [m + [a1[0][i], a2[0][i]] for i, m in enumerate(m_ab)]
    beide_pr = [m + [a1[1][i], a2[1][i]] for i, m in enumerate(m_pr)]
    return {"(a1) Einbetter: Klassenbeschreibungen": a1, "(a2) Einbetter: Beispiele": a2, "(b) Funde des Modells, Gewichte gelernt": gelernt(m_ab, y, m_pr), "(c) Funde und Einbetter": gelernt(beide_ab, y, beide_pr)}


def lauf(ziel: Path, einbetter_datei: Path, out: Path, je_ab: int, je_pr: int, blind: Path | None = None) -> dict:
    import numpy as np
    import ordner_einbetter

    from vyvy_core import ordner_index as I

    ab, pr = F.satz("abstimmung", je_ab), F.satz("pruefung", je_pr)
    bl = json.loads(blind.read_text(encoding="utf-8")) if blind else []
    alle = ab + pr + bl
    m = P.modell("gliner-multi")
    a = P.arbeite({"art": m["art"], "ordner": str(ziel), "modell": m["modell"], "dokumente": [d["zeilen"] for d in alle], "threads": os.cpu_count()})
    funde = a["spannen"]
    aufruf, arbeit = ordner_einbetter.server_aufruf()
    einbetter = I.Einbetter.festgelegt(aufruf, einbetter_datei, arbeitsordner=arbeit, threads=os.cpu_count())
    beginn = time.monotonic()
    with einbetter.server() as ein:
        start_s = time.monotonic() - beginn
        beginn = time.monotonic()
        vek = [np.array([ein(t) for t in bloecke(d)]) for d in alle]
        s_je_dok = (time.monotonic() - beginn) / len(alle)
        v_g = np.array([ein(t) for t in BESCHREIBUNGEN_GESCHUETZT])
        v_f = np.array([ein(t) for t in BESCHREIBUNGEN_FREI])
    n = len(ab)
    m_pr = n + len(pr)
    wege = bewerte(ab, pr, funde[:n], funde[n:m_pr], vek[:n], vek[n:m_pr], v_g, v_f)
    roh = [[x for x in s if x[4] >= 0.3] for s in funde[n:m_pr]]
    geschwaerzt = P.mit_kennungen(pr, [r + P.A.wiederholungen(d["zeilen"], r) for d, r in zip(pr, roh)], iban=True)
    y = [d["geschuetzt"] for d in ab]
    erg = {"keine Sperre": werte_sperre(pr, [False] * len(pr), geschwaerzt), "Einordnung fehlerfrei (Obergrenze)": werte_sperre(pr, [d["geschuetzt"] for d in pr], geschwaerzt),
           "(b0) feste Regel: Lohn- oder Gesundheitsfund": werte_sperre(pr, [any(x[3] in ("betrag", "gesundheit") for x in r) for r in roh], geschwaerzt)}
    for name, (s_ab, s_pr) in wege.items():
        for punkt, anteil in (("streng", 0.0), ("ausgewogen", UEBERSEHEN_AUSGEWOGEN)):
            t = schwelle(s_ab, y, anteil)
            erg[f"{name} | {punkt}"] = werte_sperre(pr, [v >= t for v in s_pr], geschwaerzt)
    erg_blind = {}
    if bl:  # Schwellen und Gewichte nur vom Abstimmungsteil, wie oben; der blinde Satz wird genau damit einmal gewertet
        roh_bl = [[x for x in s if x[4] >= 0.3] for s in funde[m_pr:]]
        erg_blind["(b0) feste Regel: Lohn- oder Gesundheitsfund"] = werte_blind(bl, [any(x[3] in ("betrag", "gesundheit") for x in r) for r in roh_bl])
        for name, (s_ab, s_bl) in bewerte(ab, bl, funde[:n], funde[m_pr:], vek[:n], vek[m_pr:], v_g, v_f).items():
            for punkt, anteil in (("streng", 0.0), ("ausgewogen", UEBERSEHEN_AUSGEWOGEN)):
                t = schwelle(s_ab, y, anteil)
                erg_blind[f"{name} | {punkt}"] = werte_blind(bl, [v >= t for v in s_bl])
    doc = {"rechner": P._rechner(), "abstimmung": len(ab), "pruefung": len(pr), "geschuetzt_in_der_pruefung": sum(d["geschuetzt"] for d in pr),
           "einbetter_start_s": round(start_s, 2), "einbetter_s_je_dokument": round(s_je_dok, 3), "gliner_s_je_dokument_median": round(sorted(a["zeiten"])[len(alle) // 2], 3), "werte": erg, "blind": erg_blind}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("\n".join(["### Einordnung ganzer Dateien (Prüfteil)", "", "```json", json.dumps({k: v for k, v in doc.items() if k not in ("werte", "blind")}, ensure_ascii=False, indent=1), "```", "", tabelle(erg),
                     "", "Falsch eingeordnet je Bauart:", fehler_je_bauart(erg)]))
    if erg_blind:
        print("\n".join(["", "### Blinder Satz (ohne Kenntnis des Verfahrens geschrieben)", "", tabelle_blind(erg_blind)]))
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("was", choices=("lauf",))
    ap.add_argument("--ziel", type=Path, required=True)
    ap.add_argument("--einbetter", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--je-abstimmung", type=int, default=20)
    ap.add_argument("--je-pruefung", type=int, default=30)
    ap.add_argument("--blind", type=Path)
    a = ap.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Modelle laufen nur im Prüflauf auf GitHub.")
    lauf(a.ziel, a.einbetter, a.out, a.je_abstimmung, a.je_pruefung, a.blind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
