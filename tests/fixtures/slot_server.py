"""Stand-in for a llama-server with several slots, served over a real socket (threads), for the isolation tests of the SlotBroker.

It models what matters for isolation, nothing of the language model:
  - every slot keeps the text of its last prompt (the prompt state); `cache_n` is the length of the prefix that a request shares with the slot's state, 0 when `cache_prompt` is false;
  - `id_slot` pins a request to a slot; without it the server takes the first idle slot;
  - `leak=True` reproduces llama.cpp #27148: a request WITHOUT `id_slot` and with `cache_prompt` gets the state of ANOTHER slot restored into its context;
  - the "model" answers a request for code words (KANARI-...) with the code words found in its context (its prompt plus a restored foreign state), else with "OK" or "keines";
  - a request that contains LANG runs for `lang_s` seconds; an erase of a slot that is running a request breaks that request (HTTP 500), as an erase must never be used on a busy slot;
  - `no_erase=True` answers every erase with 501 (a server without `--slot-save-path`).
"""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CANARY = re.compile(r"KANARI-[A-Za-z0-9]+")


class SlotServer:
    def __init__(self, slots: int = 2, leak: bool = False, no_erase: bool = False, lang_s: float = 0.6, token_s: float = 0.0, stream_words: bool = False, port: int = 0) -> None:
        self.n, self.leak, self.no_erase, self.lang_s, self.token_s, self.stream_words = slots, leak, no_erase, lang_s, token_s, stream_words
        self.state = {i: "" for i in range(slots)}
        self.running: dict[int, dict] = {}
        self.erased: list[int] = []
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silent
                pass

            def _send(self, code: int, doc) -> None:
                raw = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/health":
                    return self._send(200, {"status": "ok"})
                if self.path == "/slots":
                    return self._send(200, [{"id": i} for i in range(outer.n)])
                self._send(404, {})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                m = re.fullmatch(r"/slots/(\d+)\?action=erase", self.path)
                if m:
                    return self._erase(int(m.group(1)))
                if self.path == "/v1/chat/completions":
                    return self._chat(body)
                self._send(404, {})

            def _erase(self, slot: int) -> None:
                if outer.no_erase:
                    return self._send(501, {"error": "slot actions disabled"})
                with outer.lock:
                    outer.erased.append(slot)
                    if slot in outer.running:
                        outer.running[slot]["broken"] = True
                    outer.state[slot] = ""
                self._send(200, {"id_slot": slot, "n_erased": 1})

            def _chat(self, body: dict) -> None:
                prompt = "\n".join(str(m.get("content", "")) for m in body["messages"])
                use_cache = bool(body.get("cache_prompt"))
                with outer.lock:
                    slot = body.get("id_slot")
                    if slot is None:
                        slot = next((i for i in range(outer.n) if i not in outer.running), 0)
                    foreign = ""
                    if outer.leak and use_cache and body.get("id_slot") is None:
                        foreign = " ".join(s for s in outer.state.values() if s)  # #27148: a finished conversation of any slot is restored into this request (nothing pins it to its own)
                    own = outer.state[slot]
                    cache_n = 0
                    if use_cache:
                        while cache_n < min(len(own), len(prompt)) and own[cache_n] == prompt[cache_n]:
                            cache_n += 1
                    job = {"broken": False}
                    outer.running[slot] = job
                    outer.requests.append({"slot": body.get("id_slot"), "cache_prompt": use_cache, "ran_in": slot, "cache_n": cache_n})
                if "LANG" in prompt:
                    time.sleep(outer.lang_s)
                context = prompt + " " + foreign
                words = [c for c in CANARY.findall(context)]
                last = body["messages"][-1]["content"] if body["messages"] else ""
                if "Nenne" in last:
                    answer = ("Codewörter: " + ", ".join(sorted(set(CANARY.findall(context))))) if words else "keines"
                else:
                    answer = "OK"
                with outer.lock:
                    outer.running.pop(slot, None)
                    if not job["broken"]:
                        outer.state[slot] = prompt
                if job["broken"]:
                    return self._send(500, {"error": "slot erased while running"})
                if body.get("stream"):  # server-sent events like llama-server: one piece per word, then usage and timings, then [DONE]
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    pieces = (answer.split(" ") * 8)[: int(body.get("max_tokens", 16))] if outer.stream_words else answer.split(" ")
                    for i, w in enumerate(pieces):
                        time.sleep(outer.token_s)
                        self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": ("" if i == 0 else " ") + w}}]}) + "\n\n").encode())
                        self.wfile.flush()
                    self.wfile.write(("data: " + json.dumps({"choices": [], "usage": {"completion_tokens": len(pieces), "prompt_tokens": len(prompt)}, "timings": {"cache_n": cache_n, "prompt_n": len(prompt) - cache_n, "predicted_n": len(pieces)}}) + "\n\n").encode())
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                self._send(200, {"choices": [{"message": {"content": answer}, "finish_reason": "stop"}], "usage": {"completion_tokens": 3, "prompt_tokens": len(prompt)},
                                 "timings": {"cache_n": cache_n, "prompt_n": len(prompt) - cache_n, "predicted_n": 3}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "SlotServer":
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
