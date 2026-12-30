"""The pairing tool of E-127: order A B B A, cold and warm per engine, every value kept, a difference only without overlap."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import engine_pair as E  # noqa: E402
from tests.ersatzprogramm import ersatzprogramm  # noqa: E402

CHILD = """
import json, os, sys, time
open(sys.argv[1], "w").write(str(os.getpid()))
turn = {"ttft_s": 0.5, "total_s": 2.0, "completion_tokens": 30, "decode_tok_s": %s, "text": "ok"}
print(json.dumps({"engine": "%s", "start_s": 1.0, "stop_s": 0.2, "ready": True, "turns": [turn, turn]}))
"""


def _child(tmp_path, name, rate):
    p = tmp_path / f"{name}.py"
    p.write_text(CHILD % (rate, name))
    return f'{name}:{Path(sys.executable).as_posix()} {p.as_posix()} {{pidfile}}'  # die Befehlszeile wird wie in der Shell zerlegt


def test_stats_keep_every_value_and_distinct_needs_separated_ranges():
    s = E.stats([10.0, 12.0, 11.0])
    assert s["median"] == 11.0 and s["min"] == 10.0 and s["max"] == 12.0 and s["values"] == [10.0, 12.0, 11.0]
    assert E.distinct(E.stats([10, 11]), E.stats([20, 21])) == "second higher"
    assert E.distinct(E.stats([10, 15]), E.stats([14, 21])) == "overlap"
    assert E.distinct({}, E.stats([1])) == "no data"


def test_the_order_is_a_b_b_a_per_round_and_each_engine_is_measured_cold_and_warm(tmp_path):
    out = tmp_path / "pair.json"
    rc = E.main(["--run", _child(tmp_path, "slow", 10.0), "--run", _child(tmp_path, "fast", 20.0), "--reps", "2", "--out", str(out)])
    rep = json.loads(out.read_text())
    assert rc == 0 and rep["order"] == ["slow", "fast", "fast", "slow"] * 2
    for n in ("slow", "fast"):
        assert rep["summary"][n]["cold"]["ok"] == 4 and rep["summary"][n]["warm"]["ok"] == 4
        assert len(rep["summary"][n]["warm"]["per_turn"]) == 2
    assert rep["comparison"]["decode_turn1_warm"] == "second higher"


def test_a_failing_child_is_counted_not_hidden(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import sys; sys.exit(3)")
    r = E.one_run(f"{Path(sys.executable).as_posix()} {bad.as_posix()}", cold=False, pidfile=tmp_path / "p.txt", cache_dirs=[])
    assert r["exit_code"] == 3 and r["result"] == {}
    s = E.summarize([r])
    assert s["ok"] == 0 and s["exit_codes"] == [3]


@pytest.mark.skipif(not Path("/proc/self/smaps_rollup").exists(), reason="Linux only")
def test_memory_comes_from_the_kernel_as_pss_rss_anon_and_file():
    import os

    m = E.sample_memory(os.getpid())
    assert m["pss_mb"] > 0 and m["rss_mb"] >= m["pss_mb"] * 0.5 and "pss_anon_mb" in m and "pss_file_mb" in m
    assert E.sample_memory(2**22 + 1) == {}


FAKE_SERVER = """import http.server, json, os, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
assert os.path.isdir("slots"), "slot directory missing"
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{{}}")
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for w in ("Guten", " Tag", " Frau", " Muster"):
            self.wfile.write(("data: " + json.dumps({{"choices": [{{"delta": {{"content": w}}}}]}}) + "\\n\\n").encode()); self.wfile.flush()
        self.wfile.write(("data: " + json.dumps({{"choices": [], "usage": {{"completion_tokens": 4, "prompt_tokens": 9}}}}) + "\\n\\n").encode())
        self.wfile.write(b"data: [DONE]\\n\\n")
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def test_the_llama_side_starts_the_server_with_its_slot_directory_and_reads_the_stream(tmp_path, capsys):
    srv = tmp_path / "fake-server"
    ersatzprogramm(srv, FAKE_SERVER.format())
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import engine_pair_run as R

    rc = R.main(["--engine", "llama", "--server", str(srv), "--model", str(tmp_path / "m.gguf"), "--profile", "edge-4gb/main/gemma-4-e2b-q40-ple-q3", "--load-mode", "none", "--pidfile", str(tmp_path / "pid.txt")])
    res = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rc == 0 and res["ready"] is True and len(res["turns"]) == 4
    assert res["turns"][0]["text"] == "Guten Tag Frau Muster" and res["turns"][0]["completion_tokens"] == 4 and "-lm" in res["argv_flags"]
    assert res["stop_s"] >= 0 and (tmp_path / "pid.txt").read_text().strip().isdigit()


def test_a_memory_limit_wraps_the_command_in_a_scope_without_swap_and_zero_means_none():
    assert E.wrap_limit("python x.py", 0) == "python x.py"
    w = E.wrap_limit("python x.py", 3600)
    assert w.startswith("systemd-run --scope") and "MemoryMax=3600M" in w and "MemorySwapMax=0" in w and w.endswith("python x.py")


def test_text_agreement_counts_exact_matches_and_the_common_prefix():
    import text_agreement as T

    r = T.agreement([["Guten Tag", "abc"]], [["Guten Tag", "abd"]])
    assert r["pairs"] == 2 and r["exact"] == 1 and r["rows"][1]["prefix_chars"] == 2
    assert T.common_prefix("", "x") == 0


def test_the_difference_map_of_two_files_names_the_differing_blocks(tmp_path):
    import litert_export as X

    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(b"A" * 3000 + b"X" * 10 + b"A" * 3000)
    b.write_bytes(b"A" * 3000 + b"Y" * 10 + b"A" * 3000)
    r = X.diff_blocks(a, b, block=1024)
    assert r["blocks_differing"] == 1 and r["bytes_differing"] == 10 and r["first_offset"] == 2048 == r["last_offset"]
    assert X.diff_blocks(a, a, block=1024)["blocks_differing"] == 0
