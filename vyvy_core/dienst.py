"""Der HTTP-Dienst des Assistenten: eine Seite im Browser und eine kleine Schnittstelle, ein Prozess, nur die Standardbibliothek.

Er verbindet, was es schon gibt, und fügt keine Regel hinzu: EIN Modellserver auf 127.0.0.1 (mit den Pflicht-Flags der Isolation), `SlotBroker` und `SessionRegistry` (je Sitzung ein eigener Slot und ein
eigener Assistant), `dialog.antworte` (der eine Weg von Produkt, Labor und Tests). Neu sind nur die Haut aus HTTP, Zeitgrenzen, Mengenbegrenzung und die ehrliche Antwort „alle Plätze belegt“.

  GET  /                      die Seite (vyvy_core/web/index.html, keine Schriften und Skripte von außen)
  GET  /lizenz                die Lizenz dieses Programms (Datei LICENSE), ohne Anmeldung; die Seite verlinkt sie und den Quellcode dauerhaft im Fußbereich (AGPL-3.0, Abschnitt 13)
  GET  /health                200 mit Zahlen, 503 solange das Sprachmodell nicht antwortet (nie Inhalte, nie Sitzungsnamen)
  POST /v1/sitzung            neue Sitzung; Antwort {"sitzung": "<zufällig>"}; sie trägt Slot und Verlauf
  POST /v1/antwort            {"frage": "...", "auswahl": "..."} mit Kopf X-Vyvy-Sitzung; Antwort {"text", "status", "abgeschnitten", "hinweise", ...} (synchron: nur für kurze Aufgaben und Programme ohne Zeitgrenze davor);
                              "abgeschnitten": true = der Text endet an der Längengrenze und ist nie "answered"; 413 mit "grund": "zu_lang" = die Eingabe ist zu groß für das Modell, Wiederholen hilft nicht
                              Wahlweise "land": DE|AT|CH, wenn der Aufrufer es kennt; ein Land in der Frage geht vor. Für Prüfprogramme trägt die Antwort dazu "befunde" (was das Programm nachgerechnet hat, je Datei),
                              "hinweise_12" (der Beweisprüfer, vyvy_core/beleghinweis.py) und "ungeprueft" (die markierten Stellen)
  POST /v1/auftrag            dieselbe Frage als Auftrag: sofort 202 {"auftrag": "<Kennung>", "status": "wartet"}; höchstens ein laufender Auftrag je Sitzung (sonst 409); sind alle Modellplätze belegt, wartet er der Reihe nach (Status „wartet“ mit der Stelle); für Proxys mit Zeitgrenze (100 s) und lange Antworten ohne GPU
  GET  /v1/auftrag/<id>       Status im Klartext {"status": wartet|denkt|liest_dateien|rechnet|prueft|fertig|fehler|abgebrochen, "text", "sekunden"}; bei fertig {"ergebnis": {wie /v1/antwort}}, bei fehler {"code", "fehler", "grund"}; solange er läuft, wahlweise {"vorab": {"gerechnet": [Zeilen des Programms], "entwurf": Text des Modells, Zahlen verdeckt}} (vyvy_core/vorschau.py);
                              ein Endergebnis wird einmal ausgeliefert und danach vergessen. Wer länger als --verwaist Sekunden nicht abfragt (Tab geschlossen), dessen Auftrag bricht der Dienst ab
  DELETE /v1/auftrag/<id>     bricht den Auftrag ab: die Verbindung zum Modellserver wird geschlossen, der Slot ist sofort frei; Aufträge leben nur im Arbeitsspeicher und enden mit dem Gespräch
  GET  /v1/datei/<name>       eine Datei der Sitzung (hochgeladen oder erzeugt; nur diese Sitzung)
  GET  /v1/karte/<name>       die Faktenkarte einer hochgeladenen Datei (vyvy_core/faktenkarte.py, ohne Modell): {"status": liest|fertig|keine, "karte"}; sie entsteht beim Hochladen und endet mit der Sitzung
  GET  /v1/dateien            die Dateien der Sitzung: {"dateien": [{"name", "groesse"}]}
  POST /v1/hochladen          eine Bürodatei (.docx .xlsx .pdf .xml) als Rohinhalt, Name im Kopf X-Vyvy-Dateiname (prozentkodiert), höchstens 10 MB, 20 Dateien und 30 MB je Sitzung (Uploads und Ergebnisse zusammen), 120 MB insgesamt (sonst 507)
  POST /v1/buero              ein Auftrag nach vyvy_core/bueroweg.py (Word, Excel, PDF, E-Rechnung lesen oder in einer NEUEN Datei ändern), ohne Modell; Antwort {"text", "dateien", "werte"}
  POST /v1/schnell            eine Schnellaktion nach vyvy_core/schnellweg.py (Umsatzsteuer, Prozent, Frist, Abstand, Prüfziffer): benannte Felder, ohne Modell, sofort; Antwort wie /v1/antwort
  POST /v1/abgleich           {"dateien": ["a.pdf", "b.xml"]}: zwei bis fünf Dateien der Sitzung Angabe für Angabe nebeneinander (vyvy_core/belegabgleich.py), ohne Modell; Antwort {"dateien", "zeilen", "zusammenfassung", "hinweise", "kurztext"}
  POST /v1/urteil             nur im Praxistest (--praxistest): {"auftrag", "urteil": verschickt|geaendert|nicht, "frage", "auswahl", "antwort", "grund"} wird auf diesem Rechner festgehalten (vyvy_core/praxistest.py)
  DELETE /v1/datei/<name>     nimmt eine Datei aus dem Gespräch (die Kopie des Dienstes, nie das Original); 409, solange ein Auftrag läuft
  DELETE /v1/sitzung          beendet die Sitzung und löscht ihren Slot
  POST /v1/fundstellen/auftrag {"frage": "...", "dateien": ["a.pdf"]}: wörtliche Stellen aus Dateien des Gesprächs, als Auftrag wie /v1/ordner/auftrag; Ergebnis {"art": "fundstellen", "status", "titel", "stellen", "hinweise", "text", "sekunden"}
  POST /v1/ordner             nur mit --ordner: {"frage": "..."}; Fundstellen aus dem verknüpften Ordner (vyvy_core/ordner_rag.py), wörtliche Zeilen, nie Modelltext; Antwort {"status", "text", "sekunden"}
  POST /v1/ordner/auftrag     nur mit --ordner: dieselbe Frage als Auftrag (abfragen und abbrechen wie /v1/auftrag); unter "vorab" stehen "stellen" (ungeprüfte Vorschau aus der Suche) und "fortschritt" [gelesen, gesamt]
  GET  /v1/ordner             nur mit --ordner: {"stand": "...", "liest_ein": bool, "fehler": "...", "freigaben": [...], "ordner": [...], "maske": {"an": bool, "verfuegbar": bool}}
  POST /v1/ordner/verknuepfen nur mit --ordner-modell: {"pfad": "C:\\Büro", "bestaetigt": true}; der Ordner, in dem freigegeben werden darf. Gelesen wird dadurch nichts
  POST /v1/ordner/waehlen     öffnet unter Windows den Ordnerdialog dieses Rechners und nennt nur den Pfad {"pfad"}; nie bei einem Dienst mit Zugangsschlüssel
  POST /v1/ordner/freigabe    nur mit --ordner: {"ordner": "Rechnungen", "bestaetigt": true}; gibt einen Unterordner („.“: alles) zum Lesen frei. Ohne Freigabe wird NICHTS gelesen
  POST /v1/ordner/widerruf    nur mit --ordner: {"ordner": "Rechnungen"} oder {} (alle); nimmt die Freigabe zurück und das Gelesene aus dem Index, eine laufende Ordnerfrage wird verworfen
  POST /v1/ordner/trennen     Verknüpfung, Freigaben und Index enden; die Dateien im Ordner bleiben unberührt
  POST /v1/ordner/maske       nur mit --ordner: {"an": bool}; die Zusatz-Maske für feste Muster (vyvy_core/maske.py, --maske-modell). Keine Sperre für Lohn- oder Gesundheitsangaben
  POST /v1/aktion             nur mit --aktionen: {"bitte": "...", "dateien": ["a.pdf"]}; ein Vorschlag nach vyvy_core/action_contract.py mit Fundstellen. Der Dienst führt NICHTS aus: Zeigen, Bestätigen und Ausführen gehören der einbindenden Anwendung
  POST /v1/aktion/auftrag     nur mit --aktionen: derselbe Vorschlag als Auftrag (abfragen und abbrechen wie /v1/auftrag); Abbrechen schließt die Verbindung zum Modellserver

Hochgeladene Dateien: Wer eine Datei selbst hochlädt, gibt genau diese Datei für genau dieses Gespräch frei. Sie wird gelesen, wie sie ist (auch Tabellen); die Zusatz-Maske gilt für sie nicht. Sie endet mit dem
Gespräch und kommt nie in den Ordner-Index.

Mandant und Sitzung kommen NIE aus den Worten oder Parametern der Person: der Mandant steht in der Einrichtung, die Sitzung vergibt der Dienst selbst (unratbar) und die Person nennt sie nur im Kopf.
Mit VYVY_DIENST_TOKEN ist für /v1 ein Bearer-Token nötig; ohne Token startet der Dienst nur auf der Loopback-Adresse (oder mit ausdrücklichem --ohne-token, wenn davor ein angemeldeter Zugang steht,
zum Beispiel die private Portweiterleitung eines Codespaces). Es gibt keinen ausgehenden Verkehr außer dem zum Modellserver auf 127.0.0.1, die Websuche ist aus. Anfragen und Antworten werden nie
protokolliert (Ausnahme: eine im Praxistest beurteilte Antwort): das Protokoll nennt Verb, Pfad (ohne Abfrage), Status und Dauer. Nachweisstand: Implementiert, getestet gegen einen Ersatz-Modellserver (tests/test_vyvy_dienst.py); nicht am echten Modell gemessen.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import signal
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import OrderedDict, deque
from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import acceptance as acc
from . import action_contract as AC
from . import fremdtext
from . import mikro_fundstelle as MF
from . import mikro_lesen as ML
from . import maske as MK
from . import ordner_index as OI
from . import ordner_rag as OR
from . import paketlage
from . import ordnerwahl
from . import bueroweg as BW
from . import quellenpflicht as QP
from . import kern as K
from . import schnellweg as SW
from . import vorlagen
from . import rechenfragen as RF
from . import antwortpruefung, bedeutung, belegabgleich, beleghinweis, buerodatei, dateien, dialog, faktenkarte, model_pack, vorschau, vorspann
from . import entwurf, entwurfsform
from . import angaben, belegurteil, entwurfstreue, fundstelle, schreibpruefung
from . import startkontext
from . import verify
from . import gespraechsdateien as GD
from . import nachrechnung as NR
from . import suche
from . import unterlagen_pruefung as U
from .auth import Identity, Ledger, Policy
from .cloud_sessions import SessionRegistry
from .data import NichtVerbundeneDaten
from .llm import Abgebrochen, Completion, EingabeZuLang, LlamaServer
from .praxistest import Protokoll
from .betriebssystem import auf_stopp_warten
from .router import Answer, Assistant
from .slot_broker import Overloaded, SlotBroker, SlotChat, flags_missing, owner_key

SEITE = Path(__file__).resolve().parent / "web" / "index.html"
LIZENZ = Path(__file__).resolve().parent.parent / "LICENSE"
QUELLE = "https://github.com/theosmi33-droid/vyvy-ai"  # wer eine geänderte Fassung betreibt, nennt mit VYVY_QUELLE_URL den Quellcode SEINER Fassung (AGPL-3.0, Abschnitt 13)
MAX_BODY = 64 * 1024
MAX_FRAGE = 4000
SPEICHER_MAX = 120 * 1024 * 1024  # all office files of all conversations together: the volatile memory of the container (/run/vyvy, 256 MB in service-check.yml) also holds logs and data
SPEICHER_VOLL = "Der Speicher des Dienstes für Dateien ist voll. Bitte später noch einmal versuchen oder ein Gespräch beenden."
MAX_AUSWAHL = 20000
NICHT_FREI = "Zu hochgeladenen Dateien schreibt die KI nichts frei. Vyvy zeigt dazu nur wörtliche Stellen, die Faktenkarte, den Belegvergleich und Rechnungen des Programms. Zum Schreiben oder Umformulieren bitte „Neues Gespräch“ wählen."
SCHREIBAKTIONEN = ("zahlungserinnerung", "rueckfrage", *(a for a in vorlagen.NAMEN if a != "zahlungserinnerung"))
NUR_STELLEN = "Wörtliche Stellen statt einer Antwort: Zu hochgeladenen Dateien schreibt die KI nichts frei."
DATEI_FREI = "Beschreiben Sie danach in Ihrer Frage, was mit der Datei geschehen soll. Das Ergebnis steht als neue Datei hier; das Original bleibt unverändert."
DATEI_WOERTLICH = "Fragen Sie danach nach dem, was Sie suchen. Vyvy zeigt die Stellen wörtlich; die KI schreibt zu Ihren Dateien nichts frei."
NICHT_GEZEIGT = 50  # so viele nicht durchsuchte Dateien nennt der Ordnerstand beim Namen, die Zahl nennt alle
VORSCHAU = 5  # Zeilen der ungeprüften Vorschau aus Dateien des Gesprächs
LESEN_HOECHSTENS = 12000  # Zeichen aus Dateien je Frage, zwei volle Dateien (bueroweg.MAX_TEXT); mehr kostet auf der CPU Minuten
UNVOLLSTAENDIG = "Diese Antwort ist unvollständig, weil sie zu lang geworden ist. Bitte verlangen Sie eine kürzere Fassung oder teilen Sie die Aufgabe in mehrere Teile auf."
BEARBEITUNG_ZU_LANG = "Die bearbeitete Fassung ist zu lang geworden und wurde deshalb verworfen. Bitte lassen Sie den Text in kürzeren Abschnitten bearbeiten."
KI_OHNE_ANTWORT = "Eine geprüfte Antwort der KI gibt es dazu nicht."
KI_ANDERE_ANGABE = "Den Text der KI zeige ich nicht: Er nannte eine andere Angabe als das Programm."
ZU_LANG = {  # was am meisten Platz braucht, bestimmt den Ausweg
    "text": "Ihr Text ist zu lang, das Sprachmodell kann ihn nicht auf einmal verarbeiten. Bitte kürzen Sie ihn oder schicken Sie ihn in mehreren Teilen.",
    "datei": "Was aus Ihren Dateien gelesen wurde, ist zu lang für das Sprachmodell. Bitte teilen Sie die Datei auf oder fragen Sie gezielter, zum Beispiel nach nur einer Datei.",
    "gespraech": "Das bisherige Gespräch ist zu lang geworden, das Sprachmodell kann es nicht mehr ganz verarbeiten. Bitte wählen Sie „Neues Gespräch“ und stellen Sie Ihre Frage dort; Dateien laden Sie dort neu hoch.",
}
DATEINAME = re.compile(r"[\w][\w .()-]{0,78}")
SITZUNG_KOPF = "X-Vyvy-Sitzung"
BELEGE_FRIST_S = 180.0  # so lange darf die Belegprüfung im Hintergrund auf sich warten lassen
_NETZHINWEIS = " Für aktuelle Angaben bitte die Websuche einschalten."  # aus kern.py; im Dienst gibt es keine Websuche, die man einschalten könnte


def ohne_netzhinweis(text: str) -> str:
    return text.replace(_NETZHINWEIS, "")
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def eigene_namen(env=None) -> frozenset[str]:
    """Unter welchen Namen der Dienst ohne Anmeldung antwortet: dieser Rechner, die Namen aus VYVY_NAMEN (durch Komma getrennt, für den Zugriff über das Büronetz) und im Codespace dessen eigene Adresse."""
    env = os.environ if env is None else env
    namen = [*LOOPBACK, *env.get("VYVY_NAMEN", "").split(",")]
    if env.get("CODESPACE_NAME") and env.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN"):
        namen.append(f"{env['CODESPACE_NAME']}-{env.get('PORT', '8000')}.{env['GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN']}")
    return frozenset(n.strip().lower() for n in namen if n.strip())
LEERLAUF_S = 1800.0  # ohne jeden Aufruf so lange: das Gespräch endet ganz (Verlauf, Slot, Dateien, Faktenkarten), nicht erst bei der Verdrängung
KARTE_WARTEN_S = 0.8  # so lange wartet das Hochladen auf die Faktenkarte; dauert sie länger (Texterkennung), fragt die Seite nach


def heute() -> dt.date:
    return dt.datetime.now().astimezone().date()


class _Mitschrift:
    """Ein Chat ohne Modell: hält fest, was der Kern als Erstes senden würde, und endet dann."""

    reset_error = ""

    def __init__(self) -> None:
        self.system, self.tools = "", []

    def reset_cache(self) -> bool:
        return True

    def complete(self, messages, tools=None, **_):
        self.system, self.tools = messages[0]["content"], list(tools or [])
        raise Abgebrochen("nur mitgeschrieben")


def quelle_url() -> str:
    """Die Adresse des Quellcodes für den Fußbereich: VYVY_QUELLE_URL oder das öffentliche Repository. Nur https; eine ungültige Angabe verhindert den Start, statt den Pflichtlink still zu verlieren."""
    url = os.environ.get("VYVY_QUELLE_URL", "").strip() or QUELLE
    teile = urllib.parse.urlsplit(url)
    if teile.scheme != "https" or not teile.hostname or re.search(r"[\s\x00-\x1f]", url):
        raise SystemExit(f"VYVY_QUELLE_URL muss eine vollständige https-Adresse sein, nicht „{url}“.")
    return url


class Begrenzer:
    """Ein Eimer je Schlüssel: `rate` Anfragen je Minute, Stoß bis `stoss`. Gibt zurück, wie viele Sekunden zu warten sind (0 = erlaubt)."""

    def __init__(self, rate: float, stoss: int, uhr=time.monotonic, maximal: int = 4096) -> None:
        self.rate, self.stoss, self.uhr, self.maximal = rate / 60.0, float(stoss), uhr, maximal
        self._eimer: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def pruefe(self, schluessel: str) -> float:
        jetzt = self.uhr()
        with self._lock:
            fuellung, zuletzt = self._eimer.pop(schluessel, (self.stoss, jetzt))
            fuellung = min(self.stoss, fuellung + (jetzt - zuletzt) * self.rate)
            erlaubt = fuellung >= 1.0
            self._eimer[schluessel] = (fuellung - 1.0 if erlaubt else fuellung, jetzt)
            while len(self._eimer) > self.maximal:
                self._eimer.popitem(last=False)
            return 0.0 if erlaubt else (1.0 - fuellung) / self.rate if self.rate > 0 else 60.0


class _Schlange:
    """Die Modellplätze, der Reihe nach vergeben: Eine Frage behält ihren Platz, bis sie fertig ist, weitere warten und sehen ihre Stelle."""

    def __init__(self, plaetze: int) -> None:
        self._frei, self._reihe, self._cv = plaetze, deque(), threading.Condition()

    @contextmanager
    def platz(self, warten_s: float, abbruch: threading.Event | None = None, melde=None):
        """Overloaded nach `warten_s`, Abgebrochen, sobald `abbruch` gesetzt ist; beides gibt die Stelle frei."""
        ich, ende, gesagt = object(), time.monotonic() + warten_s, None
        with self._cv:
            self._reihe.append(ich)
            try:
                while (vor := self._reihe.index(ich)) or not self._frei:
                    if abbruch is not None and abbruch.is_set():
                        raise Abgebrochen("beim Warten abgebrochen")
                    if (rest := ende - time.monotonic()) <= 0:
                        raise Overloaded(f"Kein freier Platz innerhalb von {warten_s:g} s")
                    if melde is not None and vor != gesagt:
                        gesagt = vor
                        melde({"art": "warten", "text": "Alle Plätze sind belegt. " + (f"Vor Ihnen {'wartet noch 1 Frage' if vor == 1 else f'warten noch {vor} Fragen'}" if vor else "Sie sind als Nächstes dran")})
                    self._cv.wait(min(rest, 0.2))
                self._frei -= 1
            finally:
                self._reihe.remove(ich)
                self._cv.notify_all()
        if gesagt is not None:
            melde({"art": "denken", "text": "Ich erfasse Ihre Anfrage"})
        try:
            yield
        finally:
            with self._cv:
                self._frei += 1
                self._cv.notify_all()


class _MerkeUeberlast:
    """Der Chat einer Sitzung; merkt sich, wie der letzte Aufruf endete: kein Slot frei, Eingabe zu lang, Antwort gekürzt. Der Kern fängt jeden OSError (auch Overloaded) als „Modell nicht erreichbar“, der Dienst muss sie
    unterscheiden können."""

    def __init__(self, chat) -> None:
        self._chat, self.abbruch, self.mitlesen = chat, None, None  # mitlesen: bekommt den Text, während das Modell ihn schreibt (vyvy_core/vorschau.py)
        self.anweisungen = ""  # die internen Anweisungen der letzten Aufrufe: Sie gehen nicht wörtlich an die Person (vyvy_core/fremdtext.py)
        self.neuer_zug()

    def neuer_zug(self, dateien: list[str] | None = None, vorab: list[tuple[str, dict]] | None = None) -> None:
        self.ueberlastet = self.zu_lang = self.gekuerzt = False
        self.vorab = vorab or []
        self.dateien, self._zeile, self._stelle = dateien or [], GD.namenszeile(dateien or []), None

    def complete(self, nachrichten, *a, **k):
        if self.abbruch is not None:  # ein Auftrag läuft: seine Anfrage an das Modell lässt sich abbrechen
            k["abbruch"] = self.abbruch
        if self.mitlesen is not None and not (k.get("schema") or k.get("grammar")) and getattr(self._chat, "liest_mit", False):  # ein Schritt in festem Format ist kein Text für die Person
            k["bei_text"] = self.mitlesen
        self.gekuerzt = False
        if self._zeile and GD.WERKZEUG in str(nachrichten[0].get("content")):  # der Kern mit dem Dateiwerkzeug, nicht die Bearbeitung eines markierten Textes
            if self._stelle is None:  # im ersten Schritt des Zuges steht die Frage der Person am Ende; danach kommen nur Schritte dazu
                self._stelle = max(i for i, m in enumerate(nachrichten) if m.get("role") == "user")
            nachrichten = GD.mit_namen(nachrichten, self._stelle, self._zeile)
        if intern := "\n".join(m["content"] for m in nachrichten if m.get("role") == "system" and isinstance(m.get("content"), str)):
            self.anweisungen = intern
        vorab, self.vorab = self.vorab, []
        if vorab and any(w["function"]["name"] == GD.WERKZEUG for w in k.get("tools") or []):  # der erste Schritt des Zuges: Das Programm liest, das Modell antwortet aus dem Gelesenen
            return Completion(text="", tool_calls=vorab)
        try:
            out = self._chat.complete(nachrichten, *a, **k)
        except Overloaded:
            self.ueberlastet = True
            raise
        except EingabeZuLang:
            self.zu_lang = True
            raise
        self.gekuerzt = getattr(out, "finish_reason", "stop") == "length"
        if k.get("tools") and not getattr(out, "tool_calls", None) and (aufruf := GD.aufruf_aus_text(out.text, self.dateien)):
            return replace(out, text="", tool_calls=[aufruf], finish_reason="stop")
        return out

    def __getattr__(self, name):
        return getattr(self._chat, name)


_WERKZEUGTEXT = re.compile(r'^\s*\{\s*"aktion"\s*:')
BELEGT = {"fehler": "Alle Plätze sind gerade belegt. Bitte in einigen Sekunden noch einmal senden.", "wiederholen_in_s": 5}


def _fehler_des_zuges(ans: Answer, chat: _MerkeUeberlast, groesstes: str) -> tuple[int, dict] | None:
    """Was der Dienst statt einer Antwort meldet; None, wenn es eine gibt."""
    if ans.trace.get("zu_lang") or (ans.status == "unavailable" and chat.zu_lang):  # auch nach ersten Funden: der Rohtext einer Datei ist keine Antwort
        return 413, {"fehler": ZU_LANG[groesstes], "grund": "zu_lang"}
    if ans.status == "unavailable" and chat.ueberlastet:
        return 503, BELEGT
    if ans.status == "unavailable":
        return 503, {"fehler": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt. Bitte noch einmal versuchen."}
    if _WERKZEUGTEXT.match(ans.text or "") or GD.ist_aufruf(ans.text):  # das Modell hat seinen Werkzeugaufruf als Text ausgegeben (Weg N, Messung 21.12.2026): nie als Antwort zeigen
        return 502, {"fehler": "Das Sprachmodell hat die Aufgabe nicht sauber abgeschlossen; es wurde nichts angezeigt. Bitte die Frage noch einmal stellen, bei langen Aufgaben mit weniger Dateien oder einer kürzeren Frage."}
    return None


AKTIV = ("wartet", "denkt", "liest_dateien", "rechnet", "prueft")
ERGEBNIS_S = 300.0  # ein fertiges, nie abgeholtes Ergebnis bleibt höchstens so lange im Arbeitsspeicher
UNBEKANNT_AUFTRAG = {"fehler": "Diesen Auftrag gibt es nicht (mehr). Bitte die Frage noch einmal senden."}


class _Auftrag:
    """Ein laufender oder gerade beendeter Auftrag einer Sitzung: nur Zustand und Ergebnis, nie die Frage; lebt im Arbeitsspeicher."""

    def __init__(self, kennung: str, jetzt: float) -> None:
        self.kennung, self.status, self.text, self.t0, self.zuletzt, self.fertig_um = kennung, "wartet", "Ich warte auf einen freien Platz", jetzt, jetzt, None
        self.abbruch, self.verlassen = threading.Event(), False
        self.gewartet, self.wartet_seit = 0.0, None  # auf einen freien Modellplatz
        self.code, self.doc, self.faden = 0, None, None
        self.gerechnet: list[str] = []  # was das Programm schon weiß, solange das Modell noch schreibt
        self.entwurf = ""  # was das Modell bisher geschrieben hat; die Person sieht es nur über vorschau.verdeckt
        self.stellen: list[dict] = []  # Ordnerfrage: ungeprüfte Vorschau aus der Suche
        self.fortschritt: list[int] | None = None  # Ordnerfrage: [gelesen, gesamt] der Eingabe des Modells
        self.aus_ordner = False  # das Ergebnis stammt aus dem Ordner: Mit einem Widerruf wird es verworfen


def _fundstellen(erg: MF.Ergebnis, t0: float) -> dict:
    return {"art": "fundstellen", "status": erg.status, "text": erg.text, "titel": MF.UEBERSCHRIFT, "stellen": list(erg.stellen), "hinweise": list(erg.hinweise), "sekunden": round(time.monotonic() - t0, 2)}


def _status_aus(m: dict) -> tuple[str, str] | None:
    """Der Schritt, den der Kern meldet, als Status des Auftrags in den Worten der Person."""
    art, text = m.get("art"), str(m.get("text") or "")
    if art == "warten":
        return "wartet", text
    if art == "denken":
        return "denkt", text.replace("deine Anfrage", "Ihre Anfrage")  # der Kern duzt, die Seite siezt
    if art == "rechnen":
        return "rechnet", text
    if art == "dokumente":
        return "liest_dateien", text
    if art == "recherche":  # ohne Websuche kann so nur das Werkzeug für die Bürodateien heißen; sein Aufruf (JSON) bleibt unsichtbar
        return "liest_dateien", "Ich lese Ihre Dateien"
    if art == "pruefen":
        return "prueft", text
    if art == "entwurf":
        return "denkt", "Ich schreibe die Antwort"
    return None


class Dienst:
    def __init__(self, server: LlamaServer, daten: Path, *, mandant: str = "live", max_sitzungen: int = 50, warten_s: float = 8.0, frist_s: float = 120.0, rate_je_minute: float = 20.0,
                 stoss: int = 5, token: str = "", slots: list[int] | None = None, uhr=time.monotonic, speicher_max: int = SPEICHER_MAX, nativ: bool = False, verwaist_s: float = 45.0,
                 slot_ordner: Path | None = None, vorrechnen: bool = True, vorspann_ordner: Path | None = None, vorspann_stand: dict | None = None, warten_auftrag_s: float = 900.0, dateihilfe: str = "lesen", praxistest: Path | None = None, erster_entwurf: bool = False, ordner: OR.OrdnerRag | None = None, aktionen: bool = False, ordner_merken: Path | None = None, dateien_woertlich: bool = False, paket: bool = False) -> None:
        self.paket = paket  # aus dem Windows-Paket ohne Konsole gestartet: Die Seite zeigt Einstiege, Status, Einstellungen und „Vyvy beenden“
        if dateihilfe not in GD.STUFEN:
            raise ValueError(f"Dateihilfe: {', '.join(GD.STUFEN)}")
        self.dateihilfe = dateihilfe
        self.dateien_woertlich = dateien_woertlich  # kleines Modell auf 8 GB: zu hochgeladenen Dateien nie freier Text, nur wörtliche Stellen
        self._eigene: dict[str, set[str]] = {}  # Sitzung -> selbst hochgeladene Dateien; von Vyvy erzeugte zählen nicht
        self.erster_entwurf = erster_entwurf  # bei diesem Modell wird ein Schreiben nicht zum Umschreiben zurückgegeben (vyvy_core/entwurfstreue.py)
        self.praxistest = Protokoll(praxistest) if praxistest else None  # nur im Test mit erfundenen Unterlagen; sonst wird nichts festgehalten
        self.lesemenge = max(4500, min(LESEN_HOECHSTENS, 3 * ((server.slot_kontext() if server is not None else 0) - 2400)))  # Zeichen aus Dateien je Frage: rund drei je Token, 2.400 Token für Anweisungen, Gespräch und Antwort
        self.server, self.daten, self.mandant, self.frist_s, self.token = server, Path(daten), mandant, frist_s, token
        self.nativ = nativ  # Weg N: das Modell ruft die Werkzeuge selbst auf (Messung Version 8); ohne gilt der JSON-Schritt (Weg S)
        self.speicher_max = speicher_max
        try:
            self.broker = SlotBroker(server, slots=slots, wait_s=warten_s)
        except ValueError as e:
            raise RuntimeError(f"Der Modellserver ist nicht bereit oder läuft ohne --slot-save-path: {e}") from None
        self.registry = SessionRegistry(self.broker, self._baue, max_sessions=max_sitzungen)
        self.schlange, self.warten_s, self.warten_auftrag_s = _Schlange(self.broker.status()["slots"]), warten_s, warten_auftrag_s
        self.begrenzer = Begrenzer(rate_je_minute, stoss, uhr)
        self.begrenzer_buero = Begrenzer(rate_je_minute * 3, stoss * 4, uhr)  # a file order needs no model: its own, wider bucket, so a few orders do not use up the questions
        self._ids: OrderedDict[str, float] = OrderedDict()  # vom Dienst vergebene Sitzungen und ihr letzter Aufruf; was nicht hier steht, kennt der Dienst nicht
        self._max_ids = max_sitzungen * 4
        self._lock = threading.Lock()
        self.who = Identity("person", mandant, frozenset({"buero"}))
        self.katalog = {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}
        self.beendet = threading.Event()
        self._uhr, self.verwaist_s = uhr, verwaist_s
        self._auftraege: dict[str, _Auftrag] = {}  # je Sitzung höchstens einer; nur im Arbeitsspeicher
        self._lock_a = threading.Lock()
        self._karten: dict[tuple[str, str], dict] = {}  # (Sitzung, Dateiname) -> Faktenkarte; nur im Arbeitsspeicher, endet mit der Sitzung
        self._lock_k = threading.Lock()
        self._beweise: dict[str, dict] = {}  # Sitzung -> {Belege: Ergebnis des Beweisprüfers}; nur im Arbeitsspeicher, endet mit der Sitzung
        self._beweis_offen: dict[str, list[str]] = {}  # Sitzung -> Dateien, die noch zu prüfen sind, wenn niemand wartet
        self._beweis_seit: dict[str, float] = {}  # Sitzung -> seit wann
        self._nachtrag: dict[str, list[dict]] = {}  # was ohne Modell beantwortet wurde und noch in den Verlauf der Sitzung gehört (die Sitzung kann gerade mit einer Frage beschäftigt sein)
        self._leser = threading.Semaphore(2)  # höchstens zwei Dateien zugleich lesen: die Texterkennung teilt sich die CPU mit dem Modell
        self._neutral: dict[dt.date, tuple] = {}
        self._lesen_n = 0  # wie viele Dateien gerade für die Faktenkarte gelesen werden: die Texterkennung braucht dieselben Kerne wie das Vorrechnen
        self._modell_seit, self._modell_n, self._vor_abbruch = 0.0, 0, threading.Event()  # wie viele Fragen gerade das Modell brauchen und wann die letzte endete
        self._vorrechner: threading.Thread | None = None
        self.ordner, self.aktionen, self._abgeglichen = ordner, aktionen, uhr()  # vor dem Vorrechner: der sieht nach, ob noch eingelesen wird
        self.ordner_merken, self._dialog = ordner_merken, threading.Lock()
        if ordner is not None:
            ordner.indexiere_start()
        if slot_ordner is not None:  # der Ordner, in den der Modellserver Slot-Zustände schreibt (--slot-save-path): nur damit lässt sich der Vorspann aufheben
            self.broker.vorspann = vorspann.Vorspann(server, slot_ordner, self._neutraler_anfang, lambda: heute(), vorspann_ordner, vorspann_stand)
            if vorrechnen:
                self._vorrechner = threading.Thread(target=self._rechne_vor, daemon=True)
                self._vorrechner.start()
        threading.Thread(target=self._wache, daemon=True).start()

    def _ordner_ruht(self):
        """Um jede Antwort des Modells: Solange sie läuft, belegt das Einlesen des Ordners keinen Speicher."""
        return self.ordner.antwortet() if self.ordner is not None else contextlib.nullcontext()

    def _baue(self, chat) -> Assistant:
        d = NichtVerbundeneDaten()
        chat = _MerkeUeberlast(chat)
        a = Assistant(chat, d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=lambda: heute())
        a.dienst_verlauf, a.dienst_chat, a.dienst_karten = [], chat, set()
        return a

    # ---- Vorspann ----
    def _neutraler_anfang(self, tag: dt.date | None = None) -> tuple:
        """Systemtext und volles Werkzeugverzeichnis, wie der Kern sie heute (oder an `tag`) ohne jede Angabe zur Person sendet: einmal ohne, einmal mit Dateien im Gespräch. Vom Kern selbst mitgeschrieben, nicht
        nachgebaut."""
        tag = tag or heute()
        anfang = self._neutral.get(tag)
        if anfang is None:
            aus = []
            for mit_dateien in (False, True):
                m = _Mitschrift()
                a = self._baue(m)
                a.today = lambda: tag
                a.buero_sink = (lambda auftrag: "") if mit_dateien else None
                a.nativ_verlauf = self.nativ
                dialog.antworte(a, self.who, "Hallo", self.katalog, web=False, verlauf=[], frist=60.0, nativ=self.nativ)
                aus.append((m.system, K.native_tools(K.registry(False, False, True, mit_dateien))))
            anfang = tuple(aus)
            self._neutral = {**{t: x for t, x in self._neutral.items() if t >= heute()}, tag: anfang}
        return anfang

    def _naechste_fassung(self) -> tuple | None:
        """Was in Ruhe als Nächstes zu rechnen ist, die häufigsten zuerst: (mit Dateien, Werkzeuge, None) für heute; ist heute alles da, dieselben Fassungen für die kommenden Tage, nur für die Platte."""
        v, anfang = self.broker.vorspann, self._neutraler_anfang()
        fassungen = [(int(mit), [t for t in anfang[int(mit)][1] if t["function"]["name"] in namen] if self.nativ else []) for mit, namen in vorspann.HAEUFIG]
        if not v.voll():  # mehr passt nicht: was fehlt, rechnet die erste Frage, die es braucht
            for mit, tools in fassungen:
                if not v.vorhanden(v.name(anfang[mit][0], tools)):
                    return mit, tools, None
        if v.schreibt:
            for mit, tools in fassungen:
                for tag in vorspann.kommende_tage(heute()):
                    if not v.auf_platte(v.name(self._neutraler_anfang(tag)[mit][0], tools)):
                        return mit, tools, tag
        return None

    def _rechne_vor(self) -> None:
        """In Ruhe die häufigsten Vorspanne rechnen, damit schon die erste Frage warm ist, auch am nächsten Morgen. Eine echte Frage geht immer vor: sie bricht die Rechnung ab, die danach weitergeht, wo sie stand."""
        chat, fehler = SlotChat(self.broker, owner_key("vyvy-dienst", "vorspann")), 0
        while not self.beendet.is_set() and fehler < 5 and not self.broker.vorspann.aus:
            offen = None
            try:
                self.broker.vorspann.pflege()
                offen = self._naechste_fassung()
                self._verwirf_alte_belege()
                if self._beweis_offen and self._modell_n == self._lesen_n == 0:
                    chat.reset_cache()  # ein Beleg im Gespräch geht vor
                    if self._pruefe_belege():
                        continue
                st = self.broker.status()
                platz = st["owned"] < st["slots"] or self.broker.slot_of(chat.owner) is not None  # nie den Slot eines ruhenden Gesprächs nehmen
                if offen and platz and not self._ordner_liest() and self._modell_n == self._lesen_n == 0 and self._uhr() - self._modell_seit > 1.0:
                    self._vor_abbruch = threading.Event()
                    if self._modell_n == self._lesen_n == 0:
                        chat.bereite_vor(*offen, self._vor_abbruch)
                    continue
                if not offen:
                    chat.reset_cache()  # fertig: der Slot ist wieder für alle da
            except Abgebrochen:
                pass
            except Exception:  # noqa: BLE001 - Vorrechnen ist eine Beschleunigung: misslingt es, rechnet die erste Frage selbst
                fehler += 1
            self.beendet.wait(5.0 if not offen else 1.0)
        chat.reset_cache()

    def _ordner_liest(self) -> bool:
        """Das Einlesen geht dem Vorrechnen vor: Beides zugleich braucht dieselben Kerne und auf 8 GB denselben Speicher (Praxislauf 52586690397: 22 Dateien in 298 s)."""
        return self.ordner is not None and self.ordner.liest_ein()

    def _verwirf_alte_belege(self) -> None:
        """Die Prüfung ist eine Zugabe. Kommt sie in `BELEGE_FRIST_S` nicht zustande (kein freier Platz, immer wieder unterbrochen), entfällt sie: Nichts wartet endlos."""
        with self._lock_k:
            for s in [s for s in self._beweis_offen if self._uhr() - self._beweis_seit.get(s, self._uhr()) > BELEGE_FRIST_S]:
                del self._beweis_offen[s]

    def _pruefe_belege(self) -> bool:
        """Ein Durchgang des Beweisprüfers für ein Gespräch, in einem freien Platz und nur in Ruhe; eine Frage bricht ihn ab, er beginnt danach neu. Falsch, wenn gerade kein Platz frei ist."""
        st = self.broker.status()
        if st["owned"] >= st["slots"]:
            return False
        with self._lock_k:
            sitzung, namen = next(iter(self._beweis_offen.items()))
        inhaber, self._vor_abbruch = owner_key(self.mandant, f"{sitzung}/belege"), threading.Event()
        abbruch, ergebnis = self._vor_abbruch, None
        if self._modell_n or self._lesen_n:
            return False

        def modell(nachrichten: list[dict], grammatik: str) -> str:
            with self._ordner_ruht(), self.broker.lease(inhaber) as platz:
                return self.broker.server.complete(nachrichten, slot=platz.slot, cache=platz.cache, grammar=grammatik, max_tokens=700, timeout=BELEGE_FRIST_S, abbruch=abbruch).text

        try:
            if bel := beleghinweis.belege(self.daten / "dateien" / sitzung, namen):
                ergebnis = beleghinweis.rechne(modell, bel)
        except Abgebrochen:
            return True  # bleibt offen
        except Exception:  # noqa: BLE001 - ein Hinweis ist eine Zugabe: misslingt er, gilt die Schnellspur allein
            bel = []
        finally:
            self.broker.release(inhaber)  # der Platz enthält den Beleg: gleich löschen
        with self._lock_k:
            if self._beweis_offen.get(sitzung) == namen:
                del self._beweis_offen[sitzung]
                if ergebnis is not None:
                    self._beweise.setdefault(sitzung, {})[frozenset(n for n, _ in bel)] = ergebnis
        return True

    # ---- Sitzungen ----
    def neue_sitzung(self) -> str:
        verdraengt = []
        with self._lock:
            sitzung = secrets.token_urlsafe(16)
            self._ids[sitzung] = self._uhr()
            while len(self._ids) > self._max_ids:
                verdraengt.append(self._ids.popitem(last=False)[0])
        for alte in verdraengt:  # a session pushed out is closed for real: its slot is erased and its uploaded files are gone (retention, DS-05)
            self.schliessen(alte)
        return sitzung

    def kenne(self, sitzung: str) -> bool:
        with self._lock:
            if sitzung not in self._ids:
                return False
            self._ids[sitzung] = self._uhr()
            return True

    def schliessen(self, sitzung: str) -> bool:
        with self._lock:
            self._ids.pop(sitzung, None)
        with self._lock_a:
            a = self._auftraege.pop(sitzung, None)
        if a is not None:  # ein laufender Auftrag endet mit dem Gespräch: erst die Verbindung zum Modell trennen, dann den Slot freigeben
            a.abbruch.set()
            if a.faden is not None and a.faden is not threading.current_thread():
                a.faden.join(5.0)
        ok = self.registry.close(self.mandant, sitzung)
        ok = self.broker.release(owner_key(self.mandant, sitzung)) and ok  # Vorschlag und Ordnerfrage belegen einen Platz, ohne ein Gespräch im Verzeichnis anzulegen
        ordner = self.daten / "dateien" / sitzung
        buerodatei.vergiss_ordner(ordner)
        with self._lock_k:
            for k in [k for k in self._karten if k[0] == sitzung]:
                del self._karten[k]
            self._nachtrag.pop(sitzung, None)
            self._beweise.pop(sitzung, None)
            self._eigene.pop(sitzung, None)
            if self._beweis_offen.pop(sitzung, None) is not None:
                self._vor_abbruch.set()  # die Prüfung eines beendeten Gesprächs hört sofort auf
        if ordner.is_dir():
            for f in ordner.iterdir():
                f.unlink(missing_ok=True)
            ordner.rmdir()
        return ok

    def beenden(self) -> None:
        """Alle Sitzungen enden und ihre Slots werden gelöscht (Abschaltung des Dienstes)."""
        with self._lock:
            ids = list(self._ids)
        for s in ids:
            self.schliessen(s)
        self.beendet.set()
        self._vor_abbruch.set()
        if self.ordner is not None:
            self.ordner.halte()
        if self._vorrechner is not None:
            self._vorrechner.join(5.0)  # eine Kopie auf die Platte darf noch fertig werden
        if self.broker.vorspann is not None:
            self.broker.vorspann.aufraeumen()

    # ---- Antworten ----
    def antworten(self, sitzung: str, frage: str, auswahl: str = "", land: str = "") -> tuple[int, dict]:
        return self._antworte(sitzung, frage, auswahl, land=land)

    def _antworte(self, sitzung: str, frage: str, auswahl: str = "", abbruch: threading.Event | None = None, melde=None, land: str = "", auftrag: _Auftrag | None = None) -> tuple[int, dict]:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if abbruch is None and (warten := self.begrenzer.pruefe(sitzung)) > 0:  # ein Auftrag wurde schon bei der Annahme gezählt
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        t0 = time.monotonic()
        if not auswahl.strip() and (doc := SW.erkenne(frage) or RF.kalenderfrage(frage, land, heute())) is not None:  # die ganze Eingabe ist eine Aufgabe für das Programm: kein Slot, kein Modell
            return self._schnell(sitzung, doc, frage, t0)
        datum = None if auswahl.strip() else RF.datumsrechnung(frage, land)  # Tage zählt das Programm, nie das Modell
        if datum is not None and RF.reine_datumsfrage(frage):
            return self._schnell(sitzung, datum, frage, t0)
        rechnung = SW.fuehre_aus(datum).split("\n")[0] if datum is not None else ""
        if rechnung and (schreibpruefung.ist_auftrag(frage) or entwurfsform.will_text(frage)) and dt.datetime.strptime(re.findall(r"\d{2}\.\d{2}\.\d{4}", rechnung)[-1], "%d.%m.%Y").date() < heute():
            rechnung = ""  # „innert 10 Tagen“ neben einem alten Rechnungsdatum meint ab heute: ein Tag in der Vergangenheit geht nie in ein Schreiben
        kdoc = None if rechnung or auswahl.strip() else RF.kalenderdoc(frage, land, heute())  # Feiertage und Zeiträume in einer Frage mit Beiwerk
        if kdoc is not None and RF.ohne_nebenfrage(frage, land, heute()) and not (QP.rechtlich(frage) or (q := QP.pruefe(frage, land)).fehlt or q.klar):  # nur Umstände daneben: kein Modell (Lauf 53026115458: 10 von 28 Texten verworfen, bis 236 s)
            return self._schnell(sitzung, kdoc, frage, t0)
        kalender = SW.fuehre_aus(kdoc) if kdoc else ""
        if pfade := self._nur_woertlich(sitzung):
            return self._antworte_woertlich(sitzung, frage, auswahl, pfade, rechnung or kalender, abbruch, auftrag, t0)
        zusatz = f"\n\n(Vom Programm gerechnet: {rechnung or kalender})" if rechnung or kalender else ""  # in einer Schreibbitte bekommt das Modell den fertigen Tag
        an_modell = frage + zusatz
        ordner = self.daten / "dateien" / sitzung

        vorhanden: list[str] = []  # die Dateien des Gesprächs, wenn der Zug beginnt
        gelesen = []  # wie viele Zeichen das Modell in diesem Zug aus Dateien bekam
        formen: dict[str, str] = {}  # dieselben Dateien in der Form, in der das Programm sie nachrechnet
        texte: dict[str, str] = {}  # was gelesen wurde, ungekürzt: Termine folgen oft erst aus zwei Dateien zusammen
        gerechnet: list[str] = []  # was das Programm zu dieser Frage selbst gerechnet hat: Liefert das Modell keinen brauchbaren Text, sieht die Person wenigstens das
        nachgerechnet: list[NR.Befund] = []  # was an den Belegen dieses Zuges stimmt und was nicht; die Prüfung der Antwort hält sich daran
        vorige: list[str] = []  # die letzte Frage der Person davor
        fuer_pruefer: dict = {"befunde": [], "hinweise_12": {"geprueft": False, "status": None, "dateien": [], "hinweise": []}}  # dieselben Befunde einzeln, für Programme (tools/live/blackbox.py)
        lesemenge = self.lesemenge

        def aus_der_frage() -> list[str]:
            return [z for z in U.befunde(frage + (f"\n\n„{auswahl.strip()}“" if auswahl.strip() else ""), "", heute().isoformat()) if "vom Programm gerechnet" in z]

        def zeige_gerechnetes() -> None:
            if melde is not None and (zeilen := list(dict.fromkeys([*gerechnet, *aus_der_frage()]))):
                melde({"art": "gerechnet", "zeilen": [belegurteil.neutral(z) for z in zeilen]})

        def buero(auftrag: str) -> str:
            auftrag = GD.auftrag_mit_dateinamen(auftrag, vorhanden)
            text = BW.werkzeug_aufruf(ordner, auftrag)
            voll = text
            wissen = GD.vom_programm(ordner, auftrag, f"{frage}\n{auswahl}", text, heute().isoformat())
            anteil = max(1500, lesemenge // max(1, len(GD.vorab(frage, vorhanden)) if self.dateihilfe == "lesen" else 1))
            if self.dateihilfe == "lesen" and len(text) > anteil:  # mehrere Dateien teilen sich den Platz im Gespräch: gekürzt mit Hinweis statt „zu lang“
                text = text[:anteil].removesuffix(BW.GEKUERZT) + BW.GEKUERZT
                buerodatei.merke_hinweise(ordner, ["Ihre Dateien sind zusammen zu lang für eine Frage: Gelesen wurde jeweils der Anfang. Fragen Sie nach einer einzelnen Datei, wenn etwas fehlt."])
            erwartet = {json.loads(x["auftrag"])["datei"] for _, x in GD.vorab(frage, vorhanden)}  # leer, wenn das Modell unter vielen Dateien selbst wählt: Dann fehlt vielleicht eine, und nichts wird gerechnet
            if (datei := GD.gelesene_datei(auftrag)) and datei not in texte:
                texte[datei], formen[datei] = voll, BW.nachrechenform(ordner, datei, voll)
                je_datei = NR.pruefe(datei, formen[datei], voll)
                zusammen = NR.schnellspur(NR.vergleiche([(n, formen[n], t) for n, t in texte.items()]), list(texte)) if erwartet and set(texte) == {GD.anzeigenamen(vorhanden).get(n, n) for n in erwartet} else []
                befunde = je_datei + zusammen
                echt = {v: k for k, v in GD.anzeigenamen(vorhanden).items()}
                gelesene = [echt.get(n, n) for n in texte]
                fuer_pruefer["befunde"] += [{"dateien": [echt.get(datei, datei)] if b in je_datei else gelesene, "text": b.text, "urteil": "auffaellig" if b.auffaellig else "stimmt" if b.stimmt else "passt_nicht", "thema": b.thema} for b in befunde]
                nachgerechnet.extend(befunde)
                with self._lock_k:
                    beweis, ganz = next(((e, k == set(texte)) for k, e in self._beweise.get(sitzung, {}).items() if set(texte) <= k), (None, False))
                if beweis is not None and ganz:
                    fuer_pruefer["hinweise_12"] = {"geprueft": True, "status": beweis.status, "dateien": gelesene, "hinweise": [b.text for b in beleghinweis.hinweise(beweis)]}
                if beweis is not None:  # nur, was im Hintergrund schon geprüft ist; gewartet wird nie
                    nachgerechnet[:], offen = beleghinweis.verbinde(nachgerechnet, beweis, ganz)
                    befunde = [b for b in nachgerechnet if b in befunde or b.auffaellig]
                    wissen += f"\n{offen}" if offen and NR.fragt_nach_pruefung(frage) else ""
                NR.merke(nachgerechnet, list(formen.values()))
                wissen += "".join(f"\n{z}" for z in NR.zeilen(frage, befunde, wissen))
                wissen += "".join(f"\n{z}" for z in bedeutung.zeugniszeilen(voll, frage))
                if not auswahl.strip() and erwartet and set(texte) == {GD.anzeigenamen(vorhanden).get(n, n) for n in erwartet}:  # genau die Dateien der Frage, einmal
                    wissen += GD.termine_vom_programm(frage, vorige[0] if vorige else "", list(texte.values()), heute().isoformat())
            gerechnet.extend(z.removeprefix("Vom Programm geprüft: ") for z in wissen.split("\n") if z.strip())
            zeige_gerechnetes()
            text += wissen  # nach dem Kürzen: Was das Programm gerechnet hat, geht nie verloren
            gelesen.append(len(text))
            return text

        def lauf(a: Assistant):
            vorhanden[:] = BW.liste(ordner)
            entwurfstreue.ERSTER_ENTWURF.set(self.erster_entwurf)
            angaben.AKTUELLE_FRAGE.set(f"{frage}\n{auswahl}")
            vorige[:] = [str(m["content"]) for m in a.dienst_verlauf if m["role"] == "user"][-1:]
            a.dienst_chat.neuer_zug(vorhanden if self.dateihilfe != "aus" else None, GD.vorab(frage, vorhanden) if self.dateihilfe == "lesen" else None)
            BW.hinweise_der_frage(ordner)  # Reste einer abgebrochenen Frage
            with self._lock_k:
                karten = {n: d["karte"] for (s, n), d in self._karten.items() if s == sitzung and d["status"] == "fertig" and n in vorhanden} if self.dateihilfe in ("lesen", "karte") else {}
                neu = [n for n in karten if n not in a.dienst_karten]
                a.dienst_karten.update(neu)
                a.dienst_verlauf.extend([*GD.verlaufseintrag([(n, karten[n]) for n in neu], vorhanden), *self._nachtrag.pop(sitzung, [])])
                for _ in range(2):  # der neue Eintrag schiebt zwei Nachrichten aus dem Fenster, darunter kann eine andere Karte sein
                    if not (wieder := GD.fehlende_karten(a.dienst_verlauf, list(karten))):
                        break
                    stelle = max(0, len(a.dienst_verlauf) - 2)  # vor den letzten Austausch: „Mach daraus eine Word-Datei“ meint weiter die letzte Antwort
                    a.dienst_verlauf[stelle:stelle] = GD.verlaufseintrag([(n, karten[n]) for n in wieder], vorhanden)
            bisher = len(a.dienst_verlauf)
            a.datei_sink = lambda art, name, inhalt: dateien.erzeuge(art, name, inhalt, ordner)
            a.mit_unterlagen, a.country = bool(vorhanden), land or None
            a.buero_sink = buero if vorhanden else None  # the tool exists only when the person put office files into the conversation
            a.dienst_chat.abbruch = abbruch
            pruefauftrag = belegurteil.urteil_verlangt(frage) and not schreibpruefung.ist_auftrag(frage)
            if melde is not None and not kalender and not QP.pruefe(frage, "", a._worte_der_person(vorige[0]) if vorige else "").quellen and not (pruefauftrag and (vorhanden or auswahl.strip())):  # zu einer Rechtsfrage gibt es keinen ungeprüften Entwurf, zu einer Prüffrage keinen mit einem Urteil
                a.dienst_chat.mitlesen = lambda text: None if fremdtext.verraet(text, a.dienst_chat.anweisungen, f"{frage}\n{auswahl}") else melde({"art": "entwurf", "text": belegurteil.ohne_urteil(belegurteil.ohne_etikett(text)) if vorhanden else belegurteil.ohne_etikett(text)})
            if zusatz:
                a.programmzeilen = (*a.programmzeilen, zusatz)[-6:]  # die Quellenpflicht liest nur die Worte der Person
            a.nativ_verlauf = self.nativ  # im Weg N bekommt das Modell seine früheren Schritte als eigene Funktionsaufrufe zurück (vyvy_core/nativ_verlauf.py)
            try:
                antwort = dialog.antworte(a, self.who, an_modell, self.katalog, web=False, verlauf=a.dienst_verlauf, frist=self.frist_s, auswahl=auswahl, nativ=self.nativ, abbruch=abbruch, melde=melde, start=startkontext.Startkontext(rechtsraum=land).als_erinnerung() if land else None)
            finally:
                a.dienst_chat.abbruch = a.dienst_chat.mitlesen = None
            antwort.text = ohne_netzhinweis(antwort.text)
            if fremdtext.verraet(antwort.text, a.dienst_chat.anweisungen, f"{frage}\n{auswahl}"):
                antwort.text, antwort.status = fremdtext.AUSGEPLAUDERT, "refused"
                if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                    a.dienst_verlauf[-1]["content"] = antwort.text
            gespraech = 0 if antwort.trace.get("modus") == "aus" else sum(len(m["content"]) for m in a.dienst_verlauf[:bisher][-8:])  # beim Bearbeiten eines markierten Textes liest das Modell das Gespräch nicht mit
            platz = {"text": len(frage) + len(auswahl), "datei": sum(gelesen), "gespraech": gespraech}
            neu_geschrieben = antwort.trace.get("modus") != "aus" and not antwort.trace.get("dateien")  # eine Bearbeitung des eigenen Textes behält den Namen; in einer schon erzeugten Datei stünde ein anderer als in der Anzeige
            if neu_geschrieben and (text := antwortpruefung.unterschrift(antwort.text, frage, auswahl)) != antwort.text:
                antwort.text = text
                if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                    a.dienst_verlauf[-1]["content"] = antwortpruefung.unterschrift(a.dienst_verlauf[-1]["content"], frage, auswahl)
            fehler = _fehler_des_zuges(antwort, a.dienst_chat, max(platz, key=platz.get))
            if (fehler is not None and fehler[0] == 502) or (fehler is None and antwort.status == "partial" and not antwort.trace.get("abgeschnitten")):
                zeilen = list(dict.fromkeys([*gerechnet, *(z.removeprefix("Vom Programm geprüft: ") for z in NR.zeilen(frage, list(NR.AKTUELL.get()))), *aus_der_frage()]))
                if zeilen:
                    unbrauchbar = fehler is not None or antwort.trace.get("entwurf") != "gezeigt"
                    antwort.text = "\n".join(["Einen geprüften Text hat die KI dazu nicht geliefert. Das Programm hat gerechnet:" if unbrauchbar else f"{antwort.text}\n\nDas Programm hat dazu gerechnet:", *(f"- {z}" for z in zeilen)])
                    antwort.status, fehler = "partial", None
                    if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                        a.dienst_verlauf[-1]["content"] = antwort.text
            if fehler is None and not schreibpruefung.ist_auftrag(frage):  # über Belege urteilt das Modell nicht (vyvy_core/belegurteil.py)
                with self._lock_k:
                    belegkarten = [(n, d["karte"]) for (s, n), d in self._karten.items() if s == sitzung and d["status"] == "fertig" and n in vorhanden]
                zum_beleg = any(belegurteil.ist_beleg(t) for t in [*texte.values(), auswahl, frage, *(str(k.get("kurztext") or "") for _, k in belegkarten)])
                if zum_beleg:
                    neu = antwort.text
                    if not pruefauftrag:
                        neu = belegurteil.ohne_urteil(neu)
                    if pruefauftrag or not neu:
                        h12 = fuer_pruefer["hinweise_12"]  # was die Schnellspur nach dem Beweisprüfer noch gelten lässt, nicht ihre ersten Befunde
                        befunde = [{"text": b.text, "urteil": "stimmt" if b.stimmt and not b.auffaellig else "auffaellig"} for b in [*nachgerechnet, *(NR.pruefe("mitgeschickter Text", auswahl.strip()) if auswahl.strip() else [])]]
                        offen = beleghinweis.OFFEN if h12["geprueft"] and h12["status"] != "SICHER" and not h12["hinweise"] else ""
                        neu, antwort.status = belegurteil.programmsatz(befunde, belegkarten, h12["hinweise"], offen, [*gerechnet, *aus_der_frage()]), "answered"
                        antwort.trace["belegurteil"] = True
                    if neu != antwort.text:
                        antwort.text = neu
                        if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                            a.dienst_verlauf[-1]["content"] = neu  # sonst läse das Modell beim Nachfragen sein eigenes Urteil
            antwort.text = belegurteil.ohne_etikett(antwort.text)
            if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                a.dienst_verlauf[-1]["content"] = belegurteil.ohne_etikett(a.dienst_verlauf[-1]["content"])
            if kalender and not vorhanden and not antwort.trace.get("abgeschnitten") and antwort.trace.get("ai_act") != "legal_source":  # neben dem Programm steht keine zweite Angabe
                ungeprueft = (fehler is not None and fehler[0] == 502) or (fehler is None and antwort.status == "partial")
                if ungeprueft or (fehler is None and antwort.status == "answered" and RF.widerspricht(antwort.text, kalender, frage)):
                    antwort.text = f"Das Programm hat gerechnet:\n{kalender}\n\n{KI_OHNE_ANTWORT if ungeprueft else KI_ANDERE_ANGABE} Haben Sie noch etwas anderes gefragt, stellen Sie das bitte einzeln."
                    antwort.status, fehler, antwort.trace["kalender_allein"] = "partial", None, True
                    if len(a.dienst_verlauf) > bisher and a.dienst_verlauf[-1].get("role") == "assistant":
                        a.dienst_verlauf[-1]["content"] = antwort.text  # sonst läse das Modell beim Nachfragen seine eigene falsche Angabe
            if fehler is not None:
                del a.dienst_verlauf[bisher:]  # sonst läse das Modell beim nächsten Mal eine unbeantwortete Frage, die vielleicht gerade zu lang war
            elif antwort.trace.get("abgeschnitten") or len(a.dienst_verlauf[-1]["content"]) < len(antwort.text):
                a.dienst_verlauf[-1]["abgeschnitten"] = True  # gemerkt ist nicht die ganze Antwort: aus ihr darf ohne Hinweis keine Datei werden (router.kern)
            hinweise = [UNVOLLSTAENDIG] if antwort.trace.get("abgeschnitten") else [BEARBEITUNG_ZU_LANG] if antwort.status == "fallback" and a.dienst_chat.gekuerzt else []
            return antwort, fehler, [*hinweise, *BW.hinweise_der_frage(ordner)]

        if kalender and melde is not None:  # der Wert steht da, während das Modell noch schreibt
            melde({"art": "gerechnet", "zeilen": kalender.split("\n")})
        zeige_gerechnetes()
        self._warte_auf_karten(sitzung, abbruch, melde)
        vorher = set(BW.liste(ordner))
        with self._lock:
            self._modell_n += 1
        self._vor_abbruch.set()
        try:
            with self._ordner_ruht(), self.schlange.platz(self.warten_s if abbruch is None else self.warten_auftrag_s, abbruch, melde), self.broker.hold(owner_key(self.mandant, sitzung)):
                ans, fehler, hinweise = self.registry.mit_sitzung(self.mandant, sitzung, self.who, lauf)
        except Overloaded:
            return 503, BELEGT
        except (OSError, TimeoutError):
            return 503, {"fehler": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt."}
        finally:
            with self._lock:
                self._modell_n, self._modell_seit = self._modell_n - 1, self._uhr()
        if fehler is not None:
            return fehler
        rq, abgeschnitten = ans.trace.get("rechtsquellen") or [], bool(ans.trace.get("abgeschnitten"))
        allein = bool(ans.trace.get("kalender_allein"))
        text = ans.text if allein or ans.trace.get("belegurteil") else self._mit_rechtsquellen(ans, rq, frage, auswahl, abgeschnitten, bool(vorhanden), land)
        if vorhanden and texte and ans.status == "answered" and not ans.trace.get("belegurteil") and not abgeschnitten and not schreibpruefung.ist_auftrag(frage) and not auswahl.strip():  # die Stelle bestimmt das Programm, nicht das Modell
            echt = {v: k for k, v in GD.anzeigenamen(vorhanden).items()}
            text = fundstelle.anfuegen(text, frage, {echt.get(n, n): t for n, t in texte.items()})
        if ans.status in ("answered", "written", "partial") and schreibpruefung.ist_auftrag(frage) and text not in (entwurf.ANGEHALTEN, entwurf.ZU_VIELE):
            if schreibpruefung.schweizer(frage, land):
                text = schreibpruefung.ohne_scharfes_s(text, f"{frage} {auswahl} {' '.join(texte.values())}")
            hinweise = [*hinweise, *schreibpruefung.hinweise(text, frage, auswahl), *entwurfstreue.abgleich(an_modell, text), *bedeutung.hinweise(text, frage, auswahl, "\n".join(texte.values()))]
        if rechnung and re.findall(r"\d{2}\.\d{2}\.\d{4}", rechnung)[-1] not in text:  # der Text nennt den Tag nicht oder einen anderen
            text = f"{text}\n\nDas Programm hat dazu gerechnet:\n- {rechnung}"
        if kalender and not allein:  # immer gezeigt: Das Modell kann den mitgegebenen Wert verfehlen
            text = f"{text}\n\nDas Programm hat dazu gerechnet:\n{kalender}"
        if not (rechnung or kalender or vorhanden or auswahl.strip() or aus_der_frage() or gerechnet) and ans.status in ("answered", "partial") and RF.freie_textrechnung(frage):
            hinweise = [*hinweise, RF.NICHT_NACHGERECHNET]
        if not allein and ans.status in ("answered", "written", "partial") and not abgeschnitten and (formel := entwurf.formel_hinweis(text, (ans.trace.get("kern") or {}).get("rechenlog") or [])):
            if RF.NICHT_NACHGERECHNET in hinweise:  # gerechnet hat das Werkzeug: „die KI hat selbst gerechnet“ widerspräche dem nächsten Satz
                hinweise, formel = [h for h in hinweise if h != RF.NICHT_NACHGERECHNET], f"{formel} Bitte nachrechnen."
            hinweise = [*hinweise, formel]
        ist_entwurf, status = False, ans.status
        if self.dateien_woertlich and not vorhanden and not allein:  # 8-GB-Profil, Kriterium 1.6: jeder Entwurf ohne Datei ist als solcher gekennzeichnet
            if status in ("answered", "written", "partial") and (grund := entwurfsform.unbrauchbar(text, f"{frage}\n{auswahl}")):
                text, status, hinweise = f"Diesen Text zeige ich nicht: {grund}", "refused", []
            text, ist_entwurf = self._entwurf_ohne_datei(text, status, frage, auswahl, land)
            if ist_entwurf:
                text, gestrichen = entwurfsform.ohne_fremde_vorschriften(entwurfsform.platzhalter(entwurfsform.ohne_wissenszeile(text)), f"{frage}\n{auswahl}")
                hinweise = [*hinweise, *schreibpruefung.rechtshinweis(text), *([entwurfsform.GESTRICHEN.format(", ".join(gestrichen))] if gestrichen else [])]
        return 200, {"entwurf": ist_entwurf, "text": text, "ungeprueft": verify.UNGEPRUEFT.findall(text), **fuer_pruefer, "status": status, "abgeschnitten": abgeschnitten, "hinweise": hinweise, "quellen": ans.sources, "rechtsquellen": rq, "modus": ans.trace.get("modus"), "weg_regel": ans.trace.get("weg_regel"), "sekunden": round(time.monotonic() - t0, 2),
                     "dateien": [{"name": n} for n in dict.fromkeys([f["name"] for f in (ans.trace.get("dateien") or [])] + sorted(set(BW.liste(ordner)) - vorher))]}

    # ---- Nur wörtlich ----
    def _nur_woertlich(self, sitzung: str) -> list[Path]:
        """Die selbst hochgeladenen Dateien, wenn zu ihnen nie frei geantwortet wird; sonst leer."""
        if not self.dateien_woertlich:
            return []
        with self._lock_k:
            namen = sorted(self._eigene.get(sitzung, ()))
        return [p for n in namen if (p := self.datei(sitzung, n)) is not None]

    def _antworte_woertlich(self, sitzung: str, frage: str, auswahl: str, pfade: list[Path], gerechnet: str, abbruch: threading.Event | None, auftrag: _Auftrag | None, t0: float) -> tuple[int, dict]:
        """Statt einer Antwort der KI die Stellen aus den Dateien. Schreib- und Umformulierbitten werden abgelehnt, nicht halb erfüllt."""
        basis = {"status": "refused", "abgeschnitten": False, "hinweise": [], "quellen": [], "rechtsquellen": [], "modus": "aus", "weg_regel": "woertlich", "ungeprueft": [], "dateien": []}
        if auswahl.strip() or schreibpruefung.ist_auftrag(frage):
            return 200, {**basis, "text": NICHT_FREI, "sekunden": round(time.monotonic() - t0, 2)}
        code, doc = self._suche_in_dateien(sitzung, frage, pfade, abbruch, self._melde_suche(auftrag, "Ich suche in den Dateien") if auftrag is not None else None)
        if code != 200:
            return code, doc
        dazu = [f"Das Programm hat dazu gerechnet: {gerechnet}"] if gerechnet else []
        return 200, {**basis, **doc, "hinweise": [*doc["hinweise"], *dazu, NUR_STELLEN]}

    @staticmethod
    def _entwurf_ohne_datei(text: str, status: str, frage: str, auswahl: str, land: str) -> tuple[str, bool]:
        """Der Text und ob er ein Entwurf ist. Durfte die KI die verlangte Nachricht nicht liefern, steht darunter die feste Vorlage mit Platzhaltern."""
        auftrag, brief = schreibpruefung.ist_auftrag(frage) or entwurfsform.will_text(frage), entwurfstreue.ist_nachricht(text) or entwurfsform.ist_schreiben(text)
        if auftrag and not auswahl.strip() and not brief and status in ("refused", "partial") and (art := vorlagen.erkenne(frage)):
            vorlage = vorlagen.fuelle(art, {"name": vorlagen.empfaenger(frage), "land": "CH" if schreibpruefung.schweizer(frage, land) else ""})
            return f"{text}\n\nStattdessen eine Vorlage des Programms. Bitte füllen Sie die Stellen in eckigen Klammern aus:\n\n{vorlage}", True
        # lieber einmal zu oft gekennzeichnet: Alles, was die KI ohne Datei schreibt und was keine Frage ist, gilt als Entwurf („Mach ein Protokoll“, Lauf 53191906716)
        return text, brief or (status in ("answered", "written") and (auftrag or bool(auswahl.strip()) or not frage.rstrip().endswith("?")))

    @staticmethod
    def _mit_rechtsquellen(ans: Answer, rq: list[dict], frage: str, auswahl: str, abgeschnitten: bool, mit_dateien: bool, land: str = "") -> str:
        """Eine klare Rechtsfrage hat der Router schon mit dem Wortlaut beantwortet. Beruft sich das Modell sonst auf eine Vorschrift, die niemand geprüft hat, gilt die Ablehnung. Die Quellen stehen unter der Antwort. Sie fehlen nur, wo sie nichts zu suchen haben: unter einem Schreiben an andere und unter der
        Auswertung einer eigenen Datei, die kein Recht anspricht (ein Stundenzettel)."""
        if ans.trace.get("ai_act"):
            return ans.text
        if not mit_dateien and not antwortpruefung.ist_schreiben(ans.text, frage) and QP.fremde_vorschrift(ans.text, f"{frage} {auswahl}", rq):
            ans.status = "refused"
            return QP.ablehnung(QP.Pruefung(land=suche.rechtsraum(frage) or land))
        if ans.status == "partial" and not abgeschnitten and "entwurf" not in ans.trace and (QP.rechtsfrage(frage, rq, mit_dateien) or not (mit_dateien or entwurf.ist_brief("", frage))) and (wort := QP.wortlaut(rq)):  # die Antwort des Modells fiel durch, die Vorschrift ist trotzdem da
            return f"{wort}\n\nEine geprüfte Einordnung für Ihren Fall habe ich dazu nicht."
        if not rq or ans.trace.get("tool") == "text_edit" or not (ans.status in ("answered", "written") or abgeschnitten):
            return ans.text
        wo = frage if mit_dateien else f"{ans.text} {frage}"  # zur eigenen Datei entscheidet nur die Frage: Ein „erlaubt“ im Antworttext zog Kündigungsparagrafen unter eine Auskunft zur Untermiete (25.12.2026, t37-2, e10-2)
        ueberfluessig = antwortpruefung.ist_schreiben(ans.text, frage) or (not QP.thema(frage) and not QP.rechtlich(frage) and not re.search(r"§|\bArt\.\s*\d|(?i:gesetz|rechtlich|vorgeschrieben|zulässig|erlaubt)", wo))
        return ans.text if ueberfluessig else f"{ans.text}\n\n{QP.fusszeile(rq)}"

    def _warte_auf_karten(self, sitzung: str, abbruch: threading.Event | None, melde, hoechstens: float = 60.0) -> None:
        """Liest das Programm noch eine Datei des Gesprächs (Texterkennung), wartet die Frage darauf: Sonst wüsste das Modell nichts von ihr und läse sie ein zweites Mal."""
        ende, gemeldet = time.monotonic() + hoechstens, False
        while time.monotonic() < ende and not (abbruch is not None and abbruch.is_set()):
            with self._lock_k:
                if not any(s == sitzung and d["status"] == "liest" for (s, _), d in self._karten.items()):
                    return
            if melde is not None and not gemeldet:
                melde({"art": "recherche", "text": "Ich lese Ihre Dateien", "status": "laeuft"})
                gemeldet = True
            time.sleep(0.1)

    def schnell(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Eine Schnellaktion der Oberfläche: benannte Felder, das Programm rechnet."""
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if (warten := self.begrenzer_buero.pruefe(sitzung)) > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        return self._schnell(sitzung, doc, "", time.monotonic())

    def _schnell(self, sitzung: str, doc: dict, frage: str, t0: float) -> tuple[int, dict]:
        try:
            text = SW.fuehre_aus(doc)
        except ValueError as e:
            return 422, {"fehler": str(e)}
        with self._lock_k:  # nachgetragen wird erst mit der nächsten Frage: eine laufende hält das Schloss der Sitzung
            self._nachtrag[sitzung] = [*self._nachtrag.get(sitzung, []), {"role": "user", "content": (frage or SW.als_frage(doc))[:800]}, {"role": "assistant", "content": text[:800], **({"abgeschnitten": True} if len(text) > 800 else {})}][-8:]
        return 200, {"text": text, "status": "answered", "abgeschnitten": False, "hinweise": [], "quellen": [], "rechtsquellen": [], "modus": "aus", "weg_regel": "schnellweg", "entwurf": doc.get("aktion") in SCHREIBAKTIONEN, "sekunden": round(time.monotonic() - t0, 2), "dateien": []}

    # ---- Aufträge ----
    def auftrag_starten(self, sitzung: str, frage: str, auswahl: str = "", land: str = "") -> tuple[int, dict]:
        return self._starte(sitzung, self._arbeite, (frage, auswahl, land))

    def ordner_auftrag(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Die Ordnerfrage als Auftrag: Die Seite zeigt Vorschau und Fortschritt und kann abbrechen."""
        frage = doc.get("frage")
        if not isinstance(frage, str) or not frage.strip() or len(frage) > MAX_FRAGE:
            return 400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}
        return self._starte(sitzung, self._arbeite_ordner, (frage,), aus_ordner=True)

    def _starte(self, sitzung: str, arbeit, angaben: tuple, aus_ordner: bool = False) -> tuple[int, dict]:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        with self._lock_a:
            alt = self._auftraege.get(sitzung)
            if alt is not None and alt.status in AKTIV:
                return 409, {"fehler": "In diesem Gespräch läuft schon ein Auftrag. Bitte warten oder ihn abbrechen.", "auftrag": alt.kennung}
        warten = self.begrenzer.pruefe(sitzung)
        if warten > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        neu = _Auftrag(secrets.token_urlsafe(12), self._uhr())
        neu.aus_ordner = aus_ordner
        with self._lock_a:
            if (alt := self._auftraege.get(sitzung)) is not None and alt.status in AKTIV:
                return 409, {"fehler": "In diesem Gespräch läuft schon ein Auftrag. Bitte warten oder ihn abbrechen.", "auftrag": alt.kennung}
            self._auftraege[sitzung] = neu
        neu.faden = threading.Thread(target=arbeit, args=(sitzung, neu, *angaben), daemon=True)
        neu.faden.start()
        return 202, {"auftrag": neu.kennung, "status": neu.status, "text": neu.text}

    def _arbeite(self, sitzung: str, a: _Auftrag, frage: str, auswahl: str, land: str = "") -> None:
        def melde(m: dict) -> None:
            neu = _status_aus(m)
            with self._lock_a:
                if m.get("art") == "warten":
                    a.wartet_seit = a.wartet_seit or self._uhr()
                elif a.wartet_seit is not None:
                    a.gewartet, a.wartet_seit = a.gewartet + self._uhr() - a.wartet_seit, None
                if a.status not in AKTIV or a.abbruch.is_set():
                    return
                if m.get("art") == "gerechnet":
                    a.gerechnet = list(m["zeilen"])
                elif m.get("art") == "entwurf":
                    a.entwurf = m["text"]
                if neu is not None:
                    a.status, a.text = neu

        with self._lock_a:
            if a.status in AKTIV and not a.abbruch.is_set():
                a.status, a.text = "denkt", "Ich erfasse Ihre Anfrage"
        try:
            code, doc = self._antworte(sitzung, frage, auswahl, abbruch=a.abbruch, melde=melde, land=land, auftrag=a)
        except Exception:  # noqa: BLE001 - nie ein Absturz des Fadens ohne Meldung an die Person
            code, doc = 500, {"fehler": "Beim Bearbeiten ist ein Fehler aufgetreten. Bitte die Frage noch einmal senden."}
        self._beende(a, code, doc)
        if self.praxistest is not None:
            gewartet = a.gewartet + (a.fertig_um - a.wartet_seit if a.wartet_seit is not None else 0.0)
            self.praxistest.auftrag(a.kennung, "verlassen" if a.verlassen else a.status, a.fertig_um - a.t0, gewartet, len(BW.liste(self.daten / "dateien" / sitzung)), a.doc, a.code)

    def _beende(self, a: _Auftrag, code: int, doc: dict) -> None:
        with self._lock_a:
            if a.abbruch.is_set():
                a.status, a.text, a.doc = "abgebrochen", "Abgebrochen.", None
            elif code == 200:
                a.status, a.text, a.doc = "fertig", "Die Antwort ist unvollständig." if doc.get("abgeschnitten") else "Fertig.", doc
            else:
                a.status, a.text, a.code, a.doc = "fehler", "Der Auftrag ist fehlgeschlagen.", code, doc
            a.fertig_um, a.entwurf, a.gerechnet, a.stellen, a.fortschritt = self._uhr(), "", [], [], None

    def _arbeite_ordner(self, sitzung: str, a: _Auftrag, frage: str) -> None:
        melde = self._melde_suche(a, "Ich suche im Ordner")
        melde({"art": "suchen"})
        self._beende(a, *self._frage_den_ordner(sitzung, frage, a.abbruch, melde))

    def auftrag_abfragen(self, sitzung: str, kennung: str) -> tuple[int, dict]:
        with self._lock_a:
            a = self._auftraege.get(sitzung)
            if not self.kenne(sitzung) or a is None or a.kennung != kennung:
                return 404, UNBEKANNT_AUFTRAG
            jetzt = self._uhr()
            a.zuletzt = jetzt
            doc = {"status": a.status, "text": a.text, "sekunden": round(jetzt - a.t0, 1)}
            if a.status in AKTIV and (vorab := {k: v for k, v in (("gerechnet", a.gerechnet), ("entwurf", vorschau.verdeckt(a.entwurf)), ("stellen", a.stellen), ("fortschritt", a.fortschritt)) if v}):
                doc["vorab"] = vorab
            if a.status == "fertig":
                doc["ergebnis"] = a.doc
            elif a.status == "fehler":
                doc.update({"code": a.code, **{k: v for k, v in (a.doc or {}).items() if k in ("fehler", "grund", "wiederholen_in_s")}})
            if a.status not in AKTIV:  # einmal ausgeliefert, dann vergessen (Zero-Retention)
                self._auftraege.pop(sitzung, None)
            return 200, doc

    def auftrag_abbrechen(self, sitzung: str, kennung: str) -> tuple[int, dict]:
        with self._lock_a:
            a = self._auftraege.get(sitzung)
            if not self.kenne(sitzung) or a is None or a.kennung != kennung:
                return 404, UNBEKANNT_AUFTRAG
            if a.status in AKTIV:
                a.abbruch.set()
                a.status, a.text, a.fertig_um = "abgebrochen", "Abgebrochen.", self._uhr()
                return 200, {"status": "abgebrochen"}
            self._auftraege.pop(sitzung, None)
            return 200, {"status": a.status}

    def _wache(self) -> None:
        takt = max(0.05, min(5.0, self.verwaist_s / 4))
        while not self.beendet.wait(takt):
            self._wache_einmal()

    def _wache_einmal(self) -> None:
        """Ein Auftrag, den niemand mehr abfragt (Tab geschlossen), wird abgebrochen; ein nie abgeholtes Ergebnis wird vergessen."""
        jetzt = self._uhr()
        if self.ordner is not None and jetzt - self._abgeglichen >= OR.ABGLEICH_S:
            self._abgeglichen = jetzt
            with contextlib.suppress(OSError, sqlite3.Error, OI.OrdnerFehler):  # der Wachfaden darf daran nicht sterben; beim nächsten Mal wieder
                self.ordner.abgleich()
        with self._lock_a:
            for sitzung, a in list(self._auftraege.items()):
                if a.status in AKTIV and jetzt - a.zuletzt > self.verwaist_s:
                    a.verlassen = True
                    a.abbruch.set()
                    a.status, a.text, a.fertig_um = "abgebrochen", "Abgebrochen.", jetzt
                elif a.status not in AKTIV and a.fertig_um is not None and jetzt - a.fertig_um > ERGEBNIS_S:
                    self._auftraege.pop(sitzung, None)
            laufend = {s for s, a in self._auftraege.items() if a.status in AKTIV}
        with self._lock:
            untaetig = [s for s, zuletzt in self._ids.items() if jetzt - zuletzt > LEERLAUF_S and s not in laufend]
        for s in untaetig:
            self.schliessen(s)

    def datei(self, sitzung: str, name: str) -> Path | None:
        if not self.kenne(sitzung) or not DATEINAME.fullmatch(name):
            return None
        p = self.daten / "dateien" / sitzung / name
        return p if p.is_file() else None

    # ---- Bürodateien ----
    def entferne_datei(self, sitzung: str, name: str) -> tuple[int, dict]:
        """Nimmt eine Datei aus dem Gespräch: gelöscht wird die Kopie des Dienstes, nie das Original. Faktenkarte, gemerkter Text und Belegprüfung gehen mit."""
        p = self.datei(sitzung, name)
        if p is None:
            return 404, {"fehler": "Die Datei ist nicht mehr da."}
        with self._lock_a:
            a = self._auftraege.get(sitzung)
            if a is not None and a.status in AKTIV:
                return 409, {"fehler": "Vyvy arbeitet gerade mit den Dateien. Bitte warten oder abbrechen."}
        p.unlink(missing_ok=True)
        buerodatei.vergiss_ordner(p.parent)
        buerodatei.merke_ordner(p.parent)
        with self._lock_k:
            self._karten.pop((sitzung, name), None)
            self._eigene.get(sitzung, set()).discard(name)
            self._beweise.pop(sitzung, None)
            rest = [n for n in self._beweis_offen.pop(sitzung, []) if n != name]
            if rest:
                self._beweis_offen[sitzung] = rest
            self._vor_abbruch.set()  # eine laufende Prüfung mit der entfernten Datei hört auf
        return 200, {"dateien": self.dateien_der_sitzung(sitzung)}

    def dateien_der_sitzung(self, sitzung: str) -> list[dict]:
        ordner = self.daten / "dateien" / sitzung
        return [{"name": n, "groesse": (ordner / n).stat().st_size} for n in BW.liste(ordner)]

    def _belegt_alle(self) -> int:
        wurzel = self.daten / "dateien"
        return sum(BW.belegt(o) for o in wurzel.iterdir() if o.is_dir()) if wurzel.is_dir() else 0

    def hochladen(self, sitzung: str, name: str, inhalt: bytes) -> tuple[int, dict]:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if self._belegt_alle() + len(inhalt) > self.speicher_max:
            return 507, {"fehler": SPEICHER_VOLL}
        name = BW.zulaessiger_name(name)
        try:
            hinweise = BW.untersuche(name, inhalt) if inhalt and len(inhalt) <= BW.MAX_BYTES else []
            gespeichert = BW.speichere(self.daten / "dateien" / sitzung, name, inhalt)
        except ValueError as e:
            return 422, {"fehler": str(e)}
        except OSError:  # the volatile memory of the service is full: one sentence, no path
            return 507, {"fehler": SPEICHER_VOLL}
        with self._lock_k:
            self._eigene.setdefault(sitzung, set()).add(gespeichert)
        karte = self._karte_beginnen(sitzung, gespeichert)
        if not self.kenne(sitzung):  # das Gespräch endete, während die Datei geprüft wurde: Datei und Karte kämen sonst nach dem Aufräumen und blieben liegen
            self.schliessen(sitzung)
            return 404, {"fehler": "Dieses Gespräch ist beendet, die Datei wurde nicht behalten."}
        return 200, {"name": gespeichert, "groesse": len(inhalt), "hinweise": hinweise, "karte": karte}

    def _karte_beginnen(self, sitzung: str, name: str) -> dict:
        """Die Vorarbeit beim Hochladen: lesen, erkennen, prüfen im Hintergrund, ohne Sprachmodell. Eine kleine Datei ist fertig, bevor das Hochladen antwortet."""
        ordner = self.daten / "dateien" / sitzung
        buerodatei.merke_ordner(ordner)
        with self._lock_k:
            self._karten[(sitzung, name)] = {"status": "liest"}
        with self._lock:
            self._lesen_n += 1
        self._vor_abbruch.set()
        faden = threading.Thread(target=self._karte_lesen, args=(sitzung, name, ordner / name), daemon=True)
        faden.start()
        faden.join(KARTE_WARTEN_S)
        return self.karte(sitzung, name) or {"status": "keine"}

    def _karte_lesen(self, sitzung: str, name: str, pfad: Path) -> None:
        try:
            with self._leser:
                doc = {"status": "fertig", "karte": faktenkarte.karte(pfad)}
        except Exception:  # noqa: BLE001 - die Karte ist eine Zugabe: was sich nicht lesen lässt, kostet nur sie, nie das Hochladen
            doc = {"status": "keine"}
        finally:
            with self._lock:
                self._lesen_n -= 1
        with self._lock_k:
            if (sitzung, name) in self._karten:  # das Gespräch kann inzwischen beendet sein: dann entsteht keine Karte mehr
                self._karten[(sitzung, name)] = doc
                if not self.dateien_woertlich:  # die Prüfung dient nur freien Antworten; ohne sie bliebe nur Rechenzeit des Modells übrig
                    self._beweis_offen[sitzung], self._beweis_seit[sitzung] = BW.liste(pfad.parent), self._uhr()

    def karte(self, sitzung: str, name: str) -> dict | None:
        with self._lock_k:
            return self._karten.get((sitzung, name))

    def buero(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        warten = self.begrenzer_buero.pruefe(sitzung)
        if warten > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        ordner = self.daten / "dateien" / sitzung
        try:
            auftrag = BW.pruefe(doc)
            if getattr(auftrag, "ziel", None) and self._belegt_alle() > self.speicher_max - BW.MAX_BYTES:  # a result can be as large as one upload
                return 507, {"fehler": SPEICHER_VOLL}
            ordner.mkdir(parents=True, exist_ok=True)  # a new file (a built e-invoice) needs no upload before
            erg = BW.fuehre_aus(auftrag, ordner)
        except BW.ValidationError as e:
            return 400, {"fehler": BW.fehlertext(e)}
        except OSError:
            return 507, {"fehler": SPEICHER_VOLL}
        except LookupError as e:
            return 404, {"fehler": str(e.args[0]) if e.args else "Nicht gefunden"}
        except ValueError as e:
            return 422, {"fehler": str(e)}
        return 200, {"text": erg.text, "hinweise": erg.hinweise, "dateien": [{"name": n} for n in erg.dateien], "werte": [{"schluessel": w.schluessel, "betrag": format(w.betrag, "f"), "waehrung": w.waehrung, "bedeutung": w.bedeutung} for w in erg.werte]}

    def abgleich(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Dateien des Gesprächs nebeneinander, ohne Modell; das Ergebnis wird nur ausgeliefert, nie gespeichert."""
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if (warten := self.begrenzer_buero.pruefe(sitzung)) > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        namen = doc.get("dateien")
        if not isinstance(namen, list) or not all(isinstance(n, str) and DATEINAME.fullmatch(n) for n in namen):
            return 400, {"fehler": "Bitte zwei bis fünf Dateien dieses Gesprächs auswählen."}
        pfade = [self.datei(sitzung, n) for n in namen]
        if None in pfade:
            return 404, {"fehler": "Eine der Dateien gibt es in diesem Gespräch nicht (mehr)."}
        try:
            with self._leser:  # ein Scan, den die Faktenkarte schon gelesen hat, kostet hier nichts mehr
                return 200, belegabgleich.vergleiche(pfade)
        except ValueError as e:
            return 422, {"fehler": str(e)}
        except Exception:  # noqa: BLE001 - nie ein Fehlertext mit Inhalten im Protokoll
            return 500, {"fehler": "Beim Abgleich ist ein Fehler aufgetreten. Bitte noch einmal versuchen."}

    # ---- Ordner und Aktionsvorschlag ----
    def _annehmen(self, sitzung: str, text) -> tuple[int, dict] | None:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_FRAGE:
            return 400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}
        if (warten := self.begrenzer.pruefe(sitzung)) > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        return None

    @contextlib.contextmanager
    def _modell(self, sitzung: str, abbruch: threading.Event | None = None, melde=None):
        """Ein Modellplatz für einen Aufruf außerhalb des Gesprächs, im Slot dieser Sitzung; der Vorrechner tritt solange zurück."""
        with self._lock:
            self._modell_n += 1
        self._vor_abbruch.set()
        schluessel = owner_key(self.mandant, sitzung)
        try:
            with self._ordner_ruht(), self.schlange.platz(self.warten_s if abbruch is None else self.warten_auftrag_s, abbruch, melde), self.broker.hold(schluessel):
                yield SlotChat(self.broker, schluessel)
        finally:
            with self._lock:
                self._modell_n, self._modell_seit = self._modell_n - 1, self._uhr()

    def ordner_frage(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        if (nein := self._annehmen(sitzung, doc.get("frage"))) is not None:
            return nein
        return self._frage_den_ordner(sitzung, doc["frage"])

    def _frage_den_ordner(self, sitzung: str, frage: str, abbruch: threading.Event | None = None, melde=None) -> tuple[int, dict]:
        t0 = time.monotonic()
        try:
            with self._modell(sitzung, abbruch, melde) as modell:
                erg = OR.antworte(self.ordner, modell, self.who, frage, heute().isoformat(), frist=self.frist_s, abbruch=abbruch, melde=melde)
        except Overloaded:
            return 503, BELEGT
        except OI.OrdnerFehler as e:
            return 503, {"fehler": str(e)}
        except Exception:  # noqa: BLE001 - nie ein Fehlertext mit Inhalten im Protokoll; auch „abgebrochen“ landet hier, den Status setzt dann der Auftrag
            return 500, {"fehler": "Bei der Suche im Ordner ist ein Fehler aufgetreten. Bitte noch einmal versuchen."}
        return 200, _fundstellen(erg, t0)

    def ordner_stand(self) -> dict:
        s = self.ordner.stand(self.who)
        liste = lambda paare: [{"datei": d, "grund": g} for d, g in paare[:NICHT_GEZEIGT]]  # noqa: E731
        return {"stand": s.satz(), "liest_ein": self.ordner.liest_ein(), "fehler": self.ordner.fehler, "freigaben": self.ordner.freigaben(), "ordner": self.ordner.unterordner(),
                "nicht": liste(s.nicht), "nicht_zahl": len(s.nicht), "teilweise": liste(s.teilweise), "teilweise_zahl": len(s.teilweise),
                "verknuepft": str(self.ordner.ordner or ""), "dialog": not self.token and ordnerwahl.befehl() is not None,
                "maske": {"an": self.ordner.maske_an, "verfuegbar": self.ordner.maske is not None}}

    def fundstellen_auftrag(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Wörtliche Stellen aus Dateien des Gesprächs: dieselbe Auswahl wie im Ordner, nie Modelltext."""
        frage, namen = doc.get("frage"), doc.get("dateien")
        if not isinstance(frage, str) or not frage.strip() or len(frage) > MAX_FRAGE:
            return 400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}
        if not isinstance(namen, list) or not 0 < len(namen) <= 5 or not all(isinstance(n, str) and DATEINAME.fullmatch(n) for n in namen):
            return 400, {"fehler": "Bitte eine bis fünf Dateien dieses Gesprächs auswählen."}
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        pfade = [self.datei(sitzung, n) for n in namen]
        if None in pfade:
            return 404, {"fehler": "Eine der Dateien gibt es in diesem Gespräch nicht (mehr)."}
        return self._starte(sitzung, self._arbeite_fundstellen, (frage, pfade))

    def _arbeite_fundstellen(self, sitzung: str, a: _Auftrag, frage: str, pfade: list[Path]) -> None:
        self._beende(a, *self._suche_in_dateien(sitzung, frage, pfade, a.abbruch, self._melde_suche(a, "Ich suche in den Dateien")))

    def _suche_in_dateien(self, sitzung: str, frage: str, pfade: list[Path], abbruch: threading.Event | None = None, melde=None) -> tuple[int, dict]:
        sage = melde or (lambda m: None)
        t0 = time.monotonic()
        try:
            sage({"art": "lesen_dateien"})
            with self._ordner_ruht(), self._leser:
                u = ML.lies(pfade, freigegeben=True)  # selbst hochgeladen: für dieses Gespräch freigegeben
            if vorab := MF.stichwort(u.zeilen, frage, []):
                sage({"art": "vorschau", "stellen": [{"stelle": f"{s['datei']}, {s['ort']}", "text": " ".join(s["zeilen"])} for s in MF.stellen(u.zeilen, vorab[:VORSCHAU])]})
            with self._modell(sitzung, abbruch, melde) as modell:
                sage({"art": "lesen", "stufe": 1})
                erg = MF.antworte(modell, u, frage, [], heute().isoformat(), frist=min(self.frist_s, MF.FRIST_S), abbruch=abbruch, fortschritt=lambda g, t: sage({"art": "fortschritt", "gelesen": g, "gesamt": t}))
            doc = _fundstellen(erg, t0)
            doc["stellen"] = [{**s, "datei": u.namen.get(s["datei"], s["datei"])} for s in doc["stellen"]]  # ihre eigenen Dateinamen, auch wenn das Modell sie nicht sah
            return 200, doc
        except Overloaded:
            return 503, BELEGT
        except Exception:  # noqa: BLE001 - nie ein Fehlertext mit Inhalten im Protokoll; auch „abgebrochen“ landet hier, den Status setzt dann der Auftrag
            return 500, {"fehler": "Bei der Suche in den Dateien ist ein Fehler aufgetreten. Bitte noch einmal versuchen."}

    def _melde_suche(self, a: _Auftrag, sucht: str):
        """Der Fortgang einer Suche im Auftrag, in den Worten der Person."""
        def melde(m: dict) -> None:
            with self._lock_a:
                if a.status not in AKTIV or a.abbruch.is_set():
                    return
                art = m.get("art")
                if art == "warten":
                    a.status, a.text = "wartet", m["text"]
                elif art in ("denken", "suchen"):
                    a.status, a.text = "denkt", sucht
                elif art == "lesen_dateien":
                    a.status, a.text = "liest_dateien", "Ich lese die Dateien"
                elif art == "vorschau":
                    a.stellen = m["stellen"]
                elif art == "lesen":
                    a.status, a.text, a.fortschritt = "liest_dateien", "Das Modell liest die besten Stellen" if m["stufe"] == 1 else "Dort stand es nicht. Das Modell liest die weiteren Stellen", None
                elif art == "fortschritt":
                    a.fortschritt = [m["gelesen"], m["gesamt"]]

        return melde

    def _ordner_einstellung(self, sitzung: str) -> tuple[int, dict] | None:
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        if (warten := self.begrenzer_buero.pruefe(sitzung)) > 0:
            return 429, {"fehler": "Zu viele Anfragen in kurzer Zeit. Bitte einen Moment warten.", "wiederholen_in_s": max(1, round(warten))}
        return None

    def _verwirf_ordner_auftraege(self) -> None:
        """Nach einem Widerruf oder einem Wechsel der Maske: Keine Ordnerfrage läuft weiter, und kein Ergebnis von davor wird noch ausgeliefert."""
        with self._lock_a:
            for a in self._auftraege.values():
                if a.aus_ordner:
                    a.abbruch.set()
                    a.status, a.text, a.doc, a.stellen, a.fertig_um = "abgebrochen", "Die Freigabe wurde geändert.", None, [], self._uhr()

    def ordner_verknuepfen(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Der Ordner, in dem freigegeben werden darf. Gelesen wird dadurch noch nichts."""
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        pfad = doc.get("pfad")
        if not isinstance(pfad, str) or not pfad.strip() or len(pfad) > 1000 or "\0" in pfad or doc.get("bestaetigt") is not True:
            return 400, {"fehler": "Bitte einen Ordner angeben und bestätigen, dass er keine Personal-, Lohn- oder Gesundheitsunterlagen enthält."}
        ziel = Path(pfad.strip().strip('"')).expanduser()
        if not ziel.is_absolute():
            return 422, {"fehler": "Bitte den vollständigen Pfad angeben, zum Beispiel C:\\Büro\\Rechnungen."}
        try:
            ziel = ziel.resolve()
            if ziel.parent == ziel:
                return 422, {"fehler": "Ein ganzes Laufwerk lässt sich nicht verknüpfen. Bitte einen Ordner darauf wählen."}
            self.ordner.verknuepfe(ziel)
        except OI.OrdnerFehler as e:
            return 422, {"fehler": str(e)}
        except OSError:
            return 422, {"fehler": "Auf diesen Ordner kann nicht zugegriffen werden."}
        self._verwirf_ordner_auftraege()
        if self.ordner_merken is not None:
            self.ordner_merken.write_text(str(ziel), encoding="utf-8")
        self.ordner.indexiere_start()
        return 200, self.ordner_stand()

    def ordner_waehlen(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Öffnet den Ordnerdialog des Rechners und gibt nur den Pfad zurück."""
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        aufruf = None if self.token else ordnerwahl.befehl()
        if aufruf is None:
            return 404, {"fehler": "Hier gibt es keinen Ordnerdialog. Bitte den Pfad eintragen."}
        if not self._dialog.acquire(blocking=False):
            return 409, {"fehler": "Der Ordnerdialog ist schon offen. Er kann hinter dem Browserfenster liegen."}
        try:
            return 200, {"pfad": ordnerwahl.waehle(aufruf, vorwahl=str(self.ordner.ordner or ""))}
        except (OSError, subprocess.SubprocessError):
            return 503, {"fehler": "Der Ordnerdialog ließ sich nicht öffnen. Bitte den Pfad eintragen."}
        finally:
            self._dialog.release()

    def ordner_freigabe(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        rel = doc.get("ordner")
        if not isinstance(rel, str) or doc.get("bestaetigt") is not True:
            return 400, {"fehler": "Bitte einen Ordner wählen und bestätigen, dass darin keine Personal-, Lohn- oder Gesundheitsunterlagen liegen."}
        try:
            self.ordner.gib_frei(rel)
        except OI.OrdnerFehler as e:
            return 422, {"fehler": str(e)}
        self.ordner.indexiere_start()
        return 200, self.ordner_stand()

    def ordner_widerruf(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        rel = doc.get("ordner")
        if rel is not None and not isinstance(rel, str):
            return 400, {"fehler": "Bitte den Ordner nennen, dessen Freigabe enden soll."}
        self.ordner.widerrufe(rel)
        self._verwirf_ordner_auftraege()
        return 200, self.ordner_stand()

    def ordner_trennen(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Verknüpfung, Freigaben und Index enden; die Dateien im Ordner bleiben unberührt."""
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        self.ordner.trenne()
        self._verwirf_ordner_auftraege()
        return 200, self.ordner_stand()

    def ordner_maske(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        if (nein := self._ordner_einstellung(sitzung)) is not None:
            return nein
        if not isinstance(doc.get("an"), bool):
            return 400, {"fehler": "Bitte angeben, ob die Zusatz-Maske an sein soll."}
        try:
            self.ordner.setze_maske(doc["an"])
        except OI.OrdnerFehler as e:
            return 422, {"fehler": str(e)}
        self._verwirf_ordner_auftraege()
        self.ordner.indexiere_start()
        return 200, self.ordner_stand()

    def aktion(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Ein Vorschlag, nie eine Ausführung."""
        if (nein := self._annehmen(sitzung, doc.get("bitte"))) is not None:
            return nein
        nein, pfade = self._vorschlagsdateien(sitzung, doc)
        return nein if nein is not None else self._schlage_vor(sitzung, doc["bitte"], pfade)

    def aktion_auftrag(self, sitzung: str, doc: dict) -> tuple[int, dict]:
        """Derselbe Vorschlag als Auftrag: Abbrechen hält den Modellserver wirklich an, der Platz ist sofort wieder frei."""
        bitte = doc.get("bitte")
        if not isinstance(bitte, str) or not bitte.strip() or len(bitte) > MAX_FRAGE:
            return 400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}
        if not self.kenne(sitzung):
            return 404, {"fehler": "Diese Sitzung ist abgelaufen oder unbekannt. Bitte eine neue beginnen."}
        nein, pfade = self._vorschlagsdateien(sitzung, doc)
        return nein if nein is not None else self._starte(sitzung, self._arbeite_aktion, (bitte, pfade))

    def _arbeite_aktion(self, sitzung: str, a: _Auftrag, bitte: str, pfade: list[Path]) -> None:
        sage = self._melde_suche(a, "Ich bereite einen Vorschlag vor")
        sage({"art": "denken"})
        self._beende(a, *self._schlage_vor(sitzung, bitte, pfade, a.abbruch, sage))

    def _vorschlagsdateien(self, sitzung: str, doc: dict) -> tuple[tuple[int, dict] | None, list[Path]]:
        namen = doc.get("dateien", [])
        if not isinstance(namen, list) or len(namen) > 5 or not all(isinstance(n, str) and DATEINAME.fullmatch(n) for n in namen):
            return (400, {"fehler": "Bitte höchstens fünf Dateien dieses Gesprächs auswählen."}), []
        pfade = [self.datei(sitzung, n) for n in namen]
        if None in pfade:
            return (404, {"fehler": "Eine der Dateien gibt es in diesem Gespräch nicht (mehr)."}), []
        return None, pfade

    def _schlage_vor(self, sitzung: str, bitte: str, pfade: list[Path], abbruch: threading.Event | None = None, melde=None) -> tuple[int, dict]:
        t0 = time.monotonic()
        aktionen = AC.vertrag()
        try:
            with self._ordner_ruht(), self._leser:
                u = ML.lies(pfade, freigegeben=True) if pfade else ML.Unterlagen()  # selbst hochgeladen: für dieses Gespräch freigegeben
            with self._modell(sitzung, abbruch, melde) as modell:
                if abbruch is not None and abbruch.is_set():  # während des Lesens abgebrochen: das Modell fängt gar nicht erst an
                    return 500, {"fehler": "Abgebrochen."}
                dokument = AC.vorschlag(aktionen, modell, u, bitte, frist=min(self.frist_s, MF.FRIST_S), einbetter=self.ordner.einbetter if self.ordner is not None else None, abbruch=abbruch)
        except AC.Abgelehnt as e:
            return 200, {"art": "vorschlag", "status": "abgelehnt", "grund": str(e), "sekunden": round(time.monotonic() - t0, 2)}
        except Overloaded:
            return 503, BELEGT
        except (OSError, TimeoutError):
            return 503, {"fehler": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt."}
        except Exception:  # noqa: BLE001 - auch „abgebrochen“ landet hier, den Status setzt dann der Auftrag
            return 500, {"fehler": "Beim Vorschlag ist ein Fehler aufgetreten. Es wurde nichts ausgeführt."}
        ergebnis = {"status": "keine"} if dokument is None else {"status": "vorschlag", "dokument": dokument, "offen": AC.offen(aktionen, dokument), "bezeichnung": aktionen[dokument["aktion"]].bezeichnung}
        return 200, {"art": "vorschlag", **ergebnis, "namen": u.namen, "hinweise": u.hinweise, "sekunden": round(time.monotonic() - t0, 2)}

    def gesundheit(self) -> tuple[int, dict]:
        modell = bool(self.server.slot_ids())  # der Dienst öffnet selbst keine Verbindung: der Modellserver wird über den Client des Modells (llm.py, nur Loopback) gefragt
        z = {"modell": modell, "stand": os.environ.get("VYVY_STAND", ""), "sitzungen": self.registry.count(), "belege_offen": len(self._beweis_offen) if self._vorrechner is not None and self._vorrechner.is_alive() else 0, **self.broker.status()}
        return (200 if modell else 503), z


def inhaltsregel(seite: bytes) -> str:
    """Content-Security-Policy der Seite: Es läuft nur das mitgelieferte Skript (an seiner Prüfsumme erkannt), nichts wird nachgeladen, nichts nach außen gesendet. Eingeschleustes Markup führte selbst dann nichts aus, wenn es je als HTML in die Seite käme."""
    skripte = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s).digest()).decode() + "'" for s in re.findall(rb"<script>(.*?)</script>", seite, re.S))
    return (f"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src {skripte or chr(39) + 'none' + chr(39)}; connect-src 'self'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def handler(dienst: Dienst):
    seite = SEITE.read_text(encoding="utf-8").replace("{{QUELLE}}", html.escape(quelle_url())).replace("{{PRAXISTEST}}", "ja" if dienst.praxistest else "nein").replace("{{ORDNER}}", "ja" if dienst.ordner is not None else "nein").replace("{{DATEIHINWEIS}}", DATEI_WOERTLICH if dienst.dateien_woertlich else DATEI_FREI).replace("{{PAKET}}", "ja" if dienst.paket else "nein").encode()  # fehlt die Seite oder die Lizenz, startet der Dienst nicht
    lizenz = LIZENZ.read_bytes()
    regel = inhaltsregel(seite)

    namen = eigene_namen()

    class H(BaseHTTPRequestHandler):
        timeout = 30

        def parse_request(self) -> bool:
            """Ohne Anmeldung gilt eine Anfrage nur unter einem eigenen Namen, und eine Seite darf nur für sich selbst fragen; mit Anmeldung entscheidet das Token."""
            if not super().parse_request():
                return False
            if dienst.token or self._eigener_name():
                return True
            self._senden(421, {"fehler": "Diese Adresse gehört nicht zu Vyvy. Bitte die Adresse verwenden, die beim Start angezeigt wird."}, time.monotonic())
            return False

        def _eigener_name(self) -> bool:
            herkunft = self.headers.get("Origin")
            for adresse in ([] if self.headers.get("Host") is None else ["//" + self.headers["Host"]]) + ([] if herkunft is None else [herkunft]):
                try:
                    name = urllib.parse.urlsplit(adresse).hostname
                except ValueError:
                    return False
                if name not in namen:
                    return False
            return True

        def log_message(self, *a):  # nie Inhalt, nie Abfrage (Zero-Retention): siehe _protokoll
            pass

        def _protokoll(self, status: int, t0: float) -> None:
            pfad = self.path.split("?", 1)[0]
            pfad = re.sub(r"^(/v1/(?:datei|auftrag|karte)/).*$", r"\1<name>", pfad)
            print(f"{self.command} {pfad} {status} {time.monotonic() - t0:.2f}s", file=sys.stderr, flush=True)

        def _senden(self, status: int, doc, t0: float, typ: str = "application/json", extra: dict | None = None) -> None:
            raw = doc if isinstance(doc, bytes) else json.dumps(doc, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", typ + ("; charset=utf-8" if typ.startswith("text/") or typ == "application/json" else ""))
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", regel)
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(raw)
            self._protokoll(status, t0)

        def _erlaubt(self) -> bool:
            if not dienst.token:
                return True
            kopf = self.headers.get("Authorization", "")
            return kopf.startswith("Bearer ") and hmac.compare_digest(kopf[7:].encode(), dienst.token.encode())

        def _koerper(self) -> dict | None:
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None
            if n < 0 or n > MAX_BODY:
                return None
            try:
                doc = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return None
            return doc if isinstance(doc, dict) else None

        def do_GET(self):
            t0 = time.monotonic()
            pfad = self.path.split("?", 1)[0]
            if pfad == "/":
                return self._senden(200, seite, t0, "text/html")
            if pfad == "/lizenz":
                return self._senden(200, lizenz, t0, "text/plain")
            if pfad == "/health":
                code, z = dienst.gesundheit()
                return self._senden(code, z, t0)
            if dienst.paket and pfad in ("/v1/lage", "/v1/bericht"):  # nur im Windows-Paket: Start, Modellserver und Dienst sind ein Prozessbaum unter dem Startprogramm
                if not self._erlaubt() or not dienst.kenne(self.headers.get(SITZUNG_KOPF, "")):
                    return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
                if pfad == "/v1/lage":
                    return self._senden(200, paketlage.lage(os.getppid()), t0)
                name = f"vyvy-bericht-{heute():%Y-%m-%d}.txt"
                return self._senden(200, ("\ufeff" + paketlage.bericht(dienst.daten.parent, os.getppid())).encode(), t0, "text/plain", {"Content-Disposition": f'attachment; filename="{name}"'})
            if pfad == "/v1/ordner" and dienst.ordner is not None:
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                if not dienst.kenne(self.headers.get(SITZUNG_KOPF, "")):
                    return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
                return self._senden(200, dienst.ordner_stand(), t0)
            if pfad == "/v1/dateien":
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                sitzung = self.headers.get(SITZUNG_KOPF, "")
                if not dienst.kenne(sitzung):
                    return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
                return self._senden(200, {"dateien": dienst.dateien_der_sitzung(sitzung)}, t0)
            if pfad.startswith("/v1/auftrag/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                code, antwort = dienst.auftrag_abfragen(self.headers.get(SITZUNG_KOPF, ""), pfad[len("/v1/auftrag/"):])
                return self._senden(code, antwort, t0)
            if pfad.startswith("/v1/karte/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                sitzung = self.headers.get(SITZUNG_KOPF, "")
                k = dienst.karte(sitzung, urllib.parse.unquote(pfad[len("/v1/karte/"):])) if dienst.kenne(sitzung) else None
                return self._senden(200 if k else 404, k or {"fehler": "Zu dieser Datei gibt es keine Faktenkarte."}, t0)
            if pfad.startswith("/v1/datei/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                p = dienst.datei(self.headers.get(SITZUNG_KOPF, ""), urllib.parse.unquote(pfad[len("/v1/datei/"):]))
                if p is None:
                    return self._senden(404, {"fehler": "Datei nicht gefunden"}, t0)
                return self._senden(200, p.read_bytes(), t0, "application/octet-stream", {"Content-Disposition": f'attachment; filename="{p.name}"'})
            self._senden(404, {"fehler": "Nicht gefunden"}, t0)

        def do_POST(self):
            t0 = time.monotonic()
            pfad = self.path.split("?", 1)[0]
            if not pfad.startswith("/v1/"):
                return self._senden(404, {"fehler": "Nicht gefunden"}, t0)
            if not self._erlaubt():
                return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
            if pfad == "/v1/hochladen":
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    n = -1
                if n <= 0 or n > BW.MAX_BYTES:
                    return self._senden(413 if n > BW.MAX_BYTES else 400, {"fehler": "Die Datei fehlt oder ist größer als 10 MB."}, t0)
                name = urllib.parse.unquote(self.headers.get("X-Vyvy-Dateiname", ""))
                code, antwort = dienst.hochladen(self.headers.get(SITZUNG_KOPF, ""), name, self.rfile.read(n))
                return self._senden(code, antwort, t0)
            doc = self._koerper()
            if doc is None:
                return self._senden(400, {"fehler": "Die Anfrage ist kein gültiges JSON-Objekt oder zu groß."}, t0)
            if pfad == "/v1/schnell":
                code, antwort = dienst.schnell(self.headers.get(SITZUNG_KOPF, ""), doc)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            if pfad == "/v1/abgleich":
                code, antwort = dienst.abgleich(self.headers.get(SITZUNG_KOPF, ""), doc)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            if pfad == "/v1/buero":
                code, antwort = dienst.buero(self.headers.get(SITZUNG_KOPF, ""), doc)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            if pfad == "/v1/fundstellen/auftrag":
                code, antwort = dienst.fundstellen_auftrag(self.headers.get(SITZUNG_KOPF, ""), doc)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            ordnerwege = {"/v1/ordner": dienst.ordner_frage, "/v1/ordner/auftrag": dienst.ordner_auftrag, "/v1/ordner/freigabe": dienst.ordner_freigabe, "/v1/ordner/widerruf": dienst.ordner_widerruf, "/v1/ordner/verknuepfen": dienst.ordner_verknuepfen, "/v1/ordner/waehlen": dienst.ordner_waehlen, "/v1/ordner/maske": dienst.ordner_maske, "/v1/ordner/trennen": dienst.ordner_trennen}
            eigene = {**(ordnerwege if dienst.ordner is not None else {}), **({"/v1/aktion": dienst.aktion, "/v1/aktion/auftrag": dienst.aktion_auftrag} if dienst.aktionen else {})}
            if pfad in eigene:
                code, antwort = eigene[pfad](self.headers.get(SITZUNG_KOPF, ""), doc)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            if pfad == "/v1/urteil" and dienst.praxistest is not None:
                code, antwort = dienst.praxistest.urteil(doc)
                return self._senden(code, antwort, t0)
            if pfad == "/v1/beenden" and dienst.paket:
                if not dienst.kenne(self.headers.get(SITZUNG_KOPF, "")):
                    return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
                self._senden(200, {"beendet": True}, t0)
                return threading.Thread(target=self.server.shutdown, daemon=True).start()
            if pfad == "/v1/sitzung":
                return self._senden(200, {"sitzung": dienst.neue_sitzung()}, t0)
            if pfad in ("/v1/antwort", "/v1/auftrag"):
                frage, auswahl = doc.get("frage"), doc.get("auswahl", "")
                if isinstance(auswahl, str) and len(auswahl) > MAX_AUSWAHL:
                    return self._senden(400, {"fehler": f"Der mitgeschickte Text ist zu lang: {f'{len(auswahl):,}'.replace(',', '.')} Zeichen, höchstens {f'{MAX_AUSWAHL:,}'.replace(',', '.')} sind möglich. Bitte kürzen oder als Word- oder PDF-Datei hochladen."}, t0)
                if not isinstance(frage, str) or not frage.strip() or len(frage) > MAX_FRAGE or not isinstance(auswahl, str) or len(auswahl) > MAX_AUSWAHL:
                    return self._senden(400, {"fehler": f"Die Frage fehlt oder ist länger als {MAX_FRAGE} Zeichen."}, t0)
                if (land := doc.get("land") or "") not in ("", *startkontext.LAENDER_NAME):
                    return self._senden(400, {"fehler": "Als Land gibt es DE, AT oder CH."}, t0)
                code, antwort = (dienst.auftrag_starten if pfad == "/v1/auftrag" else dienst.antworten)(self.headers.get(SITZUNG_KOPF, ""), frage, auswahl, land)
                return self._senden(code, antwort, t0, extra={"Retry-After": antwort["wiederholen_in_s"]} if "wiederholen_in_s" in antwort else None)
            self._senden(404, {"fehler": "Nicht gefunden"}, t0)

        def do_DELETE(self):
            t0 = time.monotonic()
            pfad = self.path.split("?", 1)[0]
            if pfad.startswith("/v1/auftrag/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                code, antwort = dienst.auftrag_abbrechen(self.headers.get(SITZUNG_KOPF, ""), pfad[len("/v1/auftrag/"):])
                return self._senden(code, antwort, t0)
            if pfad.startswith("/v1/datei/"):
                if not self._erlaubt():
                    return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
                code, antwort = dienst.entferne_datei(self.headers.get(SITZUNG_KOPF, ""), urllib.parse.unquote(pfad[len("/v1/datei/"):]))
                return self._senden(code, antwort, t0)
            if pfad != "/v1/sitzung":
                return self._senden(404, {"fehler": "Nicht gefunden"}, t0)
            if not self._erlaubt():
                return self._senden(401, {"fehler": "Anmeldung nötig"}, t0, extra={"WWW-Authenticate": "Bearer"})
            sitzung = self.headers.get(SITZUNG_KOPF, "")
            if not dienst.kenne(sitzung):
                return self._senden(404, {"fehler": "Sitzung unbekannt"}, t0)
            self._senden(200, {"geloescht": dienst.schliessen(sitzung)}, t0)

    return H


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # http.server fragt hier den vollen Rechnernamen ab (socket.getfqdn); auf manchen Rechnern dauert das eine halbe Minute, gebraucht wird der Name nicht
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[0], self.server_address[1]


def baue(dienst: Dienst, host: str, port: int) -> ThreadingHTTPServer:
    httpd = _Server((host, port), handler(dienst))
    return httpd


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vyvy-Dienst: Seite und Schnittstelle für einen laufenden Modellserver")
    ap.add_argument("--server-url", default=os.environ.get("VYVY_SERVER_URL", "http://127.0.0.1:8080"), help="der Modellserver auf diesem Rechner (nur Loopback)")
    ap.add_argument("--pack", default="qwen3.5-4b", help="Name des Modellpakets in core/model_packs.json (Vorlagenparameter)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--daten", type=Path, default=Path(os.environ.get("VYVY_DATEN", "/tmp/vyvy-daten")))
    ap.add_argument("--mandant", default="live")
    ap.add_argument("--max-sitzungen", type=int, default=50)
    ap.add_argument("--warten", type=float, default=8.0, help="Sekunden, die eine Anfrage auf einen freien Slot wartet, bevor „alle Plätze belegt“ kommt")
    ap.add_argument("--warten-auftrag", type=float, default=900.0, help="Sekunden, die ein Auftrag höchstens in der Reihe auf einen freien Modellplatz wartet; die Person sieht ihre Stelle und kann abbrechen")
    ap.add_argument("--frist", type=float, default=120.0, help="Sekunden, die eine Antwort höchstens dauern darf (auf einer CPU mit kleinem Modell länger wählen)")
    ap.add_argument("--verwaist", type=float, default=45.0, help="Sekunden ohne Abfrage, nach denen ein laufender Auftrag als verwaist abgebrochen wird (die Oberfläche fragt alle 1,5 s)")
    ap.add_argument("--rate", type=float, default=20.0, help="Anfragen je Minute und Sitzung")
    ap.add_argument("--nativ", action="store_true", default=os.environ.get("VYVY_NATIV") == "1", help="Weg N: das Modell ruft Werkzeuge mit seinem eigenen Funktionsaufruf auf (der Modellserver braucht --jinja); so wurden 114/140 gemessen (Version 9)")
    ap.add_argument("--dateihilfe", choices=GD.STUFEN, default=os.environ.get("VYVY_DATEIHILFE") or "lesen", help="was das Modell ohne Werkzeug über die Dateien des Gesprächs erfährt (vyvy_core/gespraechsdateien.py); aus: nur zum Vergleich")
    ap.add_argument("--ohne-token", action="store_true", help="auf einer Nicht-Loopback-Adresse ohne Token starten (nur hinter einem angemeldeten Zugang; unter welchem Namen er Vyvy erreicht, steht in VYVY_NAMEN)")
    ap.add_argument("--server-befehl", default="", help="(nur Prüfung) die Zeile, mit der der Modellserver gestartet wurde; ohne die Pflicht-Flags startet der Dienst nicht")
    ap.add_argument("--slot-ordner", type=Path, default=os.environ.get("VYVY_SLOT_ORDNER") or None, help="der Ordner von --slot-save-path des Modellservers: damit wird der immer gleiche Vorspann einmal gerechnet und jeder Sitzung mitgegeben (vyvy_core/vorspann.py)")
    ap.add_argument("--vorspann-ordner", type=Path, default=None, help="ein Ordner auf der Platte für Kopien des Vorspanns, damit ein Neustart nicht neu rechnet; nie der Slot-Ordner. Braucht --vorspann-stand")
    ap.add_argument("--vorspann-stand", type=json.loads, default=None, help='wozu die Kopien gehören, als JSON: {"modell": SHA-256, "server": Stand, "kontext": je Slot, "kv": Typ}')
    ap.add_argument("--praxistest", type=Path, default=os.environ.get("VYVY_PRAXISTEST") or None, help="Ordner für den Praxistest mit erfundenen Unterlagen: hält Zeiten, Abbrüche und Urteile fest (vyvy_core/praxistest.py); ohne Angabe wird nichts festgehalten")
    ap.add_argument("--aktionen", action="store_true", default=os.environ.get("VYVY_AKTIONEN") == "1", help="POST /v1/aktion einschalten: Vorschläge mit Fundstelle, ohne Ausführung")
    ap.add_argument("--ordner", type=Path, default=os.environ.get("VYVY_ORDNER") or None, help="ein Ordner, in dem die Person Arbeitsordner freigeben und dann Fragen stellen kann (POST /v1/ordner); gelesen wird nur Freigegebenes. Braucht --ordner-modell und --ordner-server")
    ap.add_argument("--dateien-woertlich", action="store_true", default=os.environ.get("VYVY_DATEIEN_WOERTLICH") == "1", help="zu selbst hochgeladenen Dateien nie freien Text der KI zeigen, nur wörtliche Stellen (für kleine Modelle auf 8 GB)")
    ap.add_argument("--paket-oberflaeche", action="store_true", help="die Seite des Windows-Pakets: Einstiege, Einstellungen, Bericht und „Vyvy beenden“ (POST /v1/beenden)")
    ap.add_argument("--ordner-merken", type=Path, default=None, help="Datei, in der ein auf der Seite verknüpfter Ordner für den nächsten Start steht")
    ap.add_argument("--ordner-modell", type=Path, default=os.environ.get("VYVY_ORDNER_MODELL") or None, help="die GGUF-Datei des Embedding-Modells (Prüfsumme in core/ordner_einbetter.json)")
    ap.add_argument("--ordner-server", type=Path, default=os.environ.get("VYVY_ORDNER_SERVER") or None, help="das Programm llama-server für das Embedding-Modell")
    ap.add_argument("--maske-modell", type=Path, default=os.environ.get("VYVY_MASKE_MODELL") or None, help="der mit tools/live/maske_bauen.py gebaute Modellordner der Zusatz-Maske für feste Muster; damit lässt sie sich in der Oberfläche einschalten")
    ap.add_argument("--maske-python", default=os.environ.get("VYVY_MASKE_PYTHON") or "", help="die Python-Umgebung mit onnxruntime, tokenizers und numpy für die Zusatz-Maske (ohne Angabe die des Dienstes)")
    a = ap.parse_args(argv)
    if (a.ordner or a.ordner_modell or a.ordner_server) and not (a.ordner_modell and a.ordner_server):
        print("Die Ordnersuche braucht --ordner-modell und --ordner-server.", file=sys.stderr)
        return 2
    if a.maske_modell and not a.ordner:
        print("--maske-modell braucht --ordner: Die Zusatz-Maske gilt für den freigegebenen Ordner.", file=sys.stderr)
        return 2
    token = os.environ.get("VYVY_DIENST_TOKEN", "")
    if a.host not in LOOPBACK and not token and not a.ohne_token:
        print("Der Dienst hört nicht nur auf der Loopback-Adresse: VYVY_DIENST_TOKEN setzen oder --ohne-token (nur hinter einem angemeldeten Zugang).", file=sys.stderr)
        return 2
    if a.server_befehl and (fehlt := flags_missing(a.server_befehl.split())):
        print(f"Der Modellserver läuft ohne die Pflicht-Flags der Isolation: {fehlt}", file=sys.stderr)
        return 2
    server = LlamaServer.for_pack(model_pack.load()[a.pack], a.server_url, timeout=300)
    ordner = None
    if a.ordner_modell:
        maske = MK.Maske(ordner=str(a.maske_modell.resolve()), python=os.path.abspath(a.maske_python) if a.maske_python else sys.executable) if a.maske_modell else None
        ordner = OR.OrdnerRag(a.daten / "ordner", OI.Einbetter.festgelegt([str(a.ordner_server)], a.ordner_modell), mandant=a.mandant, rollen=frozenset({"buero"}), maske=maske)
        try:
            if maske is not None:
                maske.pruefe()
            if a.ordner:
                ordner.verknuepfe(a.ordner)
        except (OI.OrdnerFehler, MK.MaskenFehler) as e:
            print(str(e), file=sys.stderr)
            return 2
    dienst = Dienst(server, a.daten, ordner=ordner, aktionen=a.aktionen, mandant=a.mandant, max_sitzungen=a.max_sitzungen, warten_s=a.warten, frist_s=a.frist, rate_je_minute=a.rate, token=token, nativ=a.nativ, verwaist_s=a.verwaist, slot_ordner=a.slot_ordner, ordner_merken=a.ordner_merken, dateien_woertlich=a.dateien_woertlich,
                    vorspann_ordner=a.vorspann_ordner, vorspann_stand=a.vorspann_stand, warten_auftrag_s=a.warten_auftrag, dateihilfe=a.dateihilfe, praxistest=a.praxistest, paket=a.paket_oberflaeche)
    httpd = baue(dienst, a.host, a.port)

    def ende(*_):
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, ende)
    signal.signal(signal.SIGINT, ende)
    auf_stopp_warten(f"dienst-{a.port}", ende)  # Windows: der Weg, auf dem tools/live das Aufräumen erbittet
    print(f"Vyvy-Dienst auf http://{a.host}:{httpd.server_address[1]}  (Modellserver {server.url}, {dienst.broker.status()['slots']} Slots)", file=sys.stderr, flush=True)
    try:
        httpd.serve_forever()
    finally:
        dienst.beenden()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
