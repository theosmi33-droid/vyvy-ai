"""Speech to text behind one interface; the first backend drives a whisper.cpp command-line build (MIT) as a separate program.

`transcribe_to_document` turns a transcript into a document of schema 1: one `transcript_segment` block per segment with its time range as the source, so a statement
about what was said can cite the second it was said. The recogniser runs through the isolation layer (no network, limited memory and time); whisper.cpp is a program,
not a library linked into Vyvy. No model is bundled and none has been run here: the interface and the harness are built and tested with a stand-in program.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from vsae.documents import schema as sc


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    language: str
    segments: list[Segment]
    seconds_processing: float | None = None


class Transcriber(Protocol):
    name: str

    def transcribe(self, audio: Path, language: str = "de") -> Transcript: ...


def parse_whisper_json(data: dict) -> list[Segment]:
    """The `-oj` output of whisper.cpp: transcription[].offsets in milliseconds and text."""
    out = []
    for item in data.get("transcription", []):
        offsets = item.get("offsets") or {}
        text = str(item.get("text", "")).strip()
        if text:
            out.append(Segment(float(offsets.get("from", 0)) / 1000.0, float(offsets.get("to", 0)) / 1000.0, text))
    return out


class WhisperCppCli:
    name = "whisper.cpp"

    def __init__(self, binary: Path, model: Path, threads: int = 4, timeout: float = 600.0) -> None:
        self.binary, self.model, self.threads, self.timeout = Path(binary), Path(model), threads, timeout

    def transcribe(self, audio: Path, language: str = "de") -> Transcript:
        import time

        if not self.binary.exists() or not self.model.exists():
            raise FileNotFoundError("the whisper.cpp program or its model file is missing")
        with tempfile.TemporaryDirectory(prefix="vyvy-asr-") as tmp:
            prefix = Path(tmp) / "out"
            started = time.perf_counter()
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
            if sys.platform == "win32":
                env["SystemRoot"] = os.environ.get("SystemRoot", r"C:\Windows")  # ohne sie starten Programme dort nicht zuverlässig
            run = subprocess.run([str(self.binary), "-m", str(self.model), "-f", str(audio), "-l", language, "-t", str(self.threads), "-oj", "-of", str(prefix)],
                                 capture_output=True, timeout=self.timeout, env=env, check=False)
            elapsed = time.perf_counter() - started
            result = prefix.with_suffix(".json")
            if run.returncode != 0 or not result.exists():
                raise RuntimeError(f"whisper.cpp failed (exit {run.returncode}): {run.stderr.decode('utf-8', 'replace')[-300:]}")
            data = json.loads(result.read_text(encoding="utf-8"))
        return Transcript(language=str((data.get("result") or {}).get("language", language)), segments=parse_whisper_json(data), seconds_processing=round(elapsed, 3))


def transcribe_to_document(transcriber: Transcriber, audio: Path, locale: str = "de-DE") -> dict:
    t = transcriber.transcribe(audio, language="de")
    doc_id = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in audio.stem)[:60] or "audio"
    blocks = [sc.block(f"t{i}", "transcript_segment", sc.source(doc_id, time=(s.start, max(s.end, s.start))), text=s.text) for i, s in enumerate(t.segments, start=1)]
    doc = sc.document(doc_id, media_type="audio/x-transcript", locale=locale, blocks=blocks, title=audio.name)
    doc["asr"] = {"backend": transcriber.name, "language": t.language, "seconds_processing": t.seconds_processing}
    errors = sc.validate(doc)
    if errors:
        raise RuntimeError("transcript produced an invalid document: " + "; ".join(errors[:3]))
    return doc
