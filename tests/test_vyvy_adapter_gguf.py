import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import vyvy_adapter_gguf as G  # noqa: E402


def _adapter(tmp_path, inhalt=b"gewichte"):
    ordner = tmp_path / "adapter"
    ordner.mkdir()
    (ordner / "adapter_model.safetensors").write_bytes(inhalt)
    return ordner


def test_adapterordner_wird_gefunden(tmp_path):
    ordner = _adapter(tmp_path)
    assert G.finde_adapter(tmp_path) == ordner
    with pytest.raises(SystemExit):
        G.finde_adapter(tmp_path / "leer")


def test_manifest_bindet_die_dateien(tmp_path):
    ordner = _adapter(tmp_path)
    digest = hashlib.sha256(b"gewichte").hexdigest()
    manifest = {"adapter": {"datei_sha256": {"adapter_model.safetensors": digest}}}
    G.pruefe_gegen_manifest(ordner, manifest)
    (ordner / "adapter_model.safetensors").write_bytes("verändert".encode())
    with pytest.raises(SystemExit):
        G.pruefe_gegen_manifest(ordner, manifest)
    with pytest.raises(SystemExit):
        G.pruefe_gegen_manifest(ordner, {"adapter": {}})


def test_workflow_gibt_keine_gewichte_frei():
    text = (Path(__file__).resolve().parent.parent / ".github/workflows/vyvy-adapter-gguf.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in text and "pull_request" not in text and "push:" not in text
    pfade = text.split("upload-artifact")[1]
    assert "out/metrics" in pfade and "gguf/" not in pfade and "model-dl" not in pfade and "out/raw" not in pfade
