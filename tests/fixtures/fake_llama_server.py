"""A stand-in for llama-server in the fault tests: a real process that answers /health the way the real one does, or fails in a chosen way.

    python fake_llama_server.py --port N --mode ok|crash|load-fail|hang|hang-once|never-ready [--after S] [--marker FILE] [--hog-mb N]

ok           healthy at once
crash        healthy, exits with code 139 after --after seconds (a segmentation fault)
load-fail    exits with code 1 at once (model file broken, not enough memory to load)
hang         accepts the connection and never answers (a deadlocked server)
hang-once    hangs when the marker file does not exist yet (creates it), healthy on the next start
never-ready  answers 503 for ever (the model never finishes loading)
--hog-mb     touches that many megabytes (a memory hungry process)
"""

import argparse
import http.server
import os
import sys
import socketserver
import threading
import time

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--mode", default=os.environ.get("FAKE_MODE", "ok"))
ap.add_argument("--after", type=float, default=1.0)
ap.add_argument("--marker", default="")
ap.add_argument("--hog-mb", type=int, default=0)
ap.add_argument("--slot-save-path", default="")
a, _unknown = ap.parse_known_args()  # the real server's own flags (-m, -c, -t, --jinja ...) are accepted and ignored

mode = a.mode
if a.slot_save_path and not os.path.isdir(a.slot_save_path):  # like the real server (measured on the CI runner: exit code 1)
    print(f'error while handling argument "--slot-save-path": not a directory: {a.slot_save_path}', file=sys.stderr)
    sys.exit(1)
if mode == "hang-once":
    if a.marker and not os.path.exists(a.marker):
        open(a.marker, "w").write("hung once")
        mode = "hang"
    else:
        mode = "ok"
if mode == "load-fail":
    sys.exit(1)
ballast = bytearray(a.hog_mb * 1024 * 1024) if a.hog_mb else None
if ballast:
    for i in range(0, len(ballast), 4096):
        ballast[i] = 1


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if mode == "hang":
            time.sleep(3600)
        code = 503 if mode == "never-ready" else 200
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}' if code == 200 else b'{"status":"loading"}')

    def do_POST(self):  # a chat request: answered as FAKE_CHAT says (ok = a short text, leer = empty content, fehler = HTTP 500); the server's own log line of a processed task is written like the real one
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        how = os.environ.get("FAKE_CHAT", "ok")
        print("0.00.001.000 I slot launch_slot_: id  0 | task 1 | processing task", file=sys.stderr, flush=True)
        if how == "fehler":
            self.send_response(500)
            self.end_headers()
            return
        body = ('{"choices":[{"message":{"content":%s},"finish_reason":"stop"}],"usage":{"completion_tokens":3,"prompt_tokens":5},"timings":{"prompt_n":5,"prompt_per_second":120.5,"predicted_n":3,"predicted_per_second":14.2}}' % ('""' if how == "leer" else '"Paris."')).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


if mode == "crash":
    threading.Timer(a.after, lambda: os._exit(139)).start()
class _Server(http.server.ThreadingHTTPServer):
    def server_bind(self):  # without the reverse name lookup of HTTPServer.server_bind (socket.getfqdn): on a host without a working resolver it blocks for seconds and the server is not ready in time
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.socket.getsockname()[1]


srv = _Server(("127.0.0.1", a.port), H)
srv.daemon_threads = True
srv.serve_forever()
