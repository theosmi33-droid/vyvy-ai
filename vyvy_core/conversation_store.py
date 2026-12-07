"""Persistent conversation memory: the references of a conversation (which tool, which day, which mail, document, table, project) survive a restart, the words do not.

The engine's follow-up logic ("und übermorgen?", "die andere Mail") needs only the route of the earlier answers. This store keeps exactly that, per tenant, user and session, for a limited time:
  * no utterances, no answers, no note text, no search words: only the tool and the identifier-like route fields (`KEEP`), each a short string;
  * bound to tenant AND user: another person, another tenant or a wrong session id gets an empty history; nothing is shared;
  * expires: a conversation older than `ttl_hours` (24 by default, a development profile, not a legal period) is gone on the next access; `forget` removes it at once (new conversation, logout);
  * a loaded reference is only a hint: the engine authorises every object again when the follow-up runs (`Assistant._ask`), so a right withdrawn in between still applies.
Usage with the unchanged assistant: `assistant.history = store.load(who, session)` before `ask`, `store.save(who, session, assistant.history)` after.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

from .auth import Identity

KEEP = ("date", "period", "mail_id", "doc_id", "doc_id2", "sheet_id", "project_id", "column")
MAX_TURNS = 12
_SESSION = re.compile(r"[A-Za-z0-9_-]{8,64}")


class ConversationStore:
    def __init__(self, path: Path | str, ttl_hours: int = 24) -> None:
        if not 1 <= ttl_hours <= 24 * 30:
            raise ValueError("ttl_hours muss zwischen 1 und 720 liegen")
        self.path, self.ttl = Path(path), dt.timedelta(hours=ttl_hours)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._con() as con:
            con.execute("CREATE TABLE IF NOT EXISTS conversation (tenant TEXT NOT NULL, user TEXT NOT NULL, session TEXT NOT NULL, updated TEXT NOT NULL, history TEXT NOT NULL, PRIMARY KEY (tenant, user, session))")

    def _con(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=15)

    @staticmethod
    def _slim(history: list[dict]) -> list[dict]:
        out = []
        for turn in history[-MAX_TURNS:]:
            route = turn.get("route") or {}
            out.append({"tool": str(turn.get("tool", ""))[:40], "route": {"tool": str(route.get("tool", ""))[:40], **{k: str(route[k])[:80] for k in KEEP if isinstance(route.get(k), str) and route[k]}}})
        return out

    def save(self, who: Identity, session: str, history: list[dict], now: dt.datetime | None = None) -> None:
        if not _SESSION.fullmatch(session or ""):
            raise ValueError("Sitzungskennung ungültig")
        now = now or dt.datetime.now(dt.timezone.utc)
        with self._con() as con:
            con.execute("INSERT INTO conversation(tenant,user,session,updated,history) VALUES(?,?,?,?,?) ON CONFLICT(tenant,user,session) DO UPDATE SET updated=excluded.updated, history=excluded.history",
                        (who.tenant, who.user, session, now.isoformat(), json.dumps(self._slim(history), ensure_ascii=False)))
            con.execute("DELETE FROM conversation WHERE updated < ?", ((now - self.ttl).isoformat(),))

    def load(self, who: Identity, session: str, now: dt.datetime | None = None) -> list[dict]:
        now = now or dt.datetime.now(dt.timezone.utc)
        if not _SESSION.fullmatch(session or ""):
            return []
        with self._con() as con:
            con.execute("DELETE FROM conversation WHERE updated < ?", ((now - self.ttl).isoformat(),))
            row = con.execute("SELECT history FROM conversation WHERE tenant=? AND user=? AND session=?", (who.tenant, who.user, session)).fetchone()
        return json.loads(row[0]) if row else []

    def forget(self, who: Identity, session: str) -> None:
        with self._con() as con:
            con.execute("DELETE FROM conversation WHERE tenant=? AND user=? AND session=?", (who.tenant, who.user, session))

    def forget_user(self, who: Identity) -> int:
        with self._con() as con:
            return con.execute("DELETE FROM conversation WHERE tenant=? AND user=?", (who.tenant, who.user)).rowcount
