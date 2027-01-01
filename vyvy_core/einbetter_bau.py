"""Setzt die Modelldatei der Ordnersuche auf diesem Rechner aus IBMs Original zusammen, nur mit der Standardbibliothek.

Das Rezept entsteht beim Paketbau (tools/live/ordner_einbetter.py rezept): der Kopf der geprüften GGUF-Datei (Angaben und Wortliste, keine Gewichte) und je Gewicht der Name im Original,
die Rechnung und die Stelle in der Datei. Die Gewichte kommen allein aus dem Original. Das Ergebnis gilt nur, wenn Größe und SHA-256 genau der geprüften Datei entsprechen (core/ordner_einbetter.json).
Die Rechnung „q8_0“ folgt gguf-py/gguf/quants.py von llama.cpp bis auf das letzte Bit."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
import zlib
from array import array
from pathlib import Path

BLOCK = 32
MARKE = b"VYVYREZEPT1\n"


class BauFehler(Exception):
    pass


def f32(x: float) -> float:
    """Auf einfache Genauigkeit gerundet, wie NumPy mit float32 rechnet."""
    return array("f", (x,))[0]


def als_f32(roh: bytes, art: str) -> array:
    if art == "F32":
        werte = array("f")
        werte.frombytes(roh)
    elif art == "BF16":  # die oberen 16 Bit eines float32
        voll = bytearray(len(roh) * 2)
        voll[2::4], voll[3::4] = roh[0::2], roh[1::2]
        werte = array("f")
        werte.frombytes(bytes(voll))
    else:
        raise BauFehler(f"Zahlenart {art} im Original ist nicht vorgesehen.")
    if sys.byteorder != "little":
        raise BauFehler("Dieser Rechner speichert Zahlen in anderer Reihenfolge.")
    return werte


def q8_0(werte: array) -> bytes:
    """Je 32 Werte: Maßstab (float16) und 32 ganze Zahlen; gerundet wird von null weg."""
    if len(werte) % BLOCK:
        raise BauFehler("Ein Gewicht lässt sich nicht in Blöcke zu 32 teilen.")
    aus = bytearray()
    for i in range(0, len(werte), BLOCK):
        teil = werte[i:i + BLOCK]
        d = f32(max(map(abs, teil)) / 127.0)
        kehr = f32(1.0 / d) if d else 0.0
        aus += struct.pack("<e", d)
        aus += bytes([(int(p + 0.5) if p >= 0 else -int(0.5 - p)) & 255 for p in array("f", [w * kehr for w in teil])])
    return bytes(aus)


def rechne(roh: bytes, art: str, rechnung: str) -> bytes:
    if rechnung == "gleich":
        return roh
    if rechnung == "f32":
        return als_f32(roh, art).tobytes()
    if rechnung == "q8_0":
        return q8_0(als_f32(roh, art))
    raise BauFehler(f"Unbekannte Rechnung {rechnung}.")


class Original:
    """Eine safetensors-Datei: Länge des Kopfes, Kopf als JSON, dahinter die Gewichte."""

    def __init__(self, datei: Path):
        self.f = datei.open("rb")
        laenge = struct.unpack("<Q", self.f.read(8))[0]
        if not 0 < laenge < 10_000_000:
            raise BauFehler("Die Originaldatei hat nicht den erwarteten Aufbau.")
        self.kopf = {n: v for n, v in json.loads(self.f.read(laenge)).items() if n != "__metadata__"}
        self.anfang = 8 + laenge

    def lies(self, name: str) -> tuple[bytes, str]:
        e = self.kopf[name]
        von, bis = e["data_offsets"]
        self.f.seek(self.anfang + von)
        roh = self.f.read(bis - von)
        if len(roh) != bis - von:
            raise BauFehler("Die Originaldatei ist unvollständig.")
        return roh, e["dtype"]

    def close(self) -> None:
        self.f.close()


def packe_rezept(plan: dict, kopf: bytes) -> bytes:
    angaben = json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode()
    return MARKE + zlib.compress(struct.pack("<Q", len(angaben)) + angaben + kopf, 9)


def lies_rezept(daten: bytes) -> tuple[dict, bytes]:
    if not daten.startswith(MARKE):
        raise BauFehler("Das ist kein Rezept für die Ordnersuche.")
    inhalt = zlib.decompress(daten[len(MARKE):])
    laenge = struct.unpack("<Q", inhalt[:8])[0]
    return json.loads(inhalt[8:8 + laenge]), inhalt[8 + laenge:]


def baue(rezept: Path, original: Path, ziel: Path, sha256: str, sage=print) -> None:
    """Nach `ziel` zusammensetzen. Stimmt die Prüfsumme nicht, bleibt keine Datei zurück."""
    plan, kopf = lies_rezept(rezept.read_bytes())
    if plan["sha256"] != sha256:
        raise BauFehler("Rezept und festgelegte Prüfsumme passen nicht zusammen.")
    quelle = Original(original)
    teil = ziel.with_name(ziel.name + ".teil")
    try:
        with teil.open("wb") as f:
            f.write(kopf)
            gemeldet = -1
            for nr, g in enumerate(plan["gewichte"], 1):
                roh, art = quelle.lies(g["name"])
                daten = rechne(roh, art, g["rechnung"])
                if len(daten) != g["bytes"]:
                    raise BauFehler(f"Ein Gewicht hat nicht die erwartete Größe ({g['name']}).")
                if g["stelle"] < f.tell():
                    raise BauFehler("Das Rezept ist nicht aufsteigend geordnet.")
                f.write(bytes(g["stelle"] - f.tell()))  # Füllbytes bis zur Stelle
                f.write(daten)
                if (prozent := nr * 100 // len(plan["gewichte"])) // 10 != gemeldet // 10:
                    sage(f"  zusammengesetzt: {prozent} %")
                    gemeldet = prozent
            f.write(bytes(plan["bytes"] - f.tell()))
        h = hashlib.sha256()
        with teil.open("rb") as f:
            while block := f.read(1 << 20):
                h.update(block)
        if h.hexdigest() != sha256:
            raise BauFehler("Die zusammengesetzte Datei hat nicht die geprüfte Prüfsumme und wurde gelöscht.")
        os.replace(teil, ziel)
    except (KeyError, ValueError, OverflowError, zlib.error) as e:
        raise BauFehler(f"Rezept oder Original sind beschädigt ({type(e).__name__}).") from None
    finally:
        quelle.close()
        teil.unlink(missing_ok=True)
