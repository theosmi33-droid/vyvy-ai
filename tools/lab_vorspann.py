"""Der vorgerechnete Vorspann in der Messsuite (Messweg NVP): jede Sitzung hat wie im Dienst einen eigenen Slot (SlotBroker) und beginnt mit dem geladenen Vorspann (vyvy_core/vorspann.py), statt ihn selbst zu lesen.
Verglichen wird mit dem Weg NV am selben Server: antwortet das Modell gleich?

Ein Unterschied zum Dienst: dort muss der Systemtext wortgleich der neutrale des Programms sein. Die Suite arbeitet nur mit synthetischen Daten und schaltet je Fall Websuche oder Region; hier gilt deshalb jeder Systemtext."""

from __future__ import annotations

import os
from pathlib import Path

from vyvy_core.llm import LlamaServer
from vyvy_core.slot_broker import SlotBroker, SlotChat, owner_key
from vyvy_core.vorspann import Vorspann, _hash


class _Zaehlend:
    """Der Client des Modellservers; zählt, wie oft ein Vorspann geladen und wie oft er gerechnet und abgelegt wurde."""

    def __init__(self, server: LlamaServer) -> None:
        self._server, self.geladen, self.gerechnet = server, 0, 0

    def restore_slot(self, slot: int, name: str) -> bool:
        ok = self._server.restore_slot(slot, name)
        self.geladen += ok
        return ok

    def save_slot(self, slot: int, name: str) -> bool:
        ok = self._server.save_slot(slot, name)
        self.gerechnet += ok
        return ok

    def __getattr__(self, name):
        return getattr(self._server, name)


class LaborVorspann(Vorspann):
    def __init__(self, server, ordner: Path) -> None:
        self._gesehen: dict[str, None] = {}
        super().__init__(server, ordner, lambda: tuple((s, []) for s in self._gesehen))
        self.platz = 24  # so viele Fassungen (Systemtext und Werkzeugliste) kommen in einem Satz vor; der Plattenplatz der Messumgebung reicht dafür

    def schluessel(self, messages: list[dict], tools: list | None) -> str:
        if not messages or messages[0].get("role") != "system":
            return ""
        self._gesehen[messages[0]["content"]] = None
        return f"vorspann-{_hash(messages[0]['content'])}-{_hash(tools or [])}.bin"


class Sitzungen:
    """Ein SlotBroker mit Vorspann für alle Gespräche eines Suite-Laufs."""

    def __init__(self, url: str) -> None:
        ordner = os.environ.get("VYVY_SLOT_ORDNER", "").strip()
        if not ordner:
            raise SystemExit("Der Weg NVP braucht VYVY_SLOT_ORDNER: den Ordner, den der Modellserver mit --slot-save-path benutzt")
        self.zaehler = _Zaehlend(LlamaServer(url, timeout=600))
        self.broker = SlotBroker(self.zaehler)
        self.broker.vorspann = LaborVorspann(self.zaehler, Path(ordner))

    def chat(self, gespraech: str) -> SlotChat:
        return SlotChat(self.broker, owner_key("labor", gespraech))

    def ende(self) -> dict:
        self.broker.vorspann.aufraeumen()
        return {"geladen": self.zaehler.geladen, "gerechnet": self.zaehler.gerechnet}
