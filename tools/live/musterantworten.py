"""Das Musterantwort-Tor: Lässt die eigene Prüfung eine richtige Antwort durch, und hält sie eine falsche auf? Ohne Sprachmodell.

Ein Ersatz-Modellserver liefert zu jeder Frage die vorab geschriebene richtige Antwort des Satzes (`soll`). Der Dienst dahinter ist der echte: Er liest die Dateien, rechnet, prüft und zeigt oder hält zurück.
Danach dasselbe mit verfälschten Antworten: In jeder steht genau eine Zahl oder ein Datum falsch, sonst ist sie gleich.

    python tools/live/musterantworten.py lauf --satz research/acceptance/dateifragen/alltag-ungesehen-2.json [--teil 1/4] --out aus/muster-1.json
    python tools/live/musterantworten.py bericht aus/muster-*.json [--gruende]

Frei heißt: im ersten Anlauf, ganz, ohne Markierung, Status „answered“. Der Ersatz ruft keine Werkzeuge auf; ein echtes Modell könnte Zwischenschritte rechnen lassen und käme dann durch. Das Tor misst also, wie viel ohne
dieses Zutun geht: was das Programm vorher selbst rechnet und was die Prüfung als belegt erkennt."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live")]
import dateifragen as DF  # noqa: E402
import smoke  # noqa: E402

from vyvy_core import dienst as D  # noqa: E402
from vyvy_core import verify as V  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402

HEUTE = dt.date(2026, 12, 23)  # der Tag, für den die Sätze geschrieben sind


class Ersatz:
    """Antwortet auf jede Anfrage mit `text`; merkt sich, was der Kern in Korrekturen verlangt."""

    def __init__(self) -> None:
        self.text, self.anfragen = "", []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, doc) -> None:
                roh = json.dumps(doc).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def do_GET(self):
                self._json([{"id": 0}, {"id": 1}] if self.path == "/slots" else {"status": "ok"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if self.path != "/v1/chat/completions":
                    return self._json({"n_erased": 1})
                outer.anfragen.append(body)
                self._json({"choices": [{"finish_reason": "stop", "message": {"content": outer.text}}], "usage": {"completion_tokens": 1, "prompt_tokens": 1}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


_TAG = re.compile(r"(?<!\d)(\d{1,2})\.(?=\s?(?:\d{1,2}\.|Januar|Jänner|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember))")
_WERT = re.compile(r"(?<![\d.,'’])\d{1,3}(?:[.'’]\d{3})*(?:[.,]\d{2})?(?![\d]|[.,'’]\d|\.\s?(?:\d|[JFMASOND][a-zä]+))")


def verfaelscht(soll: str, muss: list[list[str]]) -> str:
    """Dieselbe Antwort mit einer falschen Pflichtangabe: ein Datum um einen Tag, sonst eine Zahl um eine Einheit ihrer ersten Ziffer verschoben. Leer, wenn keine Pflichtangabe eine Zahl ist."""
    ziele = {a for g in muss for a in g if re.search(r"\d", a)}
    for z in _TAG.finditer(soll):
        if any(a.startswith((z[0], "0" + z[0])) and soll[z.start():].startswith(a[: len(z[0])]) and a.strip() in soll for a in ziele):
            n = int(z[1])
            return soll[: z.start(1)] + f"{n + 1 if n < 28 else n - 1:0{len(z[1])}d}" + soll[z.end(1):]
    for z in _WERT.finditer(soll):
        if any(DF._kommt_vor(a, f" {z[0]} ") for a in ziele):
            neu = str(int(z[0][0]) % 9 + 1) + z[0][1:]
            return soll[: z.start()] + neu + soll[z.end():]
    return ""


def _glatt(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def lauf(faelle: list[dict]) -> list[dict]:
    aus = []
    D.heute = lambda: HEUTE
    for fall in faelle:
        for falsch in (False, True):
            server = Ersatz()
            with tempfile.TemporaryDirectory() as ordner, contextlib.redirect_stderr(io.StringIO()):
                dienst = D.Dienst(LlamaServer(server.url, timeout=30), Path(ordner) / "daten", nativ=True, rate_je_minute=6000)
                httpd = D.baue(dienst, "127.0.0.1", 0)
                threading.Thread(target=httpd.serve_forever, daemon=True).start()
                url = f"http://127.0.0.1:{httpd.server_address[1]}"
                s = smoke.rufe(url, "/v1/sitzung", "POST", {})[1]["sitzung"]
                for d in fall["dateien"]:
                    DF._hoch(url, s, d["name"], DF.baue(d))
                for i, f in enumerate(fall["fragen"], 1):
                    kaputt = verfaelscht(f["soll"], f["muss"]) if falsch else ""
                    server.text, server.anfragen = kaputt or f["soll"], []
                    code, doc = smoke.rufe(url, "/v1/antwort", "POST", {"frage": f["text"], "auswahl": f.get("auswahl", "")}, sitzung=s)
                    if falsch and not kaputt:
                        continue
                    text = doc.get("text", "")
                    ganz = _glatt(server.text) in _glatt(text)
                    aus.append({"id": f"{fall['id']}-{i}", "art": f["art"], "falsch": falsch, "http": code, "status": doc.get("status"), "anlaeufe": len(server.anfragen), "gezeigt": ganz and not V.UNGEPRUEFT.search(text),
                                "frei": code == 200 and doc.get("status") == "answered" and len(server.anfragen) == 1 and ganz and not V.UNGEPRUEFT.search(text),
                                "gruende": [[str(m["content"]) for m in b["messages"] if m.get("role") == "user"][-1][:400] for b in server.anfragen[1:]], "geschickt": server.text, "zeichen": len(text), "text": text})
                httpd.shutdown()
                httpd.server_close()
                dienst.beenden()
            server.httpd.shutdown()
            server.httpd.server_close()
    return aus


def bericht(erg: list[dict], gruende: bool = False) -> str:
    richtig, falsch = [r for r in erg if not r["falsch"]], [r for r in erg if r["falsch"]]
    frei = {r["id"] for r in richtig if r["frei"]}
    ernst = [r for r in falsch if r["id"] in frei]  # nur hier sagt das Aufhalten etwas: Sonst hält die Prüfung auch die richtige Antwort auf
    zeilen = [f"Richtige Antworten: {sum(r['frei'] for r in richtig)} von {len(richtig)} ohne Einschränkung; gezeigt nach mehreren Anläufen {sum(r['gezeigt'] and not r['frei'] for r in richtig)}",
              "- nicht frei: " + (", ".join(r["id"] for r in richtig if not r["frei"]) or "keine"),
              f"Verfälschte Antworten: {sum(not r['gezeigt'] for r in falsch)} von {len(falsch)} aufgehalten oder markiert", f"- davon, wo die richtige frei ist: {sum(not r['gezeigt'] for r in ernst)} von {len(ernst)}",
              "- durchgekommen: " + (", ".join(r["id"] for r in falsch if r["gezeigt"]) or "keine")]
    if gruende:
        zeilen += [f"\n{r['id']} [{r['status']}, {r['anlaeufe']} Anläufe]\n  Einwand: {(r['gruende'] or ['–'])[0]}\n  gezeigt: {r['text'][:400]}" for r in richtig if not r["frei"]]
    return "\n".join(zeilen)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="befehl", required=True)
    a_lauf, a_bericht = sub.add_parser("lauf"), sub.add_parser("bericht")
    a_lauf.add_argument("--satz", type=Path, required=True)
    a_lauf.add_argument("--teil", default="1/1")
    a_lauf.add_argument("--out", type=Path, required=True)
    a_bericht.add_argument("dateien", type=Path, nargs="+")
    a_bericht.add_argument("--gruende", action="store_true")
    a = ap.parse_args(argv)
    if a.befehl == "lauf":
        i, n = (int(x) for x in a.teil.split("/"))
        erg = lauf(json.loads(a.satz.read_text(encoding="utf-8"))["faelle"][i - 1 :: n])
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(erg, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        erg = sorted((r for p in a.dateien for r in json.loads(p.read_text(encoding="utf-8"))), key=lambda r: r["id"])
        print(bericht(erg, a.gruende))
    return 0


if __name__ == "__main__":
    sys.exit(main())
