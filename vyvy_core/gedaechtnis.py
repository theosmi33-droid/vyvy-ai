"""Kontrolliertes Gedächtnis und Lernen (Labor, außerhalb des Releaseumfangs A11): eine kompakte SQLite-Datei, vier Arten, strikt je Nutzer und Mandant.

Arten: `fakt` (semantisch, nur nach ausdrücklicher Bestätigung der Person), `praeferenz` (Sprache, Stil, Arbeitsweise; ebenfalls nur ausdrücklich), `episode` (eine frühere Erfahrung: nur Werkzeugfolge und Ausgang,
keine Inhalte der Anfrage), und Skills (prozedural: wiederverwendbare Lösungswege als Folge von Werkzeugnamen, keine Antworttexte, keine Daten). Ein neuer Skill ist ein Kandidat; er wird erst aktiv, wenn er auf
mindestens zwei verschiedenen Aufgaben von der Person bestätigt erfolgreich war, und wird entfernt, wenn Fehlschläge überwiegen. Gleiche Wege werden zusammengeführt.

Grenzen (durch das Programm, nicht durch das Modell): der Schlüssel ist die authentifizierte Identität (Mandant, Nutzer), nie eine vom Modell genannte Kennung; ohne ausdrückliche Zustimmung der Person (`lernen`) wird
nichts gespeichert; nichts stammt aus Webseiten, Dokumenten oder Modellausgaben, nur aus der Bestätigung der Person; alles ist abrufbar und löschbar; kein Zugriff auf Modellgewichte, Code oder Rechte.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time

from . import tools as T
from .auth import Identity

AKTIV_ERFOLGE, AKTIV_AUFGABEN, RETIRE_FEHLER = 2, 2, 2
MAX_TEXT = 300


def _signatur(anfrage: str) -> str:
    """The kind of a task, not its content: a hash of its sorted subject words (several tasks with other words count as different tasks)."""
    return hashlib.sha256(" ".join(sorted(T.content_words(anfrage))).encode()).hexdigest()[:12]


_ENDUNGEN = ("", "e", "en", "n", "s", "er", "ern", "es")


def gleiches_wort(a: str, b: str) -> bool:
    """The same word in singular and plural or another inflection ("projekte" – "projekt", "kunden" – "kunde", "termine" – "termin"): one is the other plus a usual
    German ending; words of four letters or fewer must be equal ("mein" – "meine" is no common subject). The same class of miss is reported for another assistant's memory (odysseus-dev/odysseus#7482: "my projects" did not find "project");
    reproduced here before the fix: "Was weißt du über meine Projekte?" found no fact about "Projekt"."""
    if a == b:
        return True
    kurz, lang = sorted((a, b), key=len)
    return len(kurz) >= 5 and lang.startswith(kurz[:-1] if kurz.endswith("e") else kurz) and any(lang == (kurz[:-1] if kurz.endswith("e") else kurz) + e or lang == kurz + e for e in _ENDUNGEN)


class Gedaechtnis:
    def __init__(self, path: str = ":memory:") -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, tenant TEXT, user TEXT, art TEXT, text TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS skills(id INTEGER PRIMARY KEY, tenant TEXT, user TEXT, weg TEXT, status TEXT, erfolge INTEGER, fehler INTEGER, aufgaben TEXT, updated REAL);
            CREATE INDEX IF NOT EXISTS m_user ON memory(tenant, user);
            CREATE INDEX IF NOT EXISTS s_user ON skills(tenant, user);""")

    # --- Fakten, Präferenzen, Episoden -------------------------------------------------------------------------------------------------------------------
    def merke(self, who: Identity, art: str, text: str, bestaetigt: bool) -> int | None:
        """Store a fact or a preference only when the person said so (`bestaetigt`); an episode is a tool sequence with its outcome and never carries the request."""
        if art not in ("fakt", "praeferenz", "episode") or (art != "episode" and not bestaetigt):
            return None
        cur = self.db.execute("INSERT INTO memory(tenant, user, art, text, created) VALUES (?,?,?,?,?)", (who.tenant, who.user, art, text.strip()[:MAX_TEXT], time.time()))
        self.db.commit()
        return cur.lastrowid

    def erinnere(self, who: Identity, anfrage: str, k: int = 3, wege: bool = False) -> dict:
        """What is relevant to this request for this person: all preferences, the facts that share a subject word, the active skills that fit the kind of task. Nothing of other persons."""
        from .startkontext import ist_eintrag

        alle = [r[0] for r in self.db.execute("SELECT text FROM memory WHERE tenant=? AND user=? AND art='praeferenz' ORDER BY id DESC LIMIT 40", (who.tenant, who.user))]
        pref = [p for p in alle if ist_eintrag(p)] + [p for p in alle if not ist_eintrag(p)][:5]  # the answers of the getting-to-know never push out the person's own five newest preferences
        words = set(T.content_words(anfrage))
        fakten = [r[0] for r in self.db.execute("SELECT text FROM memory WHERE tenant=? AND user=? AND art='fakt' ORDER BY id DESC LIMIT 100", (who.tenant, who.user))
                  if any(gleiches_wort(a, b) for a in words for b in T.content_words(r[0]))][:k]
        # skills are offered only when asked for: the measurement (16.12.2026) showed no benefit and 42 % more time, so they are off in the standard path until a control comparison shows an advantage
        skills = [json.loads(r[0]) for r in self.db.execute("SELECT weg FROM skills WHERE tenant=? AND user=? AND status='aktiv' ORDER BY erfolge DESC LIMIT 20", (who.tenant, who.user))][:k] if wege else []
        return {"praeferenzen": pref, "fakten": fakten, "wege": skills, "rechtsraum": self.rechtsraum(who)}

    def rechtsraum(self, who: Identity) -> str:
        """The legal space the person's confirmed entries name: exactly one country (DE, AT, CH) over all of them, else empty (nothing is assumed)."""
        from .suche import rechtsraum

        texte = [r[0] for r in self.db.execute("SELECT text FROM memory WHERE tenant=? AND user=? AND art IN ('fakt', 'praeferenz')", (who.tenant, who.user))]
        return rechtsraum("\n".join(texte)) if texte else ""

    def liste(self, who: Identity) -> dict:
        return {"erinnerungen": [{"id": r[0], "art": r[1], "text": r[2]} for r in self.db.execute("SELECT id, art, text FROM memory WHERE tenant=? AND user=? ORDER BY id", (who.tenant, who.user))],
                "skills": [{"id": r[0], "weg": json.loads(r[1]), "status": r[2], "erfolge": r[3], "fehler": r[4]} for r in self.db.execute("SELECT id, weg, status, erfolge, fehler FROM skills WHERE tenant=? AND user=? ORDER BY id", (who.tenant, who.user))]}

    def vergiss(self, who: Identity, alles: bool = True, id_: int | None = None, art: str = "") -> int:
        n = 0
        for tab in ("memory", "skills"):
            q, a = f"DELETE FROM {tab} WHERE tenant=? AND user=?", [who.tenant, who.user]
            if id_ is not None and (tab == "memory") == (art != "skill"):
                q, a = q + " AND id=?", a + [id_]
            elif not alles:
                continue
            n += self.db.execute(q, a).rowcount
        self.db.commit()
        return n

    # --- Skills ----------------------------------------------------------------------------------------------------------------------------------------
    def skill_vorschlagen(self, who: Identity, weg: list[str]) -> int | None:
        """A successful tool sequence of at least two steps becomes a candidate (or counts for the same sequence that exists already)."""
        weg = [w for w in weg if w]
        if len(weg) < 2:
            return None
        key = json.dumps(weg)
        row = self.db.execute("SELECT id FROM skills WHERE tenant=? AND user=? AND weg=?", (who.tenant, who.user, key)).fetchone()
        if row:
            return row[0]
        cur = self.db.execute("INSERT INTO skills(tenant, user, weg, status, erfolge, fehler, aufgaben, updated) VALUES (?,?,?,?,0,0,'[]',?)", (who.tenant, who.user, key, "kandidat", time.time()))
        self.db.commit()
        return cur.lastrowid

    def skill_urteil(self, who: Identity, skill_id: int, anfrage: str, gut: bool) -> str:
        """The person's confirmation (or complaint) for a run that used this way. Active after two successes on two different tasks; retired when failures reach two more than successes."""
        row = self.db.execute("SELECT erfolge, fehler, aufgaben, status FROM skills WHERE id=? AND tenant=? AND user=?", (skill_id, who.tenant, who.user)).fetchone()
        if not row:
            return ""
        erfolge, fehler, aufgaben, status = row[0], row[1], set(json.loads(row[2])), row[3]
        if gut:
            erfolge += 1
            aufgaben.add(_signatur(anfrage))
        else:
            fehler += 1
        if status == "kandidat" and erfolge >= AKTIV_ERFOLGE and len(aufgaben) >= AKTIV_AUFGABEN:
            status = "aktiv"
        if fehler - erfolge >= RETIRE_FEHLER:
            status = "entfernt"
        self.db.execute("UPDATE skills SET erfolge=?, fehler=?, aufgaben=?, status=?, updated=? WHERE id=?", (erfolge, fehler, json.dumps(sorted(aufgaben)), status, time.time(), skill_id))
        self.db.commit()
        return status

    def aufraeumen(self, who: Identity) -> int:
        """Retired skills are deleted; a way that is a prefix of another active way is merged into it (its counts move over)."""
        n = self.db.execute("DELETE FROM skills WHERE tenant=? AND user=? AND status='entfernt'", (who.tenant, who.user)).rowcount
        self.db.commit()
        return n


_MERKE = re.compile(r"(?is)^\s*(?:merk(?:e)?\s+dir|merke\s+dir)\s*[:,-]?\s*(.+)$")
_PRAEF = re.compile(r"(?i)\b(?:bevorzug\w*|anrede|duz\w*|siez\w*|\bdu\b|immer\s+kurz|knapp|ausführlich|stil|ton|sprache)\b")


def befehl(g: Gedaechtnis, who: Identity, utterance: str, erlaubt: bool) -> str | None:
    """The memory commands of the person (deterministic control, no model): "Merke dir: …", "Was weißt du über mich?", "Vergiss alles". None = not a memory command."""
    u = utterance.strip()
    if m := _MERKE.match(u):
        if not erlaubt:
            return "Das Gedächtnis ist ausgeschaltet. Schalten Sie „Lernen und Gedächtnis erlauben“ ein, dann merke ich es mir."
        art = "praeferenz" if _PRAEF.search(m.group(1)) else "fakt"
        return f"Gemerkt ({'Präferenz' if art == 'praeferenz' else 'Fakt'}): {m.group(1).strip()[:MAX_TEXT]}" if g.merke(who, art, m.group(1), True) else None
    if re.match(r"(?i)^\s*was\s+wei(?:ß|ss)t\s+du\s+(?:alles\s+)?(?:über\s+mich|von\s+mir)\b", u):
        d = g.liste(who)
        zeilen = [f"- {e['art']} {e['id']}: {e['text']}" for e in d["erinnerungen"]] + [f"- Skill {s['id']} ({s['status']}, {s['erfolge']} Erfolge): {' → '.join(s['weg'])}" for s in d["skills"]]
        return "Das habe ich gespeichert:\n" + "\n".join(zeilen) if zeilen else "Ich habe nichts über Sie gespeichert."
    if re.match(r"(?i)^\s*(?:vergiss\s+(?:alles|das\s+alles|alles\s+über\s+mich)|lösche\s+(?:mein\s+)?ged[äa]chtnis)\b", u):
        return f"Gelöscht: {g.vergiss(who)} Einträge."
    return None
