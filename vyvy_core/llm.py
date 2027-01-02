"""Model backends behind one small interface: the engine does not care which runtime produces the text.

LlamaServer talks to a local llama.cpp server (OpenAI-compatible endpoint) and can force the output to a JSON schema (constrained decoding), which makes the tool
call always parseable. Scripted is a deterministic stand-in for tests of the engine itself; it says nothing about any model.
"""

from __future__ import annotations

import http.client
import io
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

from . import fremdtext, rechenschrift


@dataclass
class Completion:
    text: str
    completion_tokens: int | None = None
    prompt_tokens: int | None = None
    seconds: float = 0.0
    timings: dict | None = None  # the server's own measurement of this call: prompt_n, prompt_ms, predicted_n, predicted_ms (prefill and generation apart)
    finish_reason: str = "stop"  # "length" = the text was cut (token limit or end of the context): it must not be shown as if it were complete
    reasoning: str = ""  # what the runtime split off as the model's thinking (`reasoning_content`): never part of an answer, kept only to explain an empty or cut-off text
    tool_calls: list = field(default_factory=list)  # native function calls of the model: [(name, {argument: value})]; empty when it answered with text


class Abgebrochen(OSError):
    """Der Dienst hat die Anfrage an das Modell abgebrochen (die Person, ein verwaister Auftrag, das Ende der Sitzung). Ein OSError, damit der Kern seine Schleife ohne Absturz beendet."""


class EingabeZuLang(OSError):
    """Die Eingabe passt nicht in das Fenster des Modells: Wiederholen hilft nie, nur weniger Text. Ein OSError wie jeder andere Ausfall, damit der Kern seine Schleife ohne Absturz beendet."""


def _ist_zu_lang(e: urllib.error.HTTPError) -> bool:
    try:
        return json.loads(e.read())["error"]["type"] == "exceed_context_size_error"
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return False


def _post_abbrechbar(url: str, body: bytes, timeout: float, abbruch: threading.Event | None, zeile: Callable[[bytes], None] | None = None) -> bytes:
    """POST an den Modellserver, der sich jederzeit abbrechen lässt: der Abbruch schließt die Verbindung, llama-server sieht das Ende und hört auf zu rechnen (CPU und Slot sind frei).
    `zeile` bekommt jede Zeile, sobald sie da ist (fortlaufende Antwort); `timeout` gilt für die ganze Antwort, denn die Frist der Verbindung beginnt mit jeder Zeile neu; nach Ablauf wird aufgelegt."""
    if abbruch is not None and abbruch.is_set():
        raise Abgebrochen("abgebrochen")
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
    erg: dict = {}
    leitung: list[socket.socket] = []  # gemerkt, weil http.client sie nach dem Kopf der Antwort vergessen kann: Ohne sie ließe sich eine laufende Antwort nicht abbrechen
    fertig = threading.Event()
    ende = time.monotonic() + timeout

    def lauf() -> None:
        try:
            conn.connect()
            leitung.append(conn.sock)
            conn.request("POST", u.path or "/", body=body, headers={"Content-Type": "application/json"})
            r = conn.getresponse()
            if zeile is None or r.status >= 400:
                daten = r.read()
            else:
                teile = []
                while (z := r.readline()):
                    teile.append(z)
                    zeile(z)
                daten = b"".join(teile)
            if r.status >= 400:
                raise urllib.error.HTTPError(url, r.status, r.reason, r.headers, io.BytesIO(daten))
            erg["daten"] = daten
        except BaseException as e:  # noqa: BLE001 - an den Aufrufer weitergereicht
            erg["fehler"] = e
        finally:
            fertig.set()

    def schliesse() -> None:
        try:
            for s in leitung:
                s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        conn.close()

    threading.Thread(target=lauf, daemon=True).start()
    while not fertig.wait(0.1):
        if abbruch is not None and abbruch.is_set():
            schliesse()
            raise Abgebrochen("abgebrochen")
        if time.monotonic() > ende:
            schliesse()
            raise TimeoutError("Zeitgrenze des Modellaufrufs")
    schliesse()  # auch nach einem Fehler: sonst rechnet der Server weiter, bis der Speicher aufgeräumt wird
    if abbruch is not None and abbruch.is_set() and "fehler" in erg:
        raise Abgebrochen("abgebrochen")
    if "fehler" in erg:
        raise erg["fehler"]
    return erg["daten"]


class _Mitleser:
    """Setzt die fortlaufende Antwort des Modellservers (Server-Sent Events, OpenAI-Format) zu demselben Dokument zusammen, das er sonst am Ende schickt; `bei_text` bekommt den bisherigen Text nach jedem Stück."""

    def __init__(self, bei_text: Callable[[str], None], bei_fortschritt: Callable[[int, int], None] | None = None) -> None:
        self.bei_fortschritt = bei_fortschritt
        self.bei_text, self.text, self.denken, self.aufrufe, self.grund, self.rest, self.fehler, self.ganz, self.gesehen = bei_text, "", "", {}, None, {}, None, False, False

    def zeile(self, z: bytes) -> None:
        z = z.strip()
        if not z.startswith(b"data:"):
            if z.startswith(b"error:"):
                self.fehler = z[6:].decode("utf-8", "replace")
            return
        self.gesehen = True
        inhalt = z[5:].strip()
        if inhalt == b"[DONE]":
            self.ganz = True
            return
        try:
            doc = json.loads(inhalt)
        except ValueError:
            self.fehler = "unlesbare Zeile"
            return
        if doc.get("error"):
            self.fehler = str(doc["error"])
            return
        self.rest.update({k: doc[k] for k in ("usage", "timings") if isinstance(doc.get(k), dict)})
        if self.bei_fortschritt is not None and isinstance(p := doc.get("prompt_progress"), dict):  # nur mit "return_progress": so weit hat der Server die Eingabe gelesen
            gelesen, gesamt = p.get("processed"), p.get("total")
            if isinstance(gelesen, int) and isinstance(gesamt, int) and gesamt > 0:
                self.bei_fortschritt(min(gelesen, gesamt), gesamt)
        for c in doc.get("choices") or []:
            self.grund = c.get("finish_reason") or self.grund
            d = c.get("delta") or {}
            self.denken += d.get("reasoning_content") or ""
            for a in d.get("tool_calls") or []:
                ziel, f = self.aufrufe.setdefault(a.get("index", 0), {"name": "", "arguments": ""}), a.get("function") or {}
                ziel["name"] += f.get("name") or ""
                ziel["arguments"] += f.get("arguments") or ""
            if d.get("content"):
                self.text += d["content"]
                self.bei_text(self.text)

    def dokument(self, daten: bytes) -> dict:
        if not self.gesehen and self.fehler is None:  # ein Server, der alles am Ende schickt
            return json.loads(daten)
        if self.fehler is not None or not self.ganz or self.grund is None:  # mitten im Text abgerissen: nie als fertige Antwort weitergeben
            raise ConnectionError(f"Die Antwort des Modellservers ist unvollständig: {self.fehler or 'Verbindung beendet'}"[:300])
        return {**self.rest, "choices": [{"finish_reason": self.grund, "message": {"content": self.text, "reasoning_content": self.denken, "tool_calls": [{"function": a} for _, a in sorted(self.aufrufe.items())]}}]}


class Chat(Protocol):
    def reset_cache(self) -> bool: ...  # optional: drop every cached prompt state of the runtime (another person, another set of rights); True when it is certain that nothing is left

    def complete(self, messages: list[dict], *, schema: dict | None = None, max_tokens: int = 300, grammar: str | None = None) -> Completion: ...


def nur_lokal(url: str) -> str:
    """The model is only ever spoken to on this machine (DS-02, owner order 17.12.2026: no unauthorised transfer, no hidden cloud fallback): a URL whose host is not loopback is refused
    when the client is built, so that a configuration, an environment variable or a "writer model" cannot send a request or a conversation to another computer."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise PermissionError(f"Das Sprachmodell darf nur lokal angesprochen werden (127.0.0.1), nicht {host or url!r}")
    return url


#: Umlaute und übrige Zeichen aus Latin-1, Gedankenstriche, Anführungszeichen, Euro; nie ein ASCII-Zeichen (das zerlegte ein JSON)
_ZEICHENCODE = re.compile(r"\\{1,2}u(00[89a-fA-F][0-9a-fA-F]|20[12][0-9a-fA-F]|20[aA][cC])")


def ohne_zeichencodes(text: str, nachrichten: list[dict]) -> str:
    """„m\\u00f6glich“ zu „möglich“: Manche Modelle schreiben den Code statt des Zeichens (25.12.2026, Gemma 4 12B in drei Schreiben). Spricht die Anfrage selbst von solchen Codes, bleibt der Text."""
    if "\\u" not in text or any("\\u0" in str(m.get("content") or "") for m in nachrichten if m.get("role") == "user"):
        return text
    return _ZEICHENCODE.sub(lambda m: chr(int(m[1], 16)), text)


#: Zeilen aus dem inneren Antwortformat, die das Modell in den Text schreibt („aktion antwort mit text (wissen)“, „aktion = schreiben; art = text“); nur ganz am Anfang oder Ende, nur klein geschrieben
_GERUEST_ZEILE = r"[ \t]*(?:aktion(?:[ \t]*=)?[ \t]+(?:antwort|schreiben)\b[^\n]{0,60}|art[ \t]*=[ \t]*\w+|wissen(?:[ \t]*=[ \t]*\w+)?|\(wissen\))[ \t]*"
_GERUEST = re.compile(rf"\A(?:\s*{_GERUEST_ZEILE}\n)+|(?:\n{_GERUEST_ZEILE})+\s*\Z")


def ohne_geruest(text: str) -> str:
    """Der Text ohne Gerüstzeilen: Sie standen unter Briefen und ließen die Prüfung auf Anrede scheitern (25.12.2026, Gemma 4 12B)."""
    return _GERUEST.sub("", text).strip() if _GERUEST.search(text) else text


class LlamaServer:
    liest_mit = True  # `complete(bei_text=…)` geht: Der Text ist schon zu sehen, während das Modell schreibt

    def __init__(self, url: str = "http://127.0.0.1:8080", timeout: int = 600, template_kwargs: dict | None = None) -> None:
        self.url, self.timeout = nur_lokal(url).rstrip("/"), timeout
        self.reset_error = ""
        self.shared = False  # True once a SlotBroker serves several tenants from this server: the global erase below is then refused (it would end the prompt state of every other conversation)
        self.template_kwargs = {"enable_thinking": False} if template_kwargs is None else template_kwargs  # from the model pack (vyvy_core/model_pack.py); the default is the reference model's

    @classmethod
    def for_pack(cls, pack, url: str = "http://127.0.0.1:8080", timeout: int = 600) -> "LlamaServer":
        return cls(url, timeout, dict(pack.template_kwargs))

    def slot_kontext(self) -> int:
        """How many tokens fit into one slot (`GET /slots`, n_ctx); 0 when the server does not say."""
        try:
            with urllib.request.urlopen(self.url + "/slots", timeout=10) as r:
                return min((int(s.get("n_ctx") or 0) for s in json.loads(r.read())), default=0)
        except (OSError, ValueError, TypeError, AttributeError):
            return 0

    def slot_ids(self) -> list[int]:
        """The slot numbers of the running server (`GET /slots`); empty when they cannot be listed."""
        try:
            with urllib.request.urlopen(self.url + "/slots", timeout=10) as r:
                return [s["id"] for s in json.loads(r.read()) if isinstance(s, dict) and isinstance(s.get("id"), int)]
        except (OSError, ValueError, KeyError):
            return []

    def erase_slot(self, slot: int) -> bool:
        """Erase the prompt state of ONE slot (`POST /slots/<id>?action=erase`). False when the runtime cannot do it (no `--slot-save-path`: HTTP 501); the reason stands in `reset_error`."""
        try:
            req = urllib.request.Request(f"{self.url}/slots/{int(slot)}?action=erase", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
        except urllib.error.HTTPError as e:
            self.reset_error = f"HTTP {e.code}" + (" (Server ohne --slot-save-path: Slot-Aktionen sind abgeschaltet)" if e.code == 501 else "")
            return False
        except (OSError, ValueError) as e:
            self.reset_error = type(e).__name__
            return False
        self.reset_error = ""
        return True

    def _slot_datei(self, slot: int, was: str, name: str, feld: str) -> bool:
        try:
            req = urllib.request.Request(f"{self.url}/slots/{int(slot)}?action={was}", data=json.dumps({"filename": name}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=60) as r:
                return int(json.loads(r.read()).get(feld) or 0) > 0
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def save_slot(self, slot: int, name: str) -> bool:
        """Write the state of ONE slot to a file in the server's `--slot-save-path`. Only vyvy_core/vorspann.py calls it, for a slot that holds nothing but the program's own instructions."""
        return self._slot_datei(slot, "save", name, "n_saved")

    def restore_slot(self, slot: int, name: str) -> bool:
        """Replace the state of ONE slot by a file written by `save_slot`; False when the server refused it (the slot is then empty)."""
        return self._slot_datei(slot, "restore", name, "n_restored")

    def reset_cache(self) -> bool:
        """Erase the prompt cache of every slot (`POST /slots/<id>?action=erase`, pinned runtime). The runtime keeps prompt states across requests and may restore one into another conversation (llama.cpp #27148): when
        the person or the set of rights changes, nothing of the earlier conversation may stay in it. False when the slots cannot be listed or one of them cannot be erased: the caller must treat that as `not isolated`.
        A server shared by several tenants (`shared`, set by the SlotBroker) never erases every slot: that would end the running conversations of the others; each tenant erases only its own slot (vyvy_core/slot_broker.py)."""
        if self.shared:
            self.reset_error = "geteilter Server: nur die eigene Sitzung wird gelöscht (SlotBroker)"
            return False
        try:
            with urllib.request.urlopen(self.url + "/slots", timeout=10) as r:
                slots = json.loads(r.read())
            ids = [s["id"] for s in slots if isinstance(s, dict) and isinstance(s.get("id"), int)]
            if not ids:
                return False
            for i in ids:
                req = urllib.request.Request(f"{self.url}/slots/{i}?action=erase", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=30) as r:
                    r.read()
        except urllib.error.HTTPError as e:
            self.reset_error = f"HTTP {e.code}" + (" (Server ohne --slot-save-path: Slot-Aktionen sind abgeschaltet)" if e.code == 501 else "")
            return False
        except (OSError, ValueError, KeyError) as e:
            self.reset_error = type(e).__name__
            return False
        self.reset_error = ""
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None, timeout=None, tools=None, slot: int | None = None, cache: bool = True, abbruch: threading.Event | None = None,
                 bei_text: Callable[[str], None] | None = None, bei_fortschritt: Callable[[int, int], None] | None = None) -> Completion:
        messages = [fremdtext.nachricht(m) for m in messages]  # der eine Weg zum Modellserver: Steuermarken aus Dateien bleiben Text
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "seed": 1, "cache_prompt": bool(cache), "chat_template_kwargs": self.template_kwargs}
        if slot is not None:
            body["id_slot"] = int(slot)  # the request runs in THIS slot only (a tenant's slot, vyvy_core/slot_broker.py)
        if grammar is not None:
            body["grammar"] = grammar  # GBNF of the runtime: used for the compact route (a schema and a grammar are never sent together)
        elif schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        if tools:
            body["tools"] = tools  # the model's own function calling (the template of the file, `--jinja`)
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0 = time.time()
        try:
            if bei_text is not None or bei_fortschritt is not None:
                mit = _Mitleser(bei_text or (lambda _: None), bei_fortschritt)
                strom = {**body, "stream": True, "stream_options": {"include_usage": True}, **({"return_progress": True} if bei_fortschritt is not None else {})}
                daten = _post_abbrechbar(self.url + "/v1/chat/completions", json.dumps(strom).encode(), timeout or self.timeout, abbruch, mit.zeile)
                doc = mit.dokument(daten)
            elif abbruch is not None:  # abortable: the service closes the connection, the server stops computing
                doc = json.loads(_post_abbrechbar(self.url + "/v1/chat/completions", json.dumps(body).encode(), timeout or self.timeout, abbruch))
            else:
                with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:  # an enforceable limit: the socket gives up after `timeout` seconds without data
                    doc = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if _ist_zu_lang(e):
                raise EingabeZuLang("Die Eingabe ist größer als das Fenster des Modells") from None
            raise
        usage = doc.get("usage", {})
        tm = doc.get("timings") if isinstance(doc.get("timings"), dict) else None
        keep = {k: tm[k] for k in ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "cache_n") if k in tm and isinstance(tm[k], (int, float))} if tm else None
        reason = doc["choices"][0].get("finish_reason")
        msg = doc["choices"][0]["message"]
        calls = []
        for c in msg.get("tool_calls") or []:
            try:
                f = c["function"]
                args = f["arguments"]
                args = json.loads(args) if isinstance(args, str) else dict(args)
                calls.append((str(f["name"]), {k: ohne_zeichencodes(v, messages) if isinstance(v, str) else v for k, v in args.items()}))
            except (KeyError, TypeError, ValueError):
                continue
        return Completion(rechenschrift.normalisiere(ohne_geruest(ohne_zeichencodes(msg.get("content") or "", messages)), messages), usage.get("completion_tokens"), usage.get("prompt_tokens"), time.time() - t0, keep, reason if isinstance(reason, str) else "stop", str(msg.get("reasoning_content") or ""), calls)


class OpenAiServer:
    """Any runtime with the plain OpenAI chat endpoint (LiteRT-LM `serve`, vLLM, ...): no llama.cpp extras (no grammar, no slot actions). A schema is sent as `response_format`, a runtime that ignores it just answers
    free text; a grammar is not sent (the caller gets unconstrained text and must parse). It cannot erase the prompt state of another conversation: `reset_cache` says False, so the answer carries `cache_isolation:
    not_assured` as with any runtime that cannot prove it. For experiments and a possible writer role; the product's routing stays on a runtime with constrained decoding."""

    def __init__(self, url: str, model: str, timeout: int = 600) -> None:
        self.url, self.model, self.timeout = nur_lokal(url).rstrip("/"), model, timeout
        self.reset_error = "Laufzeit ohne Zustandsfreigabe"

    def reset_cache(self) -> bool:
        return False

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None) -> Completion:
        body = {"model": self.model, "messages": [fremdtext.nachricht(m) for m in messages], "max_tokens": max_tokens, "temperature": 0, "stream": False}
        if schema is not None and grammar is None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            doc = json.loads(r.read())
        usage = doc.get("usage", {})
        reason = doc["choices"][0].get("finish_reason")
        msg = doc["choices"][0]["message"]
        return Completion(msg.get("content") or "", usage.get("completion_tokens"), usage.get("prompt_tokens"), time.time() - t0, None, reason if isinstance(reason, str) else "stop", "")


@dataclass
class Scripted:
    """Answers from a function (messages, schema) -> str. Records every call."""

    fn: Callable[[list[dict], dict | None], str]
    calls: list[dict] = field(default_factory=list)
    resets: int = 0

    def reset_cache(self) -> bool:
        self.resets += 1
        return True

    def complete(self, messages, *, schema=None, max_tokens=300, grammar=None, timeout=None, tools=None) -> Completion:
        self.calls.append({"messages": messages, "schema": schema, "grammar": grammar})
        text = self.fn(messages, {"grammar": grammar} if grammar is not None else schema)  # a function that serves the compact route sees the grammar as {"grammar": ...}
        return Completion(text, completion_tokens=len(text.split()))
