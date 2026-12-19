"""Stand-in for the `llama-server` program in the tests of tools/gpu_messtag.py: takes the real server's flags (-m, -c, -np, --port, ...), serves the slot stand-in on that port and ends on SIGTERM."""

import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from slot_server import SlotServer  # noqa: E402

args = sys.argv[1:]
if "--version" in args:
    print("version: attrappe (slot_server_cli)", file=sys.stderr)
    sys.exit(0)


def flag(name: str, default: str) -> str:
    return args[args.index(name) + 1] if name in args else default


np_, port = int(flag("-np", "1")), int(flag("--port", "8080"))
signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
with SlotServer(np_, port=port, stream_words=True, lang_s=1.5):
    print("seen flags:", " ".join(args), flush=True)
    while True:
        time.sleep(0.2)
