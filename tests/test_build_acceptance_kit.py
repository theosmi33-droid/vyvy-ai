"""tools/build_acceptance_kit.py: the kit holds the two programs, the code, a plain instruction and a launcher, never a model file or a credential."""

import zipfile

import pytest

from tools import build_acceptance_kit as K


def _bin(tmp_path, exe=False):
    b = tmp_path / "bin"
    b.mkdir()
    for n in K.PROGRAMS:
        (b / (n + (".exe" if exe else ""))).write_bytes(b"binary")
    return b


def test_the_kit_for_windows_has_programs_code_launcher_and_checksums_and_no_weights(tmp_path):
    out = tmp_path / "kit.zip"
    info = K.build(_bin(tmp_path, exe=True), "windows-x64", out)
    z = zipfile.ZipFile(out)
    names = set(z.namelist())
    assert {"bin/llama-server.exe", "bin/llama-bench.exe", "abnahme.cmd", "LIES-MICH.txt", "SHA256SUMS.txt", "tools/office_acceptance.py", "tools/real_chat_check.py", "core/operating_profiles.json", "vyvy_core/hardware.py"} <= names
    assert not [n for n in names if n.endswith((".gguf", ".safetensors", ".litertlm"))] and info["system"] == "windows-x64"
    text = z.read("LIES-MICH.txt").decode()
    assert "Windows" not in text or "abnahme.cmd" in text
    assert "keine Freigabe" in text and "psutil" in text and "q40-ple-q3.gguf" in text
    assert b"office_acceptance.py" in z.read("abnahme.cmd")
    assert all(len(line.split("  ")[0]) == 64 for line in z.read("SHA256SUMS.txt").decode().splitlines())


def test_the_kit_for_linux_uses_a_shell_launcher_and_a_missing_program_stops_the_build(tmp_path):
    out = tmp_path / "k.zip"
    K.build(_bin(tmp_path), "linux-x64", out)
    z = zipfile.ZipFile(out)
    assert "abnahme.sh" in z.namelist() and "bin/llama-server" in z.namelist()
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit):
        K.build(empty, "linux-x64", tmp_path / "x.zip")


def test_no_secret_like_file_goes_into_the_kit(tmp_path):
    out = tmp_path / "k.zip"
    K.build(_bin(tmp_path), "linux-x64", out)
    assert not [n for n in zipfile.ZipFile(out).namelist() if n.split("/")[-1].startswith(".env") or "secret" in n.lower() or "credential" in n.lower() or n.endswith((".pem", ".key", ".p12", ".pfx"))]
