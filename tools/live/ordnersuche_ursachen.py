"""Ursachen- und Größenprobe zur Ordnersuche mit Wortstücken und Granite 97M. Nur im Prüflauf auf GitHub.

    python tools/live/ordnersuche_ursachen.py --out ursachen.json
    python tools/live/ordnersuche_ursachen.py --nur-gross --out gross.json     zweite Runde, erkundend: alle Wege im großen Ordner

    python tools/live/ordnersuche_ursachen.py --lang --out lang.json     Gegenprüfung an langen Unterlagen mit neuen Fragen

Gegenprüfung, vor dem Lauf festgelegt: „neu“ (1.200 Zeichen, Titel und Überschrift im Vektor, abwechselnd) gegen „bisher“ (600 Zeichen, gleich gemischt), je im Ordner aus den langen
Unterlagen allein und mit der Ablenkung. Die übrigen Zeilen zeigen nur, woran ein Unterschied liegt.

Die zweite Runde entstand nach dem Einbruch im großen Ordner; die neuen Fragen sind da schon einmal gelesen, ihre Zahlen dort sind also kein Beleg mehr.

Fragen:
  Liegt es an der Einbindung? Die eingesetzte GGUF gegen das Originalmodell (transformers), Vektor für Vektor und in der Trefferquote.
  Liegt es an der Verknüpfung, an den Abschnitten oder an Vorsätzen? Alle Kombinationen aus Abschnitten, Vorsätzen und Mischregeln.
  Hält es in einem großen Ordner? Dieselben Fragen zwischen rund 1,5 Millionen Zeichen Ablenkung, Index als Datei auf der Platte.

Vor dem Lauf festgelegt: Die Variante wird an den Fragen der Hälfte „entwicklung“ gewählt (am wenigsten verfehlt bei 7.000, dann 3.000 Zeichen). Belegt wird sie an 60 neuen Fragen („bestaetigung“);
die alte Hälfte „messung“ wird mit ausgewiesen, ist aber durch das Ansehen der Fehlfälle nicht mehr unberührt.
"""

from __future__ import annotations

import argparse
import array
import json
import os
import re
import resource
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tools" / "live")]

import mikro_fundstelle as W  # noqa: E402
import ordnersuche_ablenkung as A  # noqa: E402
import ordnersuche_hybrid as H  # noqa: E402
import ordnersuche_vorab as V  # noqa: E402

BESTAETIGUNG = ROOT / "research" / "acceptance" / "pruefstand" / "ordnersuche_bestaetigung.json"
MODELL = H.EINBETTER["granite"]
ORIGINAL = {"repo": "ibm-granite/granite-embedding-97m-multilingual-r2", "revision": "d0638e6c9b1f30388df3fd3187951b547c422883"}
ABSCHNITTE = {"600 Zeichen": (600, False), "600 Zeichen, Überschrift im Vektor": (600, True), "1.200 Zeichen": (1200, False)}
VORSAETZE = {"ohne Vorsatz": ("", ""), "mit query/passage": ("query: ", "passage: ")}
HEUTE = ("600 Zeichen", "ohne Vorsatz", "gleich gewichtet")


def mischen(wort: list[int], vektor: list[int]) -> dict[str, list[int]]:
    """Die Mischregeln, aus der Rangliste der Wortstücke und der des Embedding-Modells."""
    def vorn(n: int) -> list[int]:
        return list(dict.fromkeys(vektor[:n] + H.zusammen(wort, vektor)))

    abwechselnd = [i for paar in zip(vektor, wort + [vektor[0]] * len(vektor)) for i in paar]
    return {"gleich gewichtet": H.zusammen(wort, vektor), "Vektor doppelt": H.zusammen(wort, vektor, vektor), "3 feste Vektor-Plätze": vorn(3), "5 feste Vektor-Plätze": vorn(5),
            "abwechselnd": list(dict.fromkeys(abwechselnd + wort + vektor))}


def ueberschrift(zeile: str) -> bool:
    return zeile.startswith("§") or (len(zeile) < 70 and not zeile.rstrip().endswith((".", "!", "?", ":", ";", ",")))


def teile_aus(dokumente: list[dict], groesse: int, kontext: bool) -> list[dict]:
    """Abschnitte wie bisher; mit `kontext` steht Titel und letzte Überschrift nur in der Eingabe des Embedding-Modells, nicht im Text ans Sprachmodell."""
    aus: list[dict] = []
    for d in sorted(dokumente, key=lambda x: x["datei"]):
        kopf = ""
        for z in d["zeilen"]:
            if aus and aus[-1]["datei"] == d["datei"] and len(aus[-1]["inhalt"]) + len(z) < groesse:
                aus[-1]["inhalt"] += "\n" + z
            else:
                davor = " · ".join(dict.fromkeys(x for x in (d["zeilen"][0], kopf) if x and x != z))
                aus.append({"datei": d["datei"], "inhalt": z, "kopf": davor if kontext else ""})
            if ueberschrift(z):
                kopf = z
    for a in aus:
        a["text"] = re.sub(r"[_.]+", " ", a["datei"].rsplit(".", 1)[0]) + "\n" + a["inhalt"]
    return aus


def eingabe(a: dict, vorsatz: str) -> str:
    return vorsatz + (a["kopf"] + "\n" if a["kopf"] else "") + a["inhalt"]


class Einbetter:
    def __init__(self, protokoll: Path) -> None:
        self.server = H.Server(H._lade(MODELL, ROOT / "model-dl"), ["--embedding", "-c", "2048", "-b", "1024", "-ub", "1024", *MODELL["extra"]], protokoll)

    def __call__(self, text: str) -> list[float]:
        return H._einheit(H._post("/v1/embeddings", {"input": text})["data"][0]["embedding"])


def naechste(matrix: list, q: list[float]) -> list[int]:
    punkte = [sum(x * y for x, y in zip(q, v)) for v in matrix]
    return sorted(range(len(matrix)), key=lambda i: (-punkte[i], i))


def original(texte: list[str]) -> list[list[float]]:
    """Die Vektoren des Originalmodells (CLS, normiert), zum Vergleich mit der GGUF."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    ziel = ROOT / "model-dl" / "original"
    muster = [x for n in ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json") for x in ("--pattern", n)]
    subprocess.run([sys.executable, str(ROOT / "tools" / "hf_fetch_pinned.py"), "--repo", ORIGINAL["repo"], "--revision", ORIGINAL["revision"], *muster, "--out", str(ziel), "--max-bytes", "250000000"], check=True)
    ordner = next(ziel.rglob("model.safetensors")).parent
    tok, m = AutoTokenizer.from_pretrained(ordner), AutoModel.from_pretrained(ordner, torch_dtype=torch.float32).eval()
    aus = []
    with torch.no_grad():
        for t in texte:
            v = m(**tok(t, return_tensors="pt", truncation=True, max_length=1024)).last_hidden_state[0, 0]
            aus.append(torch.nn.functional.normalize(v, dim=0).tolist())
    return aus


def zaehle(rang: dict[str, list[int]], teile: list[dict], fragen: list[dict], grenze: int) -> tuple[int, int]:
    return sum(not H.gefunden(rang[f["id"]], teile, f, grenze) for f in fragen), len(fragen)


def index_datei(pfad: Path, teile: list[dict], vektoren: list) -> None:
    c = sqlite3.connect(pfad)
    c.execute("CREATE TABLE abschnitt(id INTEGER PRIMARY KEY, datei TEXT, text TEXT)")
    c.executemany("INSERT INTO abschnitt VALUES (?, ?, ?)", [(i, a["datei"], a["text"]) for i, a in enumerate(teile)])
    c.execute("CREATE VIRTUAL TABLE t USING fts5(text, content='abschnitt', content_rowid='id', tokenize='trigram')")
    c.execute("INSERT INTO t(t) VALUES ('rebuild')")
    c.execute("CREATE TABLE vektor(id INTEGER PRIMARY KEY, v BLOB)")
    c.executemany("INSERT INTO vektor VALUES (?, ?)", [(i, array.array("f", v).tobytes()) for i, v in enumerate(vektoren)])
    c.commit()
    c.close()


def eigene_spitze_mib() -> int:
    """VmHWM gilt nur für diesen Prozess. ru_maxrss erbt unter Linux den Wert des großen Elternprozesses (Lauf 52265165442: 1.101 MiB, falsch)."""
    status = Path("/proc/self/status")
    if status.is_file() and (m := re.search(r"^VmHWM:\s+(\d+) kB", status.read_text(encoding="utf-8"), re.M)):
        return round(int(m[1]) / 1024)
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024**2 if sys.platform == "darwin" else 1024))


def titelrang(teile: list[dict], dokumente: list[dict], frage: str, vektor: list[int]) -> list[int]:
    """Dritte Rangliste: zuerst die Unterlagen, deren Dateiname und Titelzeile die Wörter der Frage tragen, darin nach dem Embedding-Modell."""
    c = sqlite3.connect(":memory:")
    c.execute("CREATE VIRTUAL TABLE t USING fts5(datei UNINDEXED, titel, tokenize='trigram')")
    c.executemany("INSERT INTO t VALUES (?, ?)", [(d["datei"], re.sub(r"[_.]+", " ", d["datei"].rsplit(".", 1)[0]) + " " + d["zeilen"][0]) for d in dokumente])
    q = V.anfrage(frage, "teilstueck")
    platz = {datei: n for n, (datei,) in enumerate(c.execute("SELECT datei FROM t WHERE t MATCH ? ORDER BY bm25(t), datei LIMIT 5", (q,)))} if q else {}
    c.close()
    return sorted((i for i in vektor if teile[i]["datei"] in platz), key=lambda i: platz[teile[i]["datei"]])


def nur_gross(out: Path) -> None:
    fragen, haelften = lade_fragen()
    dokumente = grosser_ordner()
    ein, qv = Einbetter(out.with_suffix(".log")), {}
    abschnitte = {**ABSCHNITTE, "1.200 Zeichen, Überschrift im Vektor": (1200, True)}
    aus: dict = {"dokumente": len(dokumente), "varianten": {}, "abschnitte": {}, "beispiele": []}
    try:
        for name, (groesse, kontext) in abschnitte.items():
            teile = teile_aus(dokumente, groesse, kontext)
            aus["abschnitte"][name] = len(teile)
            matrix = [ein(eingabe(a, "")) for a in teile]
            c = V.index(teile, "trigram")
            raenge: dict[str, dict] = {}
            for f in fragen:
                if f["id"] not in qv:
                    qv[f["id"]] = ein(f["frage"])
                wort, vektor = H.rang_volltext(c, V.anfrage(f["frage"], "teilstueck")), naechste(matrix, qv[f["id"]])
                titel = titelrang(teile, dokumente, f["frage"], vektor)
                wege = {"nur Wortstücke": wort, "nur Vektor": vektor, **mischen(wort, vektor), "mit Titel-Rangliste": H.zusammen(wort, vektor, titel)}
                for weg, rang in wege.items():
                    raenge.setdefault(weg, {})[f["id"]] = rang
            for weg, rang in raenge.items():
                aus["varianten"][f"{name} | {weg}"] = {h: [zaehle(rang, teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}
            if name == HEUTE[0]:  # woher kommt, was beim Modell landet, wenn die Stelle fehlt?
                verfehlt = [f for f in haelften["bestaetigung"] if not H.gefunden(raenge[HEUTE[2]][f["id"]], teile, f, 7000)]
                aus["beispiele"] = [{"frage": f["frage"], "soll": f["datei"], "vorn": list(dict.fromkeys(teile[i]["datei"] for i in raenge[HEUTE[2]][f["id"]][:8]))[:5]} for f in verfehlt[:12]]
            print(f"fertig: {name}", flush=True)
        aus["cpu"] = ein.server.cpu
    finally:
        ein.server.stopp()
    out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    wahl = min(aus["varianten"], key=lambda n: tuple(x[0] for x in aus["varianten"][n]["entwicklung"]))
    z = ["ERGEBNIS", "", f"Großer Ordner, {len(dokumente)} Unterlagen, Abschnitte: {aus['abschnitte']}", f"An „entwicklung“ am besten: {wahl.replace(' | ', ', ')}", "",
         "| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |", "|---|---|---|---|---|---|---|"]
    z += [f"| {n.replace(' | ', ', ')} | " + " | ".join(W._quote(*w[h][g]) for h in ("bestaetigung", "messung", "entwicklung") for g in (0, 1)) + " |" for n, w in aus["varianten"].items()]
    z += ["", "Verfehlt mit dem bisherigen Weg (Soll-Datei, Dateien vorn):"] + [f"- {b['frage']} -> {b['soll']} | {', '.join(b['vorn'])}" for b in aus["beispiele"]]
    z += ["", f"Maschine: {aus['cpu']} [Cloud, GitHub-Läufer, nur AVX2]."]
    print("\n".join(z))


LANG = ROOT / "research" / "acceptance" / "pruefstand" / "ordnersuche_lang.json"
#: Name -> (Abschnitte, Mischregel); „bisher“ und „neu“ sind der Vergleich, der Rest erklärt ihn.
LANGWEGE = {"bisher": ("600 Zeichen", "gleich gewichtet"), "neu": ("1.200 Zeichen, Überschrift im Vektor", "abwechselnd"),
            "600 Zeichen, Überschrift, abwechselnd": ("600 Zeichen, Überschrift im Vektor", "abwechselnd"), "1.200 Zeichen, gleich gewichtet": ("1.200 Zeichen", "gleich gewichtet"),
            "nur Wortstücke, 600": ("600 Zeichen", "nur Wortstücke"), "nur Wortstücke, 1.200": ("1.200 Zeichen", "nur Wortstücke")}


def lang(out: Path) -> None:
    d = json.loads(LANG.read_text(encoding="utf-8"))
    fragen = d["fragen"]
    gruppen = {"alle": fragen, "umschrieben": [f for f in fragen if f["art"] == "umschrieben"], "direkt": [f for f in fragen if f["art"] == "direkt"],
               "ohne gemeinsames Wortstück": [f for f in fragen if H.ohne_gemeinsames_stueck(f["frage"], f["noetig"])]}
    namen = {x["datei"] for x in d["dokumente"]}
    ordner = {"nur lange Unterlagen": d["dokumente"], "mit Ablenkung": d["dokumente"] + [x for x in A.erzeuge(1_500_000, 1) if x["datei"] not in namen]}
    ein, qv = Einbetter(out.with_suffix(".log")), {}
    abschnitte = {**ABSCHNITTE, "1.200 Zeichen, Überschrift im Vektor": (1200, True)}
    aus: dict = {"ordner": {}}
    try:
        for titel, dokumente in ordner.items():
            ergebnis, index = {}, {}
            for name in dict.fromkeys(a for a, _ in LANGWEGE.values()):
                teile = teile_aus(dokumente, *abschnitte[name])
                start = time.perf_counter()
                matrix = [ein(eingabe(a, "")) for a in teile]
                index[name] = {"abschnitte": len(teile), "einbetten_s": round(time.perf_counter() - start, 1)}
                c = V.index(teile, "trigram")
                raenge: dict[str, dict] = {}
                for f in fragen:
                    if f["id"] not in qv:
                        qv[f["id"]] = ein(f["frage"])
                    wort, vektor = H.rang_volltext(c, V.anfrage(f["frage"], "teilstueck")), naechste(matrix, qv[f["id"]])
                    for weg, rang in {"nur Wortstücke": wort, **mischen(wort, vektor)}.items():
                        raenge.setdefault(weg, {})[f["id"]] = rang
                for weg, (a_name, regel) in LANGWEGE.items():
                    if a_name == name:
                        ergebnis[weg] = {g: [zaehle(raenge[regel], teile, fs, grenze) for grenze in H.GRENZEN] for g, fs in gruppen.items()}
                if titel == "mit Ablenkung" and name == LANGWEGE["neu"][0]:
                    with tempfile.TemporaryDirectory() as t:
                        pfad, auftraege = Path(t) / "index.sqlite", Path(t) / "fragen.json"
                        index_datei(pfad, teile, matrix)
                        auftraege.write_text(json.dumps([{"frage": f["frage"], "vektor": qv[f["id"]]} for f in fragen]), encoding="utf-8")
                        suche = json.loads(subprocess.run([sys.executable, __file__, "--suche", str(pfad), str(auftraege)], check=True, capture_output=True, text=True).stdout)
                        aus["index_neu"] = {**index[name], "datei_mib": round(pfad.stat().st_size / 1024**2, 1), "modellserver_mib": ein.server.speicher(), **suche}
                print(f"fertig: {titel}, {name}", flush=True)
            aus["ordner"][titel] = {"dokumente": len(dokumente), "zeichen": sum(len(z) for x in dokumente for z in x["zeilen"]), "wege": {w: ergebnis[w] for w in LANGWEGE}, "index": index}
        aus["cpu"] = ein.server.cpu
    finally:
        ein.server.stopp()
    out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    z = ["ERGEBNIS", ""]
    for titel, o in aus["ordner"].items():
        z += [f"{titel}: {o['dokumente']} Unterlagen, {o['zeichen']} Zeichen (verfehlt)", "", "| Weg | " + " | ".join(f"{g} 7.000 | {g} 3.000" for g in gruppen) + " |", "|---" * (2 * len(gruppen) + 1) + "|"]
        z += [f"| {w} | " + " | ".join(W._quote(*werte[g][i]) for g in gruppen for i in (0, 1)) + " |" for w, werte in o["wege"].items()]
        z.append("")
    z += ["Index und Suche (neu, mit Ablenkung): " + json.dumps(aus["index_neu"], ensure_ascii=False), "", f"Maschine: {aus['cpu']} [Cloud, GitHub-Läufer, nur AVX2]."]
    print("\n".join(z))


def lade_fragen() -> tuple[list[dict], dict[str, list[dict]]]:
    d = json.loads(H.SATZ.read_text(encoding="utf-8"))
    halb = {f["id"]: f["haelfte"] for f in H.lade_satz()[1]}
    fragen = [{**f, "haelfte": halb[f["id"]]} for f in d["fragen"]]
    fragen += [{**f, "haelfte": "bestaetigung"} for f in json.loads(BESTAETIGUNG.read_text(encoding="utf-8"))["fragen"]]
    return fragen, {h: [f for f in fragen if f["haelfte"] == h] for h in ("entwicklung", "messung", "bestaetigung")}


def grosser_ordner() -> list[dict]:
    dokumente = json.loads(H.SATZ.read_text(encoding="utf-8"))["dokumente"]
    namen = {x["datei"] for x in dokumente}
    return dokumente + [x for x in A.erzeuge(1_500_000, 1) if x["datei"] not in namen]


def suche_in_datei(pfad: Path, auftraege: Path) -> None:
    """Eigener Prozess: liest den Index von der Platte und sucht, damit Zeit und Speicher der Suche allein gemessen werden."""
    fragen = json.loads(auftraege.read_text(encoding="utf-8"))
    c = sqlite3.connect(pfad)
    start = time.perf_counter()
    matrix = []
    for (blob,) in c.execute("SELECT v FROM vektor ORDER BY id"):
        v = array.array("f")
        v.frombytes(blob)
        matrix.append(v)
    laden, zeiten = time.perf_counter() - start, []
    for f in fragen:
        start = time.perf_counter()
        H.zusammen(H.rang_volltext(c, V.anfrage(f["frage"], "teilstueck")), naechste(matrix, f["vektor"]))
        zeiten.append(time.perf_counter() - start)
    print(json.dumps({"laden_s": round(laden, 2), "suche_median_s": round(statistics.median(zeiten), 2), "suche_max_s": round(max(zeiten), 2), "spitze_mib": eigene_spitze_mib()}))


def alle_raenge(dokumente: list[dict], fragen: list[dict], ein: Einbetter, abschnitt: str, vorsatz: str, qv: dict) -> tuple[list[dict], dict, dict, list, float]:
    """Abschnitte, Ranglisten je Mischregel, die der beiden Teile allein, die Vektoren und die Zeit zum Einbetten."""
    groesse, kontext = ABSCHNITTE[abschnitt]
    vq, vp = VORSAETZE[vorsatz]
    teile = teile_aus(dokumente, groesse, kontext)
    start = time.perf_counter()
    matrix = [ein(eingabe(a, vp)) for a in teile]
    dauer = time.perf_counter() - start
    for f in fragen:
        if (vq, f["id"]) not in qv:
            qv[vq, f["id"]] = ein(vq + f["frage"])
    c = V.index(teile, "trigram")
    gemischt: dict[str, dict] = {}
    allein: dict[str, dict] = {"nur Wortstücke": {}, "nur Vektor": {}}
    for f in fragen:
        wort, vektor = H.rang_volltext(c, V.anfrage(f["frage"], "teilstueck")), naechste(matrix, qv[vq, f["id"]])
        allein["nur Wortstücke"][f["id"]], allein["nur Vektor"][f["id"]] = wort, vektor
        for regel, rang in mischen(wort, vektor).items():
            gemischt.setdefault(regel, {})[f["id"]] = rang
    return teile, gemischt, allein, matrix, dauer


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--suche", type=Path, nargs=2, help="intern: Index-Datei und Fragen")
    ap.add_argument("--nur-gross", action="store_true")
    ap.add_argument("--lang", action="store_true")
    a = ap.parse_args(argv)
    if a.suche:
        suche_in_datei(*a.suche)
        return 0
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.nur_gross:
        nur_gross(a.out)
        return 0
    if a.lang:
        lang(a.out)
        return 0

    dokumente = json.loads(H.SATZ.read_text(encoding="utf-8"))["dokumente"]
    fragen, haelften = lade_fragen()
    ein, qv = Einbetter(a.out.with_suffix(".log")), {}
    aus: dict = {"varianten": {}, "allein": {}}

    try:
        behalten = {}
        for abschnitt in ABSCHNITTE:
            for vorsatz in VORSAETZE:
                teile, gemischt, allein, matrix, _ = alle_raenge(dokumente, fragen, ein, abschnitt, vorsatz, qv)
                for regel, rang in gemischt.items():
                    aus["varianten"][" | ".join((abschnitt, vorsatz, regel))] = {h: [zaehle(rang, teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}
                for name, rang in allein.items():
                    aus["allein"][" | ".join((abschnitt, vorsatz, name))] = {h: [zaehle(rang, teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}
                behalten[abschnitt, vorsatz] = (teile, gemischt, allein, matrix)
                print(f"fertig: {abschnitt}, {vorsatz}", flush=True)
        wahl = min(aus["varianten"], key=lambda n: tuple(x[0] for x in aus["varianten"][n]["entwicklung"]))
        aus["gewaehlt"] = wahl
        heute = " | ".join(HEUTE)

        # Die bisher verfehlten reinen Synonymfälle: auf welchem Platz steht die nötige Stelle je Weg?
        teile, gemischt, allein, matrix = behalten[HEUTE[0], HEUTE[1]]
        faelle = []
        for f in haelften["messung"]:
            if H.ohne_gemeinsames_stueck(f["frage"], f["noetig"]) and not H.gefunden(gemischt[HEUTE[2]][f["id"]], teile, f, 7000):
                ziel = next(i for i, t in enumerate(teile) if t["datei"] == f["datei"] and V._glatt(f["noetig"][0]) in V._glatt(t["inhalt"]))
                platz = lambda rang: rang.index(ziel) + 1 if ziel in rang else None  # noqa: E731
                faelle.append({"frage": f["frage"], "noetig": f["noetig"][0], "platz_wort": platz(allein["nur Wortstücke"][f["id"]]), "platz_vektor": platz(allein["nur Vektor"][f["id"]]), "platz_gemischt": platz(gemischt[HEUTE[2]][f["id"]])})
        aus["fehlfaelle"] = faelle

        # Einbindung: GGUF gegen Original, dieselben Texte
        ref = original([eingabe(t, "") for t in teile] + [f["frage"] for f in fragen])
        ref_teile, ref_fragen = ref[: len(teile)], ref[len(teile):]
        gleich = [sum(x * y for x, y in zip(p, q)) for p, q in zip(matrix + [qv["", f["id"]] for f in fragen], ref)]
        rang_ref = {f["id"]: naechste(ref_teile, ref_fragen[i]) for i, f in enumerate(fragen)}
        aus["original"] = {"kosinus_min": round(min(gleich), 4), "kosinus_median": round(statistics.median(gleich), 4),
                           "nur_vektor": {h: [zaehle(rang_ref, teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}}

        # Großer Ordner
        gross = grosser_ordner()
        aus["gross"] = {"dokumente": len(gross), "zeichen": sum(len(z) for x in gross for z in x["zeilen"]), "varianten": {}}
        for n, name in enumerate(dict.fromkeys((heute, wahl))):
            abschnitt, vorsatz, regel = name.split(" | ")
            start = time.perf_counter()
            teile, gemischt, allein, matrix, dauer = alle_raenge(gross, fragen, ein, abschnitt, vorsatz, qv)
            aus["gross"]["varianten"][name] = {h: [zaehle(gemischt[regel], teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}
            if n == 0:
                aus["gross"]["nur Wortstücke"] = {h: [zaehle(allein["nur Wortstücke"], teile, fs, g) for g in H.GRENZEN] for h, fs in haelften.items()}
                with tempfile.TemporaryDirectory() as t:
                    pfad, auftraege = Path(t) / "index.sqlite", Path(t) / "fragen.json"
                    start = time.perf_counter()
                    index_datei(pfad, teile, matrix)
                    schreiben = time.perf_counter() - start
                    auftraege.write_text(json.dumps([{"frage": f["frage"], "vektor": qv[VORSAETZE[vorsatz][0], f["id"]]} for f in fragen]), encoding="utf-8")
                    suche = json.loads(subprocess.run([sys.executable, __file__, "--suche", str(pfad), str(auftraege)], check=True, capture_output=True, text=True).stdout)
                    aus["gross"]["index"] = {"abschnitte": len(teile), "einbetten_s": round(dauer, 1), "schreiben_s": round(schreiben, 1), "datei_mib": round(pfad.stat().st_size / 1024**2, 1),
                                             "modellserver_mib": ein.server.speicher(), **suche}
        aus["cpu"], aus["threads"] = ein.server.cpu, ein.server.threads
    finally:
        ein.server.stopp()

    a.out.write_text(json.dumps(aus, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(bericht(aus))
    return 0


def bericht(aus: dict) -> str:
    def q(x) -> str:
        return W._quote(*x)

    def zeile(name: str, w: dict) -> str:
        return f"| {name} | " + " | ".join(q(w[h][g]) for h in ("bestaetigung", "messung", "entwicklung") for g in (0, 1)) + " |"

    kopf = ["| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |", "|---|---|---|---|---|---|---|"]
    heute, wahl = " | ".join(HEUTE), aus["gewaehlt"]
    z = ["ERGEBNIS", "", f"Gewählt an „entwicklung“: {wahl.replace(' | ', ', ')}", "", "Kleiner Ordner (verfehlt):", *kopf,
         zeile("nur Wortstücke", aus["allein"]["600 Zeichen | ohne Vorsatz | nur Wortstücke"]), zeile("bisher", aus["varianten"][heute]), zeile("gewählt", aus["varianten"][wahl]), ""]
    g = aus["gross"]
    z += [f"Großer Ordner: {g['dokumente']} Unterlagen, {g['zeichen']} Zeichen (verfehlt):", *kopf, zeile("nur Wortstücke", g["nur Wortstücke"]),
          *[zeile("bisher" if n == heute else "gewählt", w) for n, w in g["varianten"].items()], "", "Index:", json.dumps(g["index"], ensure_ascii=False), ""]
    z += ["Einbindung (GGUF gegen Original): " + json.dumps(aus["original"], ensure_ascii=False), "", "Bisher verfehlte reine Synonymfälle (Platz der nötigen Stelle):"]
    z += [f"- {f['frage']} -> Wort {f['platz_wort']}, Vektor {f['platz_vektor']}, gemischt {f['platz_gemischt']} | {f['noetig']}" for f in aus["fehlfaelle"]]
    z += ["", "Nur Wirkung einzelner Teile (kleiner Ordner):", *kopf, *[zeile(n.replace(" | ", ", "), w) for n, w in aus["allein"].items()], "", "Alle Varianten (kleiner Ordner):", *kopf,
          *[zeile(n.replace(" | ", ", "), w) for n, w in aus["varianten"].items()], "", f"Maschine: {aus['cpu']}, {aus['threads']} Threads [Cloud, GitHub-Läufer, nur AVX2]."]
    return "\n".join(z)


if __name__ == "__main__":
    raise SystemExit(main())
