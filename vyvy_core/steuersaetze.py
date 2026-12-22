"""Umsatzsteuersätze in Deutschland, Österreich und der Schweiz mit Zeitraum, Vorschrift und amtlicher Quelle: War ein ausgewiesener Satz an einem Tag im Land des Ausstellers in Kraft?

Beantwortet wird nur das, nie ob der Satz für die Ware oder Leistung der richtige ist. Ein Satz, der hier nicht steht, ist eine offene Prüfung und kein Fehlerurteil: Die Tabelle kann unvollständig sein, und im
Fernverkauf kann die Steuer eines anderen Landes auf der Rechnung stehen. Vor dem erfassten Zeitraum eines Landes wird nichts gesagt. Alle Zeilen gelesen am GEPRUEFT_AM an der genannten Stelle.
Die Kurzliste in vyvy_core/angaben.py (UMSATZSTEUER) ist die Quelle für das Modell; hier stehen die Zeiträume dazu.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

GEPRUEFT_AM = date(2026, 12, 22)
LAND = {"DE": "Deutschland", "AT": "Österreich", "CH": "der Schweiz"}
ERFASST_AB = {"DE": date(2020, 7, 1), "AT": date(2021, 1, 1), "CH": date(2018, 1, 1)}

_USTG_12 = ("§ 12 UStG", "https://www.gesetze-im-internet.de/ustg_1980/__12.html")
_USTG_24 = ("§ 24 Abs. 1 UStG", "https://www.gesetze-im-internet.de/ustg_1980/__24.html")
_USTG_28 = ("§ 28 Abs. 1 und 2 UStG", "https://www.gesetze-im-internet.de/ustg_1980/__28.html")
_BMF_2025 = ("§ 24 Abs. 1 UStG", "https://www.bundesfinanzministerium.de/Content/DE/Standardartikel/Themen/Steuern/das-aendert-sich-2025.html")
_RIS_10 = ("§ 10 UStG 1994", "https://www.ris.bka.gv.at/NormDokument.wxe?Abfrage=Bundesnormen&Gesetzesnummer=10004873&Paragraf=10")
_RIS_28 = ("§ 28 Abs. 52 UStG 1994", "https://www.ris.bka.gv.at/NormDokument.wxe?Abfrage=Bundesnormen&Gesetzesnummer=10004873&Paragraf=28")
_ESTV = ("Art. 25 MWSTG", "https://www.estv.admin.ch/de/mwst-steuersaetze-schweiz")
_ESTV_ALT = ("Art. 25 MWSTG", "https://www.gate.estv.admin.ch/mwst-webpublikationen/public/pages/displayDocs/cipherPrinterFriendly.xhtml?componentId=1028652&publicationId=1013189&cipherKeyDate=01.11.2019&language=de")


@dataclass(frozen=True)
class Satz:
    land: str
    prozent: Decimal
    ab: date
    bis: date | None  # None: ohne Enddatum in Kraft
    norm: str
    quelle: str
    nur: str = ""  # ein Satz, der nur in einem Teil des Landes gilt


def _s(land: str, prozent: str, ab: str, bis: str | None, fundstelle: tuple[str, str], nur: str = "") -> Satz:
    return Satz(land, Decimal(prozent), date.fromisoformat(ab), date.fromisoformat(bis) if bis else None, *fundstelle, nur)


SAETZE: tuple[Satz, ...] = (
    _s("DE", "16", "2020-07-01", "2020-12-31", _USTG_28),
    _s("DE", "5", "2020-07-01", "2020-12-31", _USTG_28),
    _s("DE", "19", "2021-01-01", None, _USTG_12),
    _s("DE", "7", "2021-01-01", None, _USTG_12),  # seit 01.01.2026 auch Speisen im Restaurant (Abs. 2 Nr. 15): der Satz ist derselbe, der Umfang nicht
    _s("DE", "5.5", "2021-01-01", None, _USTG_24),
    _s("DE", "9", "2024-01-01", "2024-12-05", _BMF_2025),
    _s("DE", "8.4", "2024-12-06", "2024-12-31", _BMF_2025),
    _s("DE", "7.8", "2025-01-01", "2026-12-31", _USTG_24),  # wird nach Abs. 5 jährlich zum 1. Januar neu festgesetzt
    _s("AT", "20", "2021-01-01", None, _RIS_10),
    _s("AT", "13", "2021-01-01", None, _RIS_10),
    _s("AT", "10", "2021-01-01", None, _RIS_10),
    _s("AT", "5", "2021-01-01", "2021-12-31", _RIS_28),
    _s("AT", "4.9", "2026-07-01", None, _RIS_10),  # Abs. 1a, BGBl. I Nr. 37/2026
    _s("AT", "19", "2021-01-01", None, _RIS_10, nur="Jungholz und Mittelberg"),  # Abs. 4
    _s("CH", "7.7", "2018-01-01", "2023-12-31", _ESTV_ALT),
    _s("CH", "2.5", "2018-01-01", "2023-12-31", _ESTV_ALT),
    _s("CH", "3.7", "2018-01-01", "2023-12-31", _ESTV_ALT),
    _s("CH", "8.1", "2024-01-01", None, _ESTV),
    _s("CH", "2.6", "2024-01-01", None, _ESTV),
    _s("CH", "3.8", "2024-01-01", "2027-12-31", _ESTV),  # Beherbergung, nach Art. 25 Abs. 4 längstens bis 31.12.2027
)


def prozent(x: Decimal) -> str:
    return f"{x.normalize():f}".replace(".", ",") + " %"


def aufzaehlung(teile: list[str]) -> str:
    return " und ".join([", ".join(teile[:-1]), teile[-1]]) if len(teile) > 1 else "".join(teile)


def _tag(d: date) -> str:
    return f"{d:%d.%m.%Y}"


def _treffer(satz: Decimal, land: str, tag: date) -> Satz | None:
    return next((s for s in SAETZE if s.land == land and s.prozent == satz and s.ab <= tag and (s.bis is None or tag <= s.bis)), None)


def _offen(satz: Decimal, laender: list[str], tag: date) -> str:
    """Der Satz für die Person, wenn der Steuersatz an keinem der Tage hinterlegt ist: mit dem nächsten Zeitraum, für den er es ist, sonst ohne Vermutung. Vor dem erfassten Zeitraum kann er auch gegolten haben:
    deshalb „hinterlegt“ und nie „galt nicht“."""
    kopf = f"Steuersatz {prozent(satz)} ist für {aufzaehlung(['die Schweiz' if x == 'CH' else LAND[x] for x in laender])} am {_tag(tag)} nicht hinterlegt"
    if zeiten := sorted((s for s in SAETZE if s.land in laender and s.prozent == satz and not s.nur), key=lambda s: min(abs((x - tag).days) for x in (s.ab, s.bis or s.ab))):
        s = zeiten[0]
        return f"{kopf}, wohl aber {f'vom {_tag(s.ab)} bis {_tag(s.bis)}' if s.bis else f'ab {_tag(s.ab)}'}; es zählt der Tag der Leistung"
    return f"{kopf} (Stand der Sätze: {_tag(GEPRUEFT_AM)}); möglich ist die Steuer eines anderen Landes"


def pruefungen(saetze: Iterable[Decimal], laender: Iterable[str], rechnungsdatum: date | None, leistung: Iterable[date] = ()) -> list[dict]:
    """[{"ok", "text"}] in der Form der Faktenkarte: ein Satz für alle bestätigten Steuersätze, je eine offene Prüfung für die übrigen. Leer, wenn Land oder Datum fehlt, das Datum vor dem erfassten Zeitraum
    liegt oder keine Steuer ausgewiesen ist. Es reicht, wenn der Satz am Rechnungsdatum oder an einem Tag der Leistung in einem der Länder in Kraft war."""
    laender = [x for x in dict.fromkeys(laender) if x in LAND]
    if rechnungsdatum is None or not laender:
        return []
    tage = list(dict.fromkeys([rechnungsdatum, *leistung]))
    if any(t < ERFASST_AB[x] for t in tage for x in laender):
        return []
    gut: dict[tuple[str, date], list[str]] = {}
    offen = []
    for satz in dict.fromkeys(s for s in saetze if s > 0):
        t = next(((s, tag) for tag in tage for x in laender if (s := _treffer(satz, x, tag))), None)
        if t is None:
            offen.append({"ok": False, "text": _offen(satz, laender, rechnungsdatum)})
        elif t[0].nur:
            offen.append({"ok": False, "text": f"Steuersatz {prozent(satz)} gibt es in {LAND[t[0].land]} nur für Umsätze in {t[0].nur}"})
        else:
            gut.setdefault((t[0].land, t[1]), []).append(prozent(satz))
    bestaetigt = [{"ok": True, "text": (f"Steuersatz {s[0]} gilt" if len(s) == 1 else f"Steuersätze {aufzaehlung(s)} gelten") + f" in {LAND[land]} am {_tag(tag)}" + ("" if tag == rechnungsdatum else " (Tag der Leistung)")}
                  for (land, tag), s in gut.items()]
    return bestaetigt + offen
