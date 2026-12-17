"""Die Weboberfläche des persönlichen Labors: eine schlanke Seite (tools/lab_web/index.html, ohne Framework) auf dem vorhandenen Labor-Backend.

Die Seite spricht nur diese kleine JSON-Schnittstelle; alles Fachliche bleibt im Labor (Lab.ask, Dateien, Gespräche, Gedächtnis, Websuche, Bewertung). Gradio bleibt als Diagnosebereich unter /diagnose.
Privat wie bisher: nur an 127.0.0.1 gebunden (der Weg hinein ist die angemeldete Portweiterleitung des Codespaces), keine Analyse, keine Fremdquellen, Uploads bis 25 MB, nur im Arbeitsspeicher.
Experimentelle Entwicklungsumgebung, nicht der Releaseumfang (A11).
"""

from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from cloud_lab import WHO, Lab

STATIC = Path(__file__).resolve().parent / "lab_web"
MAX_UPLOAD = 25 * 2**20
CLASSES = {"edge": "Edge", "professional": "Professional"}


def _sessions(lab: Lab) -> list[dict]:
    out = [{"id": sid, "title": s.get("title") or "Neues Gespräch", "updated": s.get("updated", 0), "messages": len(s.get("messages", []))} for sid, s in lab.sessions.items()]
    return sorted(out, key=lambda x: -x["updated"])


def _state(lab: Lab) -> dict:
    b = lab.backend
    return {"model": b.klass if b is not None else "edge", "models": CLASSES, "model_switchable": b is not None, "web": lab.web_search, "memory": lab.lernen, "current": lab.current,
            "sessions": _sessions(lab), "sources": {"Kalender": lab.demo, "Aufgaben": lab.demo, "E-Mail": lab.demo, "Websuche": lab.web_search}, "busy": bool(getattr(lab, "_web_busy", False)),
            "start": lab.erste_angaben_aktuell() or None}


def create_app(lab: Lab) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    lock = threading.Lock()
    results: dict[str, dict] = {}  # message id -> the lab's measured result (for feedback)
    pending: dict[str, list[dict]] = {}  # session id -> uploaded but not yet sent attachments

    def session(sid: str) -> dict:
        if sid not in lab.sessions:
            raise HTTPException(404, "Gespräch nicht gefunden")
        return lab.sessions[sid]

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/vyvy-avatar.js")
    def avatar():  # the one component of the figure (tools/lab_web/vyvy-avatar.js); no cache, so that a restart shows the change
        return FileResponse(STATIC / "vyvy-avatar.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/avatar-demo")
    def avatar_demo():  # the gallery of all states for the visual check (no data, no network)
        return FileResponse(STATIC / "avatar-demo.html", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest")
    def manifest():
        return JSONResponse({"name": "Vyvy AI", "short_name": "Vyvy", "start_url": "/", "scope": "/", "display": "standalone", "background_color": "#F4F1EA", "theme_color": "#1B4965", "lang": "de",
                             "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"}, {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                                       {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}, {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}],
                             "shortcuts": [{"name": "Neues Gespräch", "url": "/?neu=1", "icons": [{"src": "/icon-192.png", "sizes": "192x192"}]},
                                           {"name": "Mit Websuche fragen", "url": "/?neu=1&web=1", "icons": [{"src": "/icon-192.png", "sizes": "192x192"}]}],
                             "share_target": {"action": "/", "method": "GET", "params": {"title": "q", "text": "text", "url": "url"}}}, media_type="application/manifest+json")

    @app.get("/icon.svg")
    def icon():
        return FileResponse(STATIC / "icon.svg", media_type="image/svg+xml")

    @app.get("/icon-{size}.png")
    def icon_png(size: int):
        if size not in (180, 192, 512):
            raise HTTPException(404, "Nicht gefunden")
        return FileResponse(STATIC / f"icon-{size}.png", media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.get("/api/state")
    def state():
        return _state(lab)

    @app.get("/api/start")
    def kennenlernen():  # what the getting-to-know shows: the answers that hold, what need not be asked (the lab has no host: nothing), and the choices
        from vyvy_core import startkontext as SK

        return {"angaben": lab.erste_angaben_aktuell(), "bekannt": SK.bekannt(None), "gebiete": SK.GEBIETE, "bereiche": SK.BEREICHE, "speichern": lab.lernen}

    @app.post("/api/start")
    async def erster_start(req: Request):
        body = await req.json()
        return lab.set_erste_angaben(body if isinstance(body, dict) else {}, speichern=lab.lernen)

    @app.delete("/api/start")
    def kennenlernen_loeschen():  # the answers deleted: for this session and, when stored, in the memory
        return lab.set_erste_angaben({}, speichern=lab.lernen)

    @app.post("/api/settings")
    async def settings(req: Request):
        body = await req.json()
        if "model" in body and lab.backend is not None and body["model"] in CLASSES:
            lab.backend.select(body["model"])
        if "web" in body:
            neu = bool(body["web"]) != lab.web_search
            lab.set_web(bool(body["web"]))
            if neu and lab.backend is not None and not getattr(lab, "_web_busy", False):
                threading.Thread(target=lab.vorwaermen, daemon=True).start()  # the tool list changed: the server reads the new end of the instructions now, not at the next question
        if "memory" in body:
            lab.set_lernen(bool(body["memory"]))
        return _state(lab)

    @app.get("/api/sessions/{sid}")
    def get_session(sid: str):
        s = session(sid)
        lab.current = sid
        return {"id": sid, "title": s.get("title"), "messages": s.get("messages", [])}

    @app.post("/api/sessions")
    def new_session():
        sid = lab.new_session()
        lab.sessions[sid]["updated"] = time.time()
        return {"id": sid, **_state(lab)}

    @app.patch("/api/sessions/{sid}")
    async def rename(sid: str, req: Request):
        title = str((await req.json()).get("title") or "").strip()[:80]
        if title:
            session(sid)["title"] = title
        return _state(lab)

    @app.delete("/api/sessions/{sid}")
    def delete_session(sid: str):
        session(sid)
        del lab.sessions[sid]
        if not lab.sessions:
            lab.new_session()
        if lab.current not in lab.sessions:
            lab.current = next(iter(lab.sessions))
        return _state(lab)

    @app.delete("/api/sessions/{sid}/messages/{mid}")
    def delete_message(sid: str, mid: str):
        s = session(sid)
        s["messages"] = [m for m in s.get("messages", []) if m.get("id") != mid]
        results.pop(mid, None)
        return {"ok": True}

    @app.post("/api/upload/{sid}")
    async def upload(sid: str, file: UploadFile = File(...)):
        session(sid)
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Datei größer als 25 MB")
        info = lab.add_file(file.filename or "datei", data, sid=sid)
        entry = {"name": info.get("name"), "kind": info.get("kind"), "status": info.get("status")}
        pending.setdefault(sid, []).append(entry)
        return entry

    @app.get("/api/dateien/{sid}/{name}")
    def datei(sid: str, name: str):
        """A file the person asked for, by its plain name from this conversation's folder; always as a download, never shown by the browser."""
        p = lab.datei_pfad(sid, name)
        if p is None:
            raise HTTPException(404, "Datei nicht gefunden")
        return FileResponse(p, filename=p.name, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    @app.post("/api/stop")
    def stop():
        lab.cancel()
        return {"ok": True}

    @app.post("/api/feedback")
    async def feedback(req: Request):
        body = await req.json()
        r = results.get(str(body.get("id")))
        if r is None:
            raise HTTPException(404, "Zu dieser Antwort gibt es keine Messung")
        lab.rate(r, ["Gut"] if body.get("good") else ["Fehlerhaft"], "", str(body.get("note") or "")[:300])
        return {"ok": True}

    @app.get("/api/memory")
    def memory():
        return lab.gedaechtnis.liste(WHO)

    @app.delete("/api/memory")
    def forget():
        return {"geloescht": lab.gedaechtnis.vergiss(WHO)}

    @app.delete("/api/all")
    def wipe():
        lab.reset()
        results.clear()
        pending.clear()
        return _state(lab)

    @app.post("/api/chat/{sid}")
    async def chat(sid: str, req: Request):
        body = await req.json()
        text = str(body.get("text") or "").strip()
        s = session(sid)
        if not text and not pending.get(sid):
            raise HTTPException(400, "Leere Nachricht")
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Es läuft bereits eine Antwort")
        lab.current = sid
        attachments = pending.pop(sid, [])
        uid, aid = uuid.uuid4().hex[:12], uuid.uuid4().hex[:12]
        if body.get("regenerate"):
            s["messages"] = s.get("messages", [])[:-1] if s.get("messages") and s["messages"][-1]["role"] == "assistant" else s.get("messages", [])
        else:
            s.setdefault("messages", []).append({"id": uid, "role": "user", "content": text, "attachments": attachments})
        if s.get("title") in (None, "Neues Gespräch") and text:
            s["title"] = text[:48]
        s["updated"] = time.time()
        q: queue.Queue = queue.Queue()
        lab._web_busy = True

        def work():
            try:
                question = text or "Bitte werte die angehängten Dateien aus."
                r = lab.ask("A", question, on_token=lambda t: q.put({"type": "token", "text": t}), on_step=lambda st: q.put({"type": "step", **st}))
                results[aid] = r
                msg = {"id": aid, "role": "assistant", "content": r.get("answer", ""), "status": r.get("status"), "seconds": r.get("seconds"), "sources": (r.get("quellen") or [])[:6], "dateien": [{"name": d["name"], "groesse": d["groesse"]} for d in (r.get("dateien") or [])], "belege": (r.get("belege") or [])[:8],
                       "debug": {"werkzeug": r.get("werkzeug"), "kern": r.get("kern") or None, "tokens": r.get("tokens"), "speicher_mb": r.get("memory_pss_mb_peak")}}  # for the diagnosis only, never rendered
                s["messages"].append(msg)
                q.put({"type": "done", "message": msg})
            except Exception as e:  # noqa: BLE001 - shown to the person, never silent
                q.put({"type": "error", "text": f"{type(e).__name__}: {str(e)[:200]}"})
            finally:
                lab._web_busy = False
                lock.release()
                q.put(None)

        threading.Thread(target=work, daemon=True).start()

        def stream():
            yield json.dumps({"type": "start", "user": {"id": uid, "attachments": attachments}, "id": aid}) + "\n"
            t0 = time.monotonic()
            while True:
                try:
                    ev = q.get(timeout=5)
                except queue.Empty:
                    yield json.dumps({"type": "alive", "seconds": round(time.monotonic() - t0)}) + "\n"  # keeps the connection open while the model works; the page shows the real elapsed time
                    continue
                if ev is None:
                    break
                yield json.dumps(ev, ensure_ascii=False) + "\n"

        return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    return app


def launch(lab: Lab, port: int, block: bool = True):
    """The page at /, the Gradio diagnosis at /diagnose; private (127.0.0.1), uploads in a private temporary folder that is removed at the end."""
    import shutil

    import gradio as gr
    import uvicorn

    import cloud_lab_ui

    private = tempfile.mkdtemp(prefix="vyvy-lab-")
    os.chmod(private, 0o700)
    os.environ.update({"GRADIO_TEMP_DIR": private, "GRADIO_ANALYTICS_ENABLED": "False"})
    app = gr.mount_gradio_app(create_app(lab), cloud_lab_ui.build_ui(lab).queue(), path="/diagnose")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    if lab.backend is not None:
        threading.Thread(target=lambda: print(f"Vorgewärmt in {lab.vorwaermen()} s", flush=True), daemon=True).start()  # model and the core's instructions ready before the first question
    if not block:
        th = threading.Thread(target=server.run, daemon=True)
        th.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        return server, private
    try:
        server.run()
    finally:
        shutil.rmtree(private, ignore_errors=True)
