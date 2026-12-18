"""The consumer entry of the engine: set up, chat, diagnose, update, roll back, uninstall. One module, no new framework, built from what exists (hardware, operating profiles, signed packages, the assistant).

    python -m vyvy_core.product setup  [--data-dir D] [--package P --public-key-file K] [--backend auto|litert|llama|stand_in|none]
    python -m vyvy_core.product chat   "Frage"  [--data-dir D]
    python -m vyvy_core.product status | diagnose [--json]
    python -m vyvy_core.product update P --public-key-file K     |  rollback  |  uninstall [--purge-data]

What the person sees: German sentences, no model names, no quantisation, no backend. What is written: ONE folder (`--data-dir`, by default the operating system's own place for application data) with `state.json` (versioned,
migrated with a backup of the old file), `store/` (signed model packages, one active), `logs/`. Nothing leaves the machine; nothing is downloaded by this module (a package is a folder that travels on any medium).

Honesty rules (the report of every command carries them): a profile that is not released is called `Entwicklungsstand` and the chat says so; a machine below the smallest class gets the base scope without a language
model (`lite`): templates and deterministic answers only, said openly; a stand-in model is labelled `Ersatzmodell`; nothing here claims a qualified product. The agent cycle is never switched on here.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path

from . import hardware, operating_profile
from . import model_update as mu

STATE_VERSION = 2
APP = "VYVY"


def default_data_dir(env=None, system: str | None = None) -> Path:
    env = os.environ if env is None else env
    system = system or platform.system()
    if system == "Windows":
        return Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / APP
    return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP.lower()


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- state, migration --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def load_state(data: Path) -> dict:
    p = data / "state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_state(data: Path, state: dict) -> None:
    data.mkdir(parents=True, exist_ok=True)
    tmp = data / "state.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, data / "state.json")  # one atomic replace: a power cut leaves the old or the new file, never half of one


def migrate(data: Path) -> dict:
    """Bring an older state file to the current version. The old file is copied to `state.v<old>.bak` first and never deleted by this module; an unknown NEWER version is refused (a newer program wrote it)."""
    state = load_state(data)
    if not state:
        return {"migrated": False, "from": None, "to": STATE_VERSION}
    v = int(state.get("schema_version", 1))
    if v > STATE_VERSION:
        raise RuntimeError(f"Die Daten stammen von einer neueren Version ({v}); diese Version ({STATE_VERSION}) ändert sie nicht.")
    if v == STATE_VERSION:
        return {"migrated": False, "from": v, "to": v}
    shutil.copy2(data / "state.json", data / f"state.v{v}.bak")
    if v < 2:
        state.setdefault("packages", [])  # version 1 kept one `model` entry; version 2 keeps a list and the signed store
        if state.get("model"):
            state["packages"].append({"legacy": state.pop("model")})
        state["profile"] = state.get("profile")
    state["schema_version"] = STATE_VERSION
    state["migrated_at"] = now()
    save_state(data, state)
    return {"migrated": True, "from": v, "to": STATE_VERSION}


# ---- dependency check, hardware, profile ------------------------------------------------------------------------------------------------------------------------------------------------------
def dependency_check(data: Path, host=None) -> dict:
    """What the product needs from the machine, in sentences a person understands; `ok` is false only for what really stops the setup."""
    host = host or hardware.detect_host()
    problems, notes = [], []
    if sys.version_info < (3, 10):
        problems.append("Die Programmumgebung ist zu alt (Python 3.10 oder neuer wird gebraucht).")
    free = shutil.disk_usage(data if data.exists() else (data.parent if data.parent.exists() else Path.home())).free
    if free < 6 * 10**9:
        problems.append(f"Zu wenig freier Speicherplatz ({free / 1e9:.1f} GB frei, mindestens 6 GB nötig).")
    if host.ram_bytes is None:
        notes.append("Der Arbeitsspeicher konnte nicht gelesen werden; es wird vorsichtig der Grundumfang gewählt.")
    return {"ok": not problems, "problems": problems, "notes": notes, "free_disk_gb": round(free / 1e9, 1), "ram_gb": round(host.ram_bytes / 1e9, 1) if host.ram_bytes else None}


def choose_profile(host, profiles: dict | None = None, doc: dict | None = None) -> dict:
    """The largest class the memory carries, and its main operating profile. No class fits: the base scope without a model. Never a silent step up and never a profile that is not in the file."""
    profiles = profiles or hardware.load_profiles()
    doc = doc or operating_profile.load()
    fitting = [p for p in profiles.values() if host.ram_bytes and p.target_system_ram_bytes * hardware.RAM_TOLERANZ <= host.ram_bytes and not p.planned]
    if not fitting:
        return {"mode": "lite", "class": None, "profile": None, "qualified": False,
                "message": "Dieser Rechner hat zu wenig Arbeitsspeicher für das Sprachmodell. Es läuft der Grundumfang: feste Auskünfte aus Ihren Daten und Vorlagen, ohne freie Textgenerierung."}
    cls = max(fitting, key=lambda p: p.target_system_ram_bytes)
    main = next((p for p in doc.get("profiles", []) if p["class"] == cls.key and p["role"] == "main"), None)
    if main is None:
        return {"mode": "lite", "class": cls.key, "profile": None, "qualified": False, "message": "Für diese Geräteklasse gibt es noch kein geprüftes Modell. Es läuft der Grundumfang."}
    qualified = main["status"] == "freigegeben"
    msg = "Das Sprachmodell für diesen Rechner wurde ausgewählt." + ("" if qualified else " Es ist noch im Entwicklungsstand und nicht freigegeben; Antworten bitte prüfen.")
    return {"mode": "model", "class": cls.key, "profile": main["id"], "qualified": qualified, "status": main["status"], "message": msg}


# ---- packages ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def install_package(data: Path, package: Path, public_key_file: Path, core_api: int = 2, machine_class: str = "professional-8gb", memory_limit_mb: int = 8000) -> dict:
    """A signed package folder (manifest.json plus its files) into the store. Verified against the maker's public key, hashed while copying; an unsigned or altered package installs nothing."""
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    key = bytes.fromhex(public_key_file.read_text(encoding="utf-8").strip())
    store = data / "store"
    store.mkdir(parents=True, exist_ok=True)
    final = mu.install(manifest, package, store, key, core_api, machine_class, memory_limit_mb)
    return {"installed": str(final.relative_to(store)), "revision": manifest["revision"][:12], "sequence": manifest.get("sequence")}


def active_package(data: Path) -> str | None:
    return mu.read_active(data / "store")["active"]


# ---- commands ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def setup(data: Path, package: Path | None = None, public_key_file: Path | None = None, backend: str = "auto") -> dict:
    t0 = time.monotonic()
    data.mkdir(parents=True, exist_ok=True)
    (data / "logs").mkdir(exist_ok=True)
    rep: dict = {"command": "setup", "steps": []}
    mig = migrate(data)
    rep["steps"].append({"step": "Daten prüfen und gegebenenfalls auf die neue Version bringen", "ok": True, "detail": mig})
    host = hardware.detect_host()
    dep = dependency_check(data, host)
    rep["steps"].append({"step": "Voraussetzungen prüfen", "ok": dep["ok"], "detail": dep})
    if not dep["ok"]:
        rep.update(ok=False, message=" ".join(dep["problems"]))
        return rep
    prof = choose_profile(host)
    rep["steps"].append({"step": "Passendes Profil wählen", "ok": True, "detail": prof})
    state = load_state(data) or {"schema_version": STATE_VERSION, "created_at": now(), "packages": []}
    state.update(profile=prof["profile"], mode=prof["mode"], class_=prof["class"], qualified=prof["qualified"], backend=backend, host={"os": host.os, "ram_gb": dep["ram_gb"], "cores": host.physical_cores})
    if package is not None:
        if public_key_file is None:
            rep["steps"].append({"step": "Modellpaket einspielen", "ok": False, "detail": "Ohne Prüfschlüssel des Herstellers wird kein Paket eingespielt."})
            rep.update(ok=False, message="Das Modellpaket wurde nicht eingespielt: der Prüfschlüssel fehlt.")
            return rep
        try:
            got = install_package(data, package, public_key_file, machine_class=prof["class"] or "professional-8gb")
            store = data / "store"
            mu.write_active(store, got["installed"], mu.read_active(store)["active"])
            state["packages"].append({**got, "installed_at": now()})
            rep["steps"].append({"step": "Modellpaket prüfen (Signatur, Prüfsumme) und einspielen", "ok": True, "detail": got})
        except mu.UpdateError as e:
            rep["steps"].append({"step": "Modellpaket prüfen (Signatur, Prüfsumme) und einspielen", "ok": False, "detail": str(e)})
            rep.update(ok=False, message=f"Das Modellpaket wurde abgelehnt: {e}")
            return rep
    save_state(data, state)
    rep.update(ok=True, seconds=round(time.monotonic() - t0, 1), mode=prof["mode"], profile=prof["profile"], message=prof["message"])
    return rep


def make_chat(state: dict, backend: str, data: Path):
    """The language model behind the assistant. `stand_in` is a labelled stand-in (lifecycle tests); `litert` and `llama` need their runtime on the machine; `none` and `lite` give the base scope without a model."""
    from .llm import Scripted

    mode = state.get("mode", "lite")
    if backend == "auto":
        backend = "none" if mode == "lite" else (state.get("backend") if state.get("backend") not in (None, "auto") else "none")
    if backend == "stand_in":
        import json as _json
        return Scripted(lambda m, s: _json.dumps({"tool": "calendar_day", "date": "heute"})), "Ersatzmodell"
    if backend == "litert":
        pkg = active_package(data)
        files = sorted((data / "store" / pkg).glob("*.litertlm")) if pkg else []
        if not files:
            raise RuntimeError("Kein Modellpaket eingespielt.")
        from .litert_engine import LiteRtEngine

        return LiteRtEngine(str(files[0]), 4, "off", prefix_clone=False, max_num_tokens=0), "Sprachmodell"
    if backend == "llama_url":
        # a model server that is already running on this machine (started by the product start path, runtime_launcher): the profile of the state names the model pack and with it the chat settings
        from . import model_pack
        from .llm import LlamaServer

        url = os.environ.get("VYVY_SERVER_URL") or state.get("server_url")
        prof = next((p for p in operating_profile.load().get("profiles", []) if p["id"] == state.get("profile")), None)
        if not url or prof is None:
            raise RuntimeError("Das Sprachmodell ist nicht gestartet oder das Profil unbekannt.")
        return LlamaServer.for_pack(model_pack.load()[prof["model"]["pack"]], url, timeout=300), "Sprachmodell"
    if backend in ("llama", "none"):
        class NoModel:
            def complete(self, *a, **k):
                raise TimeoutError("kein Sprachmodell")

        return NoModel(), "Grundumfang ohne Sprachmodell"
    raise RuntimeError(f"unbekannte Betriebsart {backend}")


def _gespraech_pfad(data: Path, name: str) -> Path:
    import re

    if not re.fullmatch(r"[\w-]{1,40}", name or ""):
        raise ValueError("Gesprächsname: Buchstaben, Ziffern, - und _, höchstens 40 Zeichen")
    return data / "gespraeche" / f"{name}.json"


TESTDATEN, KEINE_QUELLE = "test", "keine"


def lokales_datum() -> dt.date:
    """Das Datum auf dem Rechner der Person, in der Zeitzone des Rechners (nicht die eines Mandanten und nie ein festes Testdatum)."""
    return dt.datetime.now().astimezone().date()


def quelle_wahl(state: dict, daten: str | None) -> str:
    """Welche Daten das Gespräch sieht: im Produktbetrieb KEINE (keine verbundene Datenquelle, keine erfundenen Termine, E-Mails, Kunden oder Dokumente); die festen Testdaten und das feste Testdatum
    nur, wenn der Aufrufer sie ausdrücklich verlangt (Tests, Messwerkzeuge)."""
    wahl = daten or state.get("datenquelle") or KEINE_QUELLE
    if wahl not in (TESTDATEN, KEINE_QUELLE):
        raise ValueError(f"unbekannte Datenquelle {wahl!r}")
    return wahl


def chat(data: Path, question: str, backend: str | None = None, allgemein: bool | None = None, gespraech: str | None = None, lernen: bool = False, auswahl: str = "", daten: str | None = None) -> dict:
    """One question to the assistant through the shared entry (vyvy_core/dialog.py). Without `allgemein` the product's standard way of core/produktweg.json answers (since 18.12.2026 the general problem
    solver first, after the owner's rule and the measurement there); `allgemein=False` (or VYVY_MODUS=aus) is the established router alone, `True` the solver first. `gespraech` names a conversation kept in the data folder (the earlier turns of that name are read, this one is added): without it
    every call stands alone. `lernen` is the person's consent to the memory (a file in the data folder); without it nothing is remembered. `auswahl` is the text the person marked in the application (contract 1b)."""
    from . import acceptance as acc
    from . import dateien, dialog
    from .auth import Ledger, Policy
    from .router import Assistant

    t0 = time.monotonic()
    state = load_state(data)
    if not state:
        return {"command": "chat", "ok": False, "message": "VYVY ist noch nicht eingerichtet. Bitte zuerst die Einrichtung ausführen."}
    migrate(data)
    try:
        model, label = make_chat(state, backend or state.get("backend", "auto"), data)
    except RuntimeError as e:
        return {"command": "chat", "ok": False, "message": str(e)}
    if quelle_wahl(state, daten) == TESTDATEN:
        d, wer, katalog, heute = acc.fixture(), acc.ANNA, acc.CATALOG, (lambda: acc.TODAY)  # reproduzierbare Testdaten mit festem Testdatum (7.12.2026): nur auf ausdrücklichen Wunsch
    else:
        from .auth import Identity
        from .data import NichtVerbundeneDaten

        d, wer, katalog, heute = NichtVerbundeneDaten(), Identity("person", "lokal", frozenset({"buero"})), {"mails": {}, "docs": {}, "sheets": {}, "projects": {}}, lokales_datum
    a = Assistant(model, d, Policy({k: set(v) for k, v in acc.GRANTS.items()}, d.owner_of), Ledger(), today=heute)
    ordner = data / "dateien"
    a.datei_sink = lambda art, name, inhalt: dateien.erzeuge(art, name, inhalt, ordner)  # a file the person asked for lands in the data folder, nowhere else
    modus = None if allgemein is None else ("zentral" if allgemein else "aus")  # None: the product's standard way (core/produktweg.json, VYVY_MODUS, VYVY_ALLGEMEIN)
    pfad = _gespraech_pfad(data, gespraech) if gespraech else None
    try:
        verlauf = json.loads(pfad.read_text(encoding="utf-8")) if pfad and pfad.is_file() else []
    except (OSError, ValueError):
        verlauf = []
    gedaechtnis = None
    if lernen:
        from .gedaechtnis import Gedaechtnis

        data.mkdir(parents=True, exist_ok=True)
        gedaechtnis = Gedaechtnis(str(data / "gedaechtnis.sqlite3"))
    try:
        ans = dialog.antworte(a, wer, question, katalog, modus=modus, gedaechtnis=gedaechtnis, lernen=lernen, verlauf=verlauf, frist=60.0, auswahl=auswahl)
    finally:
        if hasattr(model, "close"):
            model.close()
    if pfad:
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(verlauf[-16:], ensure_ascii=False), encoding="utf-8")
    if ans.status == "unavailable" and label != "Sprachmodell":
        return {"command": "chat", "ok": False, "status": ans.status, "message": "Diese Frage braucht das Sprachmodell. Auf diesem Rechner läuft es nicht; im Grundumfang beantworte ich feste Auskünfte aus Ihren Daten (zum Beispiel Termine, Aufgaben, Stunden).", "seconds": round(time.monotonic() - t0, 2)}
    if ans.status == "unavailable":
        return {"command": "chat", "ok": False, "status": ans.status, "message": "Das Sprachmodell antwortet gerade nicht. Es wurde nichts ausgeführt. Bitte noch einmal versuchen oder die Selbstdiagnose starten.", "seconds": round(time.monotonic() - t0, 2)}
    notes = []
    if label != "Sprachmodell":
        notes.append(f"Betriebsart: {label}.")
    if not state.get("qualified"):
        notes.append("Entwicklungsstand: nicht freigegeben, bitte Antworten prüfen.")
    return {"command": "chat", "ok": True, "status": ans.status, "text": ans.text, "sources": ans.sources, "notes": notes, "seconds": round(time.monotonic() - t0, 2), "path": ans.trace.get("path", {}).get("taken"),
            "files": [{"name": f["name"], "path": f["pfad"]} for f in (ans.trace.get("dateien") or [])], "general": ans.trace.get("modus") != "aus", "mode": ans.trace.get("modus")}


def diagnose(data: Path) -> dict:
    """Self-diagnosis in sentences: is anything set up, does the store match its manifests (files, sizes, hashes), is the data readable. Changes nothing."""
    rep: dict = {"command": "diagnose", "checks": []}

    def check(name, ok, detail=""):
        rep["checks"].append({"check": name, "ok": ok, "detail": detail})

    state = {}
    try:
        state = load_state(data)
        check("Einrichtung vorhanden und lesbar", bool(state), "" if state else "noch nicht eingerichtet")
    except (OSError, ValueError) as e:
        check("Einrichtung vorhanden und lesbar", False, f"beschädigt: {type(e).__name__}")
    if state:
        check("Datenversion bekannt", int(state.get("schema_version", 1)) <= STATE_VERSION, f"Version {state.get('schema_version', 1)}")
        store = data / "store"
        if store.exists():
            problems = mu.verify_store(store, deep=True)
            check("Modellpakete unverändert (Größe und Prüfsumme)", not problems, "; ".join(problems))
            act = mu.read_active(store)
            check("Aktives Paket vorhanden", (act["active"] is None) or (store / act["active"]).exists(), str(act["active"]))
        check("Profil gewählt", state.get("mode") in ("model", "lite"), str(state.get("profile")))
    rep["ok"] = all(c["ok"] for c in rep["checks"])
    rep["message"] = "Alles in Ordnung." if rep["ok"] else "Es gibt Auffälligkeiten: " + "; ".join(f"{c['check']} ({c['detail']})" for c in rep["checks"] if not c["ok"])
    return rep


def status(data: Path) -> dict:
    s = load_state(data)
    return {"command": "status", "ok": bool(s), "mode": s.get("mode"), "profile": s.get("profile"), "qualified": s.get("qualified"), "active_package": active_package(data) if s else None,
            "schema_version": s.get("schema_version")}


def update(data: Path, package: Path, public_key_file: Path) -> dict:
    """A signed update: verified, installed beside the active package, switched only when it starts healthy (here: the files are intact and the same checks pass); on any failure the active package stays."""
    store = data / "store"
    try:
        got = install_package(data, package, public_key_file, machine_class=load_state(data).get("class_") or "professional-8gb")
    except (mu.UpdateError, OSError, ValueError, KeyError) as e:
        return {"command": "update", "ok": False, "message": f"Das Update wurde abgelehnt, es blieb alles wie es war: {e}", "active_package": active_package(data)}
    new = store / got["installed"]
    res = mu.switch(store, new, stop=lambda x: None, start=lambda x: None, healthy=lambda x: not mu.verify_store(store, deep=True))
    return {"command": "update", "ok": res["ok"], "active_package": res["active"], "previous": res["previous"], "message": "Das Update ist aktiv." if res["ok"] else f"Das Update wurde zurückgenommen: {res['reason']}"}


def rollback(data: Path) -> dict:
    store = data / "store"
    try:
        res = mu.rollback(store, stop=lambda x: None, start=lambda x: None, healthy=lambda x: not mu.verify_store(store, deep=True))
    except mu.UpdateError as e:
        return {"command": "rollback", "ok": False, "message": f"Es gibt keine frühere Fassung: {e}"}
    return {"command": "rollback", "ok": res["ok"], "active_package": res["active"], "message": "Die frühere Fassung ist wieder aktiv." if res["ok"] else res["reason"]}


def uninstall(data: Path, purge_data: bool = False) -> dict:
    """Removes the model store and the logs this module created. The state file and everything the person created stay unless `purge_data` is given; only what this module wrote is ever touched."""
    removed = []
    for name in ("store", "logs"):
        p = data / name
        if p.exists():
            shutil.rmtree(p)
            removed.append(name)
    if purge_data:
        for p in (data / "state.json", *data.glob("state.v*.bak")):
            if p.exists():
                p.unlink()
                removed.append(p.name)
        try:
            data.rmdir()
            removed.append("Ordner")
        except OSError:
            pass
    return {"command": "uninstall", "ok": True, "removed": removed, "kept_data": not purge_data, "message": "VYVY wurde entfernt." + ("" if purge_data else " Ihre Daten und Einstellungen blieben erhalten.")}


def dialogschleife(data: Path, backend: str | None, allgemein: bool | None, gespraech: str, lernen: bool, lies=input, schreibe=print, daten: str | None = None) -> int:
    """The conversation at the terminal: one line per question, the earlier lines stay in the named conversation (the same entry as a single `chat`). An empty line or the end of the input ends it."""
    schreibe("VYVY: Fragen eingeben, eine leere Zeile beendet das Gespräch. Alles läuft auf diesem Rechner.")
    while True:
        try:
            frage = lies("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not frage:
            break
        rep = chat(data, frage, backend, allgemein, gespraech, lernen, daten=daten)
        schreibe(rep.get("text") or rep.get("message") or json.dumps(rep, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vyvy", description="VYVY: einrichten, fragen, prüfen, aktualisieren")
    ap.add_argument("command", choices=["setup", "chat", "status", "diagnose", "update", "rollback", "uninstall"])
    ap.add_argument("arg", nargs="?", help="chat: die Frage; update: der Ordner des Pakets")
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--package", type=Path)
    ap.add_argument("--public-key-file", type=Path)
    ap.add_argument("--backend", default=None, choices=["auto", "litert", "llama", "llama_url", "stand_in", "none"])
    ap.add_argument("--purge-data", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--allgemein", action="store_true", help="chat: der allgemeine Problemlöser antwortet zuerst (Modus zentral)")
    ap.add_argument("--router", action="store_true", help="chat: nur der etablierte Router (Modus aus); ohne beide Schalter gilt der Standardweg aus core/produktweg.json bzw. VYVY_MODUS")
    ap.add_argument("--gespraech", default=None, help="chat: Name eines Gesprächs im Datenordner (frühere Runden werden gelesen, diese wird angefügt)")
    ap.add_argument("--server-url", default=None, help="chat: Adresse des laufenden Modellservers auf diesem Rechner (Start über vyvy_core.runtime_launcher), setzt die Betriebsart llama_url")
    ap.add_argument("--testdaten", action="store_true", help="chat: die festen Testdaten und das feste Testdatum 07.12.2026 statt keiner Datenquelle (nur für Tests und Messungen)")
    ap.add_argument("--lernen", action="store_true", help="chat: Zustimmung zum Gedächtnis (Datei im Datenordner); ohne wird nichts gemerkt")
    a = ap.parse_args(argv)
    data = a.data_dir or default_data_dir()
    if a.command == "setup":
        rep = setup(data, a.package, a.public_key_file, a.backend or "auto")
    elif a.command == "chat" and not a.arg and sys.stdin.isatty() and not a.json:
        if a.server_url:
            os.environ["VYVY_SERVER_URL"] = a.server_url
        return dialogschleife(data, "llama_url" if a.server_url else a.backend, True if a.allgemein else False if a.router else None, a.gespraech or "interaktiv", a.lernen, daten=TESTDATEN if a.testdaten else None)
    elif a.command == "chat":
        if a.server_url:
            os.environ["VYVY_SERVER_URL"] = a.server_url
            a.backend = a.backend or "llama_url"
        rep = chat(data, a.arg or "", a.backend, True if a.allgemein else False if a.router else None, a.gespraech, a.lernen, daten=TESTDATEN if a.testdaten else None)
    elif a.command == "status":
        rep = status(data)
    elif a.command == "diagnose":
        rep = diagnose(data)
    elif a.command == "update":
        rep = update(data, Path(a.arg or ""), a.public_key_file) if a.public_key_file else {"command": "update", "ok": False, "message": "Der Prüfschlüssel fehlt."}
    elif a.command == "rollback":
        rep = rollback(data)
    else:
        rep = uninstall(data, a.purge_data)
    print(json.dumps(rep, ensure_ascii=False, indent=1) if a.json else (rep.get("text") or rep.get("message") or json.dumps(rep, ensure_ascii=False)))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
