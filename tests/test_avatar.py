"""The Vyvy figure is ONE component (tools/lab_web/vyvy-avatar.js): no second copy, every state the backend reports has a face, nothing leaves the browser, the brand drawing is the one of the app icon."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "tools" / "lab_web"
JS = (WEB / "vyvy-avatar.js").read_text(encoding="utf-8")
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
DEMO = (WEB / "avatar-demo.html").read_text(encoding="utf-8")


def _zustaende() -> set[str]:
    block = JS[JS.index("const ZUSTAND = {"):JS.index("const BESCHAEFTIGT")]
    return set(re.findall(r"^\s{4}(\w+): \{", block, re.M))


def test_the_figure_exists_once_as_a_component_and_the_pages_only_use_it():
    assert "customElements.define(\"vyvy-avatar\"" in JS
    for name, text in (("index.html", PAGE), ("avatar-demo.html", DEMO)):
        assert 'viewBox="0 0 96 96"' not in text and "FIGUR" not in text and 'class="auge"' not in text, name  # no second drawing
        assert name == "avatar-demo.html" or ".pupille" not in text, name  # no second animation (the check page only measures the component from outside)
        assert "vyvy-avatar.js" in text and "<vyvy-avatar" in text, name
    assert "VyvyAvatar.mood(" in PAGE and "VyvyAvatar.watchInput(" in PAGE and "VyvyAvatar.busy(" in PAGE
    assert not re.search(r"\.vy\b|vy-blinzeln|vy-atmen|vy-hopsen|data-live", PAGE)  # the old CSS animations of the page are gone


def test_the_brand_drawing_is_the_one_of_the_app_icon():
    icon = (WEB / "icon.svg").read_text(encoding="utf-8")
    for pfad in re.findall(r'<path d="([^"]{60,})" fill="#(?:1B4965|C8920A)"', icon):  # body and ear of the icon (the mouth is drawn as an expressive stroke in the component, as in the lab figure before)
        assert pfad in JS, pfad[:40]
    for farbe in ("#1B4965", "#C8920A"):
        assert farbe in icon and farbe in JS
    assert JS.count('<ellipse cx="33.5" cy="48.6"') == 1 and JS.count('<ellipse cx="59.3" cy="48.6"') == 1


def test_every_state_the_backend_or_the_page_reports_has_a_face():
    kern = (ROOT / "vyvy_core" / "kern.py").read_text(encoding="utf-8")
    lab = (ROOT / "tools" / "cloud_lab.py").read_text(encoding="utf-8")
    start = kern.index("def _schritt_von") if "def _schritt_von" in kern else kern.index("return \"rechnen\"") - 400
    arten = set(re.findall(r'return "(\w+)", ', kern[start:start + 3000])) | set(re.findall(r'melde_schritt\(lauf, "(\w+)"', kern)) | set(re.findall(r'"art": "(\w+)", "text"', lab))
    assert {"laden", "denken", "rechnen", "dokumente", "recherche", "pruefen", "fehler"} <= arten, arten
    seiten = set(re.findall(r'mood\("(\w+)"\)', PAGE))
    assert (arten | seiten) <= _zustaende() | {"ruhe"}, (arten | seiten) - _zustaende()
    assert "ruhe" not in seiten  # sleeping is the component's own decision, never a state the page sets
    for z in ("schreibt", "aufmerksam", "gesendet", "hoert", "erfolg", "frage", "fehler"):
        assert z in _zustaende()


def test_nothing_leaves_the_browser_and_the_text_of_the_input_is_never_read():
    code = re.sub(r"/\*.*?\*/", "", JS, flags=re.S)
    code = re.sub(r"(?m)//.*$", "", code)
    for verboten in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "localStorage", "sessionStorage", "indexedDB", "document.cookie", "getUserMedia", "mediaDevices", "FaceDetector", "console."):
        assert verboten not in code, verboten
    assert not re.search(r"\.value\b|\.textContent\b|\.innerText\b|\.data\b|clipboard", code)  # the content of the input is never read: the input event is only a clock
    assert not re.search(r"\.(?:inputType|key|code)\b", code)


def test_the_component_respects_reduced_motion_and_costs_nothing_at_rest():
    assert "prefers-reduced-motion: reduce" in JS and "requestAnimationFrame" in JS and "IntersectionObserver" in JS
    assert "{ passive: true" in JS and "passive: true, capture: true" in JS  # no listener can delay a touch or a key
    assert "document.hidden" in JS  # nothing runs in a hidden tab
    assert JS.count("requestAnimationFrame(") == JS.count("requestAnimationFrame(tick)") == 2  # one shared loop (start and re-arm), not one per figure


def test_the_web_app_serves_the_component_and_the_gallery():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    sys.path.insert(0, str(ROOT / "tools"))
    import cloud_lab as L
    import lab_web
    from fastapi.testclient import TestClient
    from vyvy_core.llm import Scripted

    lab = L.Lab("http://127.0.0.1:1", "http://127.0.0.1:1", meta={"profil": "TEST"}, chats={"A": Scripted(lambda *a, **k: "x")})
    c = TestClient(lab_web.create_app(lab))
    r = c.get("/vyvy-avatar.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"] and "vyvy-avatar" in r.text and r.headers["cache-control"] == "no-cache"
    assert c.get("/avatar-demo").status_code == 200 and "Selbstprüfung" in c.get("/avatar-demo").text
    assert "/vyvy-avatar.js" in c.get("/").text
