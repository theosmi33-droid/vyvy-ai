"""Safe path from an office audio file to text: sniff, convert in an isolated process to a canonical WAV, gate, recognise in a second isolated process.

Why isolation (whisper.cpp issue 4229, reproduced on 07.12.2026 for the pinned revision with an RF64 header): decoders are written in memory-unsafe languages and the input is untrusted.
The filter in `audio_guard` is an additional barrier, not a substitute for fixing the decoder, so every step that touches untrusted bytes runs in its own process with hard limits:
address space, CPU time, output size, wall-clock timeout, no inherited environment, a scratch directory that is deleted afterwards, no standard input, and (ffmpeg) a protocol whitelist
that allows only the local file (no network, no playlist or concat tricks). Whatever comes out is checked again (`audio_guard.check_wav` and `sounds_like_something`) before the recogniser sees it.
On Windows the recogniser runs in a job object (memory limit, the whole process tree ends with it) with a wall-clock timeout and a clean environment; there is no limit for output size there, so no
converter is started (only canonical WAV is accepted).

Formats: WAV (any parameters, converted), MP3, FLAC, Ogg (Vorbis/Opus), M4A/MP4 audio. Everything else is refused with a reason. No diarisation, no server mode, no VAD state shared between
files: one process per file.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import audio_split, win_job
from .audio_guard import cut_repetition_loop, check_wav, sounds_like_something
from .inputs import detect

try:
    import resource
except ImportError:  # Windows: ohne diese Grenzen wird kein Umwandler gestartet (to_canonical_wav)
    resource = None

ALLOWED_KINDS = {"wav", "mp3", "flac", "ogg", "m4a", "mp4"}
MAX_INPUT_BYTES = 200_000_000


@dataclass(frozen=True)
class Limits:
    memory_bytes: int = 1_500_000_000  # address space of the child
    cpu_seconds: int = 600
    wall_seconds: int = 900
    output_bytes: int = 1_200_000_000  # largest file the child may write (4 h of 16 kHz mono PCM16 is 460 MB)
    max_audio_seconds: int = 4 * 3600


@dataclass
class AudioResult:
    ok: bool
    text: str = ""
    reason: str = ""
    steps: list[str] = field(default_factory=list)
    wav: bytes = b""


def _limit_fn(limits: Limits):
    def apply() -> None:
        resource.setrlimit(resource.RLIMIT_CPU, (limits.cpu_seconds, limits.cpu_seconds))
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits.output_bytes, limits.output_bytes))
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limits.memory_bytes, limits.memory_bytes))
        except (ValueError, OSError):
            pass  # some systems (macOS) do not enforce an address-space limit; the Linux target does
        os.setsid()

    return apply


def run_isolated(cmd: list[str], limits: Limits, cwd: str) -> subprocess.CompletedProcess:
    """A child with hard limits, an empty environment and no stdin. Raises subprocess.TimeoutExpired when the wall clock runs out (the whole process group is killed)."""
    if resource is None:
        return _run_windows(cmd, limits, cwd)
    return subprocess.run(cmd, cwd=cwd, env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "LC_ALL": "C"}, stdin=subprocess.DEVNULL, capture_output=True, timeout=limits.wall_seconds,
                          preexec_fn=_limit_fn(limits), check=False)


def _run_windows(cmd: list[str], limits: Limits, cwd: str) -> subprocess.CompletedProcess:
    """Windows: the child starts suspended, is put into a job object and only then runs. Without the job it never runs (OSError)."""
    import ctypes

    system = os.environ.get("SystemRoot", r"C:\Windows")
    with subprocess.Popen(cmd, cwd=cwd, env={"SystemRoot": system, "PATH": system + r"\System32", "LC_ALL": "C"}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=0x4 | subprocess.CREATE_NO_WINDOW) as p:  # 0x4 = CREATE_SUSPENDED
        job = win_job.confine(p.pid, limits.memory_bytes // 1_000_000)
        try:
            if not job["applied"] or ctypes.WinDLL("ntdll").NtResumeProcess(ctypes.c_void_p(int(p._handle))) != 0:
                raise OSError("Der Kindprozess ließ sich nicht begrenzt starten: " + job["reason"])
            out, err = p.communicate(timeout=limits.wall_seconds)
        finally:
            if job["job"]:
                job["job"].close()  # ends whatever is still running
            if p.poll() is None:
                p.kill()
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def ffmpeg_command(ffmpeg: str, src: str, dst: str, limits: Limits) -> list[str]:
    return [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file", "-i", src, "-vn", "-sn", "-dn", "-map_metadata", "-1", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", "-t", str(limits.max_audio_seconds), "-f", "wav", "-y", dst]


def to_canonical_wav(data: bytes, name: str, *, ffmpeg: str = "ffmpeg", limits: Limits = Limits()) -> AudioResult:
    kind, _ = detect(data, name)
    if kind not in ALLOWED_KINDS:
        return AudioResult(False, reason=f"Format „{kind}“ wird für Audio nicht angenommen")
    if len(data) > MAX_INPUT_BYTES:
        return AudioResult(False, reason="Datei zu groß für die Audioverarbeitung")
    if kind == "wav":  # a plain WAV with sane parameters needs no decoder at all; the header gate is enough, anything else (float, 24 bit, 48 kHz, stereo) goes through the converter
        v = check_wav(data)
        if v.ok and v.sample_rate == 16000 and v.channels == 1:
            return _checked(data, ["wav direct (header gate passed)"])
    if resource is None:
        if shutil.which(ffmpeg) is None:
            return AudioResult(False, reason="Umwandler nicht installiert (ffmpeg)", steps=["ffmpeg missing"])
        return AudioResult(False, reason="Umwandlung dieses Formats ist unter Windows noch nicht eingerichtet; nur WAV mit 16 kHz mono wird angenommen", steps=["no limits on this system"])
    with tempfile.TemporaryDirectory(prefix="vyvy-audio-") as d:
        src, dst = str(Path(d) / "in.bin"), str(Path(d) / "out.wav")
        Path(src).write_bytes(data)
        try:
            p = run_isolated(ffmpeg_command(ffmpeg, src, dst, limits), limits, d)
        except subprocess.TimeoutExpired:
            return AudioResult(False, reason="Umwandlung nach Zeitüberschreitung abgebrochen", steps=["ffmpeg timeout"])
        except FileNotFoundError:
            return AudioResult(False, reason="Umwandler nicht installiert (ffmpeg)", steps=["ffmpeg missing"])
        if p.returncode != 0 or not Path(dst).exists():
            return AudioResult(False, reason="Umwandlung fehlgeschlagen (Datei beschädigt oder nicht unterstützt)", steps=[f"ffmpeg rc={p.returncode}"])
        wav = Path(dst).read_bytes()
    return _checked(wav, ["ffmpeg isolated"])


def _checked(wav: bytes, steps: list[str]) -> AudioResult:
    v = check_wav(wav)
    if not v.ok:
        return AudioResult(False, reason="Ergebnis der Umwandlung abgelehnt: " + v.reason, steps=steps)
    ok, why = sounds_like_something(wav, v)
    if not ok:
        return AudioResult(False, reason=why, steps=steps)
    return AudioResult(True, steps=steps + [f"canonical wav {v.seconds:.1f} s"], wav=wav)


def transcribe(wav: bytes, *, whisper_cli: str, model: str, language: str = "de", limits: Limits = Limits(memory_bytes=3_000_000_000)) -> AudioResult:
    """One process per file; fixed argument list (no diarisation, no server); the input has passed the gate."""
    v = check_wav(wav)
    ok, why = sounds_like_something(wav, v)
    if not v.ok or not ok:
        return AudioResult(False, reason=(v.reason if not v.ok else why))
    texts, looped_any = [], False
    pieces = audio_split.split_wav(wav)  # a long recording goes in piece by piece, cut at pauses (measured: one long input loses sentences)
    with tempfile.TemporaryDirectory(prefix="vyvy-asr-") as d:
        for k, piece in enumerate(pieces):
            f = Path(d) / f"in{k}.wav"
            f.write_bytes(piece)
            try:
                p = run_isolated([whisper_cli, "-m", model, "-f", str(f), "-l", language, "-nt", "-t", "4"], limits, d)
            except subprocess.TimeoutExpired:
                return AudioResult(False, reason="Spracherkennung nach Zeitüberschreitung abgebrochen")
            except FileNotFoundError:
                return AudioResult(False, reason="Spracherkenner nicht installiert")
            except OSError:
                return AudioResult(False, reason="Spracherkennung ließ sich nicht starten")
            if p.returncode != 0:
                return AudioResult(False, reason=f"Spracherkennung fehlgeschlagen (Code {p.returncode})")
            t, looped = cut_repetition_loop(p.stdout.decode("utf-8", "replace").strip())
            texts.append(t)
            looped_any = looped_any or looped
    text, looped = " ".join(x for x in texts if x), looped_any
    return AudioResult(True, text=text, steps=["whisper isolated" + (f", {len(pieces)} Abschnitte" if len(pieces) > 1 else "")] + (["Wiederholungsschleife der Spracherkennung abgeschnitten: der Text kann unvollständig sein"] if looped else []))
