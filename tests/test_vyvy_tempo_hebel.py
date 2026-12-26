"""tools/live/tempo_hebel.py: Aufteilung, Vorwärmen und Vergleich ohne Modell."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "tools" / "live")]
import tempo_hebel as T  # noqa: E402


def _anfrage(aufgabe: str, system: str, art: str = "mail") -> dict:
    return {"aufgabe": aufgabe, "art": art, "nr": 1, "body": {"messages": [{"role": "system", "content": system}, {"role": "user", "content": aufgabe}], "max_tokens": 9}}


def test_jede_anfrage_genau_einmal_und_gleiche_anfaenge_in_bloecken():
    anfragen = [_anfrage(f"a{i}", "eins") for i in range(20)] + [_anfrage(f"b{i}", "zwei") for i in range(5)]
    teile = T.teile(anfragen, 4, block=12)
    assert sorted(a["aufgabe"] for t in teile for a in t) == sorted(a["aufgabe"] for a in anfragen)
    assert max(len(t) for t in teile) == 12


def test_je_anfang_wird_einmal_vorgewaermt_und_nicht_gezaehlt(monkeypatch):
    gesehen = []

    def falsch(url, body, frist_s):
        gesehen.append(body)
        return {"choices": [{"message": {"content": "ja"}, "finish_reason": "stop"}], "timings": {"prompt_n": 10, "prompt_ms": 1000.0, "predicted_n": 4, "predicted_ms": 2000.0}}

    geleert = []
    monkeypatch.setattr(T, "frage", falsch)
    monkeypatch.setattr(T, "leeren", lambda url, frist_s: geleert.append(url))
    strom = _anfrage("x", "s")
    strom["body"].update(stream=True, stream_options={"include_usage": True})
    doc = T.messen([strom, _anfrage("y", "s")], "http://unbenutzt")
    assert not any("stream" in b or "stream_options" in b for b in gesehen)
    assert [b["max_tokens"] for b in gesehen] == [1, 9, 9] and gesehen[0]["messages"][-1]["content"] == "Hallo"
    assert len(geleert) == 1 and len(doc["kalt"]) == 1 and [z["aufgabe"] for z in doc["anfragen"]] == ["x", "y"]


def test_bericht_vergleicht_je_anfrage_und_nennt_andere_antworten():
    def doc(ms: float, antwort: str) -> dict:
        t = {"prompt_n": 10, "prompt_ms": ms, "predicted_n": 4, "predicted_ms": ms}
        return {"kalt": [{"timings": t}], "speicher_kib": {"VmHWM": 2 * 1024**2}, "anfragen": [{"aufgabe": "x", "art": "mail", "nr": 1, "timings": t, "antwort": antwort}]}

    text = T.bericht({"basis": [doc(1000.0, "a")], "neu": [doc(500.0, "b")]})
    assert "-50.0 %" in text and "Andere Antwort in „neu“ (lesen): x" in text and "| 2.0 |" in text


def test_messschalter_sind_ohne_angabe_aus(monkeypatch):
    import live

    for name in ("VYVY_VORGRIFF", "VYVY_LADEN", "VYVY_DRAFTER"):
        monkeypatch.delenv(name, raising=False)
    ohne = live.server_befehl("llama-server", "m.gguf", True, 4)
    assert "--spec-type" not in ohne and "--load-mode" not in ohne and "-md" not in ohne

    monkeypatch.setenv("VYVY_VORGRIFF", "dflash")
    monkeypatch.setenv("VYVY_DRAFTER", "d.gguf")
    monkeypatch.setenv("VYVY_LADEN", "ohne-mmap")
    mit = live.server_befehl("llama-server", "m.gguf", True, 4)
    assert mit[-2:] == ["-md", "d.gguf"] and mit[mit.index("--load-mode") + 1] == "none" and mit[mit.index("--spec-type") + 1] == "draft-dflash"
