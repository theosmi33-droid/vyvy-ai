"""tools/real_chat_check.py: the memory breakdown reads /proc/<pid>/smaps and sorts the proportional memory by what it belongs to."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import real_chat_check as R  # noqa: E402

SMAPS = """\
55d0c0000000-55d0c0100000 r--p 00000000 08:01 1234 /usr/bin/llama-server
Size: 1024 kB
Rss: 1024 kB
Pss: 1024 kB
7f0000000000-7f0100000000 r--s 00000000 08:01 99 /home/runner/work/model-dl/q40-ple-q3.gguf
Size: 4194304 kB
Rss: 2097152 kB
Pss: 2097152 kB
55d0c1000000-55d0c2000000 rw-p 00000000 00:00 0 [heap]
Pss: 10240 kB
7f1000000000-7f1000400000 rw-p 00000000 00:00 0
Pss: 4096 kB
"""


def test_the_pss_is_sorted_by_what_it_belongs_to():
    out = R.parse_smaps(SMAPS)
    assert out == {"model_file": 2048.0, "heap": 10.0, "anonymous": 4.0, "libraries_and_other_files": 1.0, "total": 2063.0}


def test_a_system_without_smaps_gives_none():
    assert R.memory_breakdown_mb(None) is None and R.memory_breakdown_mb(2**31 - 1) is None
