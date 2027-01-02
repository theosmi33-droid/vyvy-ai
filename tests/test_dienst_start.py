"""Der Dienst öffnet seinen Anschluss ohne Namensauflösung: auf manchen Rechnern dauert sie eine halbe Minute."""

import socket
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vyvy_core import dienst as D  # noqa: E402


def test_der_anschluss_oeffnet_sich_ohne_den_rechnernamen_zu_erfragen(monkeypatch):
    monkeypatch.setattr(socket, "getfqdn", lambda *a: (_ for _ in ()).throw(AssertionError("Namensauflösung beim Start")))
    httpd = D.baue(SimpleNamespace(praxistest=False, ordner=None, dateien_woertlich=False, paket=False), "127.0.0.1", 0)
    try:
        assert httpd.server_port > 0 and httpd.server_name == "127.0.0.1" and httpd.daemon_threads
    finally:
        httpd.server_close()
