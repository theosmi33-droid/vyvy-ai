"""Das Abbild des Dienstes (tools/service), sein Einstieg, der Start mit Docker Compose und die Netzprüfung: feste Stände stimmen mit den Plänen überein, keine Gewichte und kein Fremdcode im Abbild, nicht als
Root, Gesundheitsprüfung, und der Prüfhaken zählt genau die Verbindungsversuche nach außen. Nachweisstand: statisch und auf Prozessebene; den Bau und den Lauf mit echtem Modell zeigt der Arbeitsablauf
service-check.yml, dort liest auch das echte Compose die Dateien (hier ein kleiner eigener Leser, weil das Testabbild kein PyYAML hat)."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "live"))
sys.path.insert(0, str(ROOT / "tools" / "service"))
sys.path.insert(0, str(ROOT))
import entry  # noqa: E402
import live  # noqa: E402
import weiterleiter  # noqa: E402

from tests.ersatzprogramm import ersatzprogramm, lueckendatei  # noqa: E402

SYSTEM = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}  # ohne sie öffnet Windows keine Verbindung

DIENST = ROOT / "tools" / "service"
DOCKERFILE = (ROOT / "tools" / "service" / "Dockerfile").read_text(encoding="utf-8")
FLUSS = (ROOT / ".github" / "workflows" / "service-check.yml").read_text(encoding="utf-8")


def test_der_serverstand_im_abbild_ist_der_des_plans():
    cfg = json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    assert re.search(rf"^ARG LLAMA_COMMIT={cfg['server']['commit']}$", DOCKERFILE, re.M)
    assert "git rev-parse HEAD" in DOCKERFILE and "ggml-org/llama.cpp" in DOCKERFILE and "-DLLAMA_CURL=OFF" in DOCKERFILE


def test_das_abbild_traegt_keine_gewichte_laeuft_nicht_als_root_und_prueft_die_gesundheit():
    assert not re.search(r"^(COPY|ADD)\b.*\.gguf", DOCKERFILE, re.M) and not re.search(r"^COPY .*modell", DOCKERFILE, re.M)
    assert re.search(r"^USER vyvy$", DOCKERFILE.split("# Nur für die Prüfung")[0], re.M) and "useradd --uid 10001" in DOCKERFILE
    assert "HEALTHCHECK" in DOCKERFILE and "/health" in DOCKERFILE and "--start-period=" in DOCKERFILE
    assert not re.search(r"curl[^\n]*\|\s*(ba)?sh|wget[^\n]*\|\s*(ba)?sh|--privileged|latest", DOCKERFILE)
    ausgeliefert = DOCKERFILE.split("# Nur für die Prüfung")[0]
    assert "pytest" not in ausgeliefert and "COPY tests" not in ausgeliefert, "Prüfwerkzeug nur in der Prüfstufe"


def test_die_pins_des_abbilds_sind_die_der_anforderungen_ohne_laufzeit_und_ladewerkzeug():
    assert "grep '==' /tmp/requirements.txt" in DOCKERFILE and "llama-cpp-python|huggingface_hub" in DOCKERFILE
    assert live.NICHT_NOETIG == {"llama-cpp-python", "huggingface_hub"}


def test_der_arbeitsablauf_startet_ohne_netz_schreibgeschuetzt_und_prueft_kanari_netz_und_ende():
    for muss in ("--network none", "--read-only", "--tmpfs /dev/shm/vyvy-slots", "tests/test_vyvy_vertrag.py", "VYVY_NETZPROTOKOLL", "['lo']", "docker stop", "ExitCode", "hf_fetch_pinned.py", "--verify-sha"):
        assert muss in FLUSS, muss
    assert "secrets." not in FLUSS and "workflow_dispatch" in FLUSS and "runs-on: ubuntu-latest" in FLUSS


def test_serverbinary_und_modellordner_lassen_sich_ueberschreiben_standard_ist_das_geprueft_release_dann_der_eigene_bau(monkeypatch, tmp_path):
    """Seit 20.12.2026 (Nutzerauftrag, Codespace ohne 45-Minuten-Bau): ohne Vorgabe gilt das geprüfte Release; nur wenn es fehlt und ein eigener Bau da ist, dieser."""
    monkeypatch.delenv("VYVY_SERVER_BIN", raising=False)
    monkeypatch.delenv("VYVY_MODELL_ORDNER", raising=False)
    monkeypatch.setattr(live, "HOME", tmp_path / "leer")
    assert live.server_pfad() == live.binaer_pfad() == live.HOME / "llama-bin" / live.CFG["server"]["binaer"]["release"] / live.CFG["server"]["binaer"]["wurzel"] / "llama-server"
    live.gebaut_pfad().parent.mkdir(parents=True)
    live.gebaut_pfad().write_bytes(b"")
    assert live.server_pfad() == live.gebaut_pfad() == live.HOME / "llama.cpp" / "build" / "bin" / "llama-server"
    live.binaer_pfad().parent.mkdir(parents=True)
    live.binaer_pfad().write_bytes(b"")
    assert live.server_pfad() == live.binaer_pfad()
    assert live.modell_pfad() == live.HOME / "modelle" / live.CFG["modell"]["datei"]
    monkeypatch.setenv("VYVY_SERVER_BIN", "/opt/llama/llama-server")
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(tmp_path))
    assert live.server_pfad() == Path("/opt/llama/llama-server") and live.modell_pfad() == tmp_path / live.CFG["modell"]["datei"]


def test_der_einstieg_bleibt_bis_zum_ende_und_meldet_einen_gestorbenen_prozess(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "HOME", tmp_path)
    monkeypatch.delenv("VYVY_EXTERN", raising=False)
    lebende = {"dienst.pid": True, "modell.pid": True}
    monkeypatch.setattr(live, "lebt", lambda p: lebende[Path(p).name])
    ende = threading.Event()
    threading.Timer(0.3, ende.set).start()
    assert entry.halten(ende, pruefe_alle_s=0.05) == 0
    lebende["modell.pid"] = False
    assert entry.halten(threading.Event(), pruefe_alle_s=0.05) == 1
    lebende.update({"modell.pid": True, "dienst.pid": False})
    assert entry.halten(threading.Event(), pruefe_alle_s=0.05) == 1


def test_der_einstieg_beendet_beim_scheitern_des_starts_beide_und_gibt_den_code_weiter(monkeypatch, tmp_path):
    aufrufe = []
    _einstieg(monkeypatch, tmp_path)
    monkeypatch.setattr(entry, "vorpruefung", lambda: "")
    monkeypatch.setattr(live, "start", lambda: 2)
    monkeypatch.setattr(live, "stop", lambda: aufrufe.append("stop") or 0)
    assert entry.main() == 2 and aufrufe == ["stop"]


def _lauf_mit_haken(tmp_path, code: str) -> tuple[list[str], subprocess.CompletedProcess]:
    protokoll = tmp_path / "netz.log"
    env = {"PYTHONPATH": str(ROOT / "tools" / "service" / "netz"), "VYVY_NETZPROTOKOLL": str(protokoll), "PATH": "/usr/bin:/bin", **SYSTEM}
    p = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    return (protokoll.read_text().splitlines() if protokoll.exists() else []), p


def test_der_pruefhaken_zaehlt_fremde_ziele_und_laesst_loopback_und_unix_aus(tmp_path):
    code = """
import socket, threading
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
threading.Thread(target=lambda: srv.accept(), daemon=True).start()
socket.create_connection(("127.0.0.1", port), timeout=2).close()
socket.getaddrinfo("localhost", port)
if hasattr(socket, "AF_UNIX"):  # Windows hat in Python keine
    u = socket.socket(socket.AF_UNIX)
    try:
        u.connect("/nicht/da")
    except OSError:
        pass
for ziel in (("192.0.2.1", 9), ("2001:db8::1", 9)):
    try:
        socket.create_connection(ziel, timeout=0.2)
    except OSError:
        pass
try:
    socket.getaddrinfo("fremd.example.invalid", 80)
except OSError:
    pass
"""
    zeilen, p = _lauf_mit_haken(tmp_path, code)
    assert p.returncode == 0, p.stderr
    ziele = " ".join(zeilen)
    assert "192.0.2.1" in ziele and "2001:db8::1" in ziele and "fremd.example.invalid" in ziele
    assert "127.0.0.1" not in ziele and "localhost" not in ziele and "/nicht/da" not in ziele


def test_der_pruefhaken_schweigt_bei_reinem_loopback_verkehr_und_ohne_schalter(tmp_path):
    ruhig = "import socket\ns = socket.socket(); s.bind(('127.0.0.1', 0)); s.close()\nsocket.getaddrinfo('127.0.0.1', 80)\n"
    zeilen, p = _lauf_mit_haken(tmp_path, ruhig)
    assert p.returncode == 0 and zeilen == []
    ohne = subprocess.run([sys.executable, "-c", "import socket; print('ok')"], env={"PYTHONPATH": str(ROOT / "tools" / "service" / "netz"), "PATH": "/usr/bin:/bin", **SYSTEM}, capture_output=True, text=True, timeout=60)
    assert ohne.stdout.strip() == "ok" and not (tmp_path / "netz.log").exists()


def test_die_repository_karte_nennt_den_neuen_arbeitsablauf_und_den_ordner():
    karte = (ROOT / "docs" / "REPO_MAP.md").read_text(encoding="utf-8")
    assert "`service-check.yml`" in karte and "tools/service" in karte


@pytest.mark.parametrize("datei", ["Dockerfile", "Dockerfile.dockerignore", "entry.py", "weiterleiter.py", "compose.yaml", "compose.grafik.yaml", ".env.beispiel", ".gitignore", "netz/sitecustomize.py"])
def test_die_dateien_des_dienstabbilds_sind_da(datei):
    assert (ROOT / "tools" / "service" / datei).is_file()


def test_vulkan_ist_ein_eigenes_ziel_und_der_standard_bleibt_ohne_grafik():
    stufen = {m.group(2): (m.group(1), t) for t in re.split(r"(?m)^(?=FROM )", DOCKERFILE)[1:] if (m := re.match(r"FROM (\S+) AS (\S+)", t))}
    assert list(stufen)[-1] == "auslieferung" and stufen["auslieferung"][0] == "dienst", "ein Bau ohne --target liefert den Dienst"
    for name in ("quelle", "bau", "dienst"):
        assert not re.search(r"vulkan|mesa", stufen[name][1].split("# Nur für")[0], re.I), name
    bau, dienst = stufen["bau_vulkan"][1], stufen["dienst_vulkan"][1]
    assert stufen["bau_vulkan"][0] == "bau" and "-DGGML_VULKAN=ON" in bau and "libggml-vulkan.so /opt/llama/" in dienst, "derselbe Server, nur eine Bibliothek mehr"
    anweisungen = "\n".join(z for z in dienst.splitlines() if not z.startswith("#"))
    assert "mesa-vulkan-drivers" not in anweisungen and not re.search(r"libelf\d|libllvm", anweisungen), "LI-03: nur der Intel-Treiber, ohne libelf (LGPL) und LLVM"
    assert "grep -E 'not found|libelf|LLVM'" in dienst and dienst.rstrip().split("USER ")[-1].startswith("vyvy")


# ---------------------------------------------------------------- Docker Compose

def _teile(text: str) -> list[str]:
    """Die Einträge einer Zeilenliste: Kommas in Anführungszeichen trennen nicht."""
    return [x.strip() for x in re.findall(r'(?:"(?:[^"\\\\]|\\\\.)*"|[^,"])+', text) if x.strip()]


def _wert(text: str, anker: dict):
    if text.startswith("*"):
        return anker[text[1:]]
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("["):
        assert text.endswith("]"), text
        return [_wert(x, anker) for x in _teile(text[1:-1])]
    if text.startswith("{"):
        assert text.endswith("}"), text
        return {k.strip(): _wert(v.strip(), anker) for k, v in (x.split(":", 1) for x in _teile(text[1:-1]))}
    if text in ("true", "false"):
        return text == "true"
    assert not re.search(r"^['&|>!%@`]|: | #", text), f"außerhalb des Ausschnitts, den dieser Leser kennt: {text}"
    return int(text) if text.isdigit() else text


def lies_yaml(text: str) -> dict:
    """Der Ausschnitt von YAML, den die Compose-Dateien benutzen: Zuordnungen, Listen einfacher Werte, Anker und <<. Alles andere ist ein Fehler, nie eine stille Fehldeutung."""
    zeilen = [(len(z) - len(z.lstrip()), z.strip()) for z in text.splitlines() if z.strip() and not z.lstrip().startswith("#")]
    anker: dict = {}

    def block(i: int, tiefe: int):
        if zeilen[i][1].startswith("- "):
            liste = []
            while i < len(zeilen) and zeilen[i][0] == tiefe and zeilen[i][1].startswith("- "):
                liste.append(_wert(zeilen[i][1][2:].strip(), anker))
                i += 1
            return liste, i
        eigene, geerbt = {}, {}
        while i < len(zeilen) and zeilen[i][0] == tiefe:
            m = re.fullmatch(r"([\w.<-]+):(?:\s+(.*))?", zeilen[i][1])
            assert m, f"nicht lesbar: {zeilen[i][1]}"
            schluessel, rest, name = m.group(1), m.group(2) or "", ""
            if rest.startswith("&"):
                name, _, rest = rest[1:].partition(" ")
            i += 1
            if rest:
                wert = _wert(rest, anker)
            elif i < len(zeilen) and zeilen[i][0] > tiefe:
                wert, i = block(i, zeilen[i][0])
            else:
                wert = None
            if name:
                anker[name] = wert
            assert schluessel not in eigene, f"doppelt: {schluessel}"
            if schluessel == "<<":
                geerbt = wert
            else:
                eigene[schluessel] = wert
        return {**geerbt, **eigene}, i

    doc, ende = block(0, 0)
    assert ende == len(zeilen), f"nicht gelesen ab: {zeilen[ende]}"
    return doc


class Fehlt(Exception):
    pass


def _ersetze(text: str, umgebung: dict) -> str:
    """${A}, ${A:-b}, ${A:+b}, ${A:?m}, auch ineinander, mit der Bedeutung aus der Compose-Dokumentation (Interpolation)."""
    aus, i = "", 0
    while (a := text.find("${", i)) >= 0:
        aus += text[i:a]
        tiefe, e = 1, a + 2
        while tiefe:
            tiefe += 1 if text.startswith("${", e) else -1 if text[e] == "}" else 0
            e += 1
        m = re.fullmatch(r"(\w+)(?::([-+?])(.*))?", text[a + 2 : e - 1], re.S)
        wert, art, rest = umgebung.get(m.group(1), ""), m.group(2), m.group(3) or ""
        if art == "?" and not wert:
            raise Fehlt(f"{m.group(1)}: {rest}")
        aus += _ersetze(rest, umgebung) if (art == "-" and not wert) or (art == "+" and wert) else "" if art == "+" else wert
        i = e
    return aus + text[i:]


def compose(umgebung: dict | None = None, *dateien: str) -> dict:
    def geh(x):
        return {k: geh(v) for k, v in x.items()} if isinstance(x, dict) else [geh(v) for v in x] if isinstance(x, list) else _ersetze(x, umgebung or {}) if isinstance(x, str) else x

    return geh(lies_yaml((DIENST / (dateien[0] if dateien else "compose.yaml")).read_text(encoding="utf-8")))


BOX = {"VYVY_ADRESSE": "192.168.1.10", "VYVY_DIENST_TOKEN": "nur-fuer-den-test-0123456789"}


def test_der_einzelplatz_ist_ohne_env_datei_nur_auf_diesem_rechner_erreichbar_und_braucht_kein_token():
    d = compose()["services"]
    assert d["weiterleiter"]["ports"] == ["127.0.0.1:8000:8000"]
    assert [n for n, s in d.items() if "ports" in s] == ["weiterleiter"], "der Dienst selbst veröffentlicht nichts"
    assert d["dienst"]["environment"]["VYVY_ADRESSE"] == "" and d["dienst"]["environment"]["VYVY_DIENST_TOKEN"] == ""


def test_die_buero_box_startet_ohne_token_nicht_und_hoert_nur_auf_der_genannten_adresse():
    with pytest.raises(Fehlt, match="VYVY_DIENST_TOKEN: .*Token.*[.]env"):
        compose({"VYVY_ADRESSE": "192.168.1.10"})
    d = compose(BOX)["services"]
    assert d["weiterleiter"]["ports"] == ["192.168.1.10:8000:8000"]
    assert d["dienst"]["environment"]["VYVY_ADRESSE"] == "192.168.1.10", "der Einstieg entscheidet an derselben Adresse, die veröffentlicht wird"
    assert d["dienst"]["environment"]["VYVY_DIENST_TOKEN"] == BOX["VYVY_DIENST_TOKEN"]
    for name in ("weiterleiter", "einrichten"):
        assert BOX["VYVY_DIENST_TOKEN"] not in json.dumps(d[name]), f"{name} braucht das Token nicht"


def test_der_dienst_liegt_nur_im_internen_netz_und_der_weiterleiter_steht_davor():
    doc = compose(BOX)
    d, netze = doc["services"], doc["networks"]
    assert d["dienst"]["networks"] == ["innen"] and netze["innen"]["internal"] is True
    assert netze["innen"]["driver_opts"] == {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}, "sonst erreicht der Dienst über die Brücke den Rechner"
    assert d["weiterleiter"]["networks"] == ["innen", "aussen"] and netze["aussen"]["driver_opts"] == {"com.docker.network.bridge.enable_ip_masquerade": "false"}
    assert d["weiterleiter"]["entrypoint"][-1] == "tools/service/weiterleiter.py" and d["weiterleiter"]["command"] == ["0.0.0.0:8000", "dienst:8000"]
    assert "volumes" not in d["weiterleiter"] and "environment" not in d["weiterleiter"]
    assert d["einrichten"]["networks"] == ["laden"] and d["einrichten"]["profiles"] == ["einrichten"], "Netz zum Laden hat nur der einmalige Auftrag"
    assert not any("laden" in s.get("networks", []) for n, s in d.items() if n != "einrichten")
    assert d["pruefen"]["network_mode"] == "none"


def test_jeder_container_ist_gehaertet():
    d = compose(BOX)["services"]
    for name, s in d.items():
        assert s["read_only"] is True and s["cap_drop"] == ["ALL"] and s["security_opt"] == ["no-new-privileges:true"] and s["pids_limit"] <= 512, name
        assert s["mem_limit"] == s["memswap_limit"], f"{name}: ohne eigene Grenze könnte Flüchtiges in die Auslagerungsdatei geraten"
        assert not {"privileged", "cap_add", "devices", "user", "pid", "ipc"} & set(s) and "docker.sock" not in json.dumps(s), name
    assert d["dienst"]["tmpfs"] == ["/run/vyvy:uid=10001,mode=0700,size=256m", "/dev/shm/vyvy-slots:uid=10001,mode=0700,size=1280m", "/tmp:size=64m"]
    for z in d["dienst"]["tmpfs"]:
        assert f"--tmpfs {z}" in FLUSS, "dieselben Speicher wie im geprüften Startbefehl"
    assert d["dienst"]["restart"] == d["weiterleiter"]["restart"] == "unless-stopped" and d["pruefen"]["restart"] == "no"
    assert d["dienst"]["mem_limit"] == "12g" and compose({"VYVY_SPEICHER": "20g"})["services"]["dienst"]["mem_limit"] == "20g" == compose({"VYVY_SPEICHER": "20g"})["services"]["pruefen"]["mem_limit"]


def test_das_modell_ist_fuer_den_dienst_nur_lesbar_und_der_vorspann_hat_ein_eigenes_volume():
    doc = compose()
    d = doc["services"]
    assert d["dienst"]["volumes"] == ["modelle:/modelle:ro", "vorspann:/cache"] and d["pruefen"]["volumes"] == ["modelle:/modelle:ro"] and d["einrichten"]["volumes"] == ["modelle:/modelle"]
    assert set(doc["volumes"]) == {"modelle", "vorspann"}
    assert compose({"VYVY_MODELLE": "/pfad/modelle"})["services"]["dienst"]["volumes"][0] == "/pfad/modelle:/modelle:ro"
    ausgeliefert = DOCKERFILE.split("# Nur für die Prüfung")[0]
    assert "VYVY_VORSPANN_ORDNER=/cache" in ausgeliefert
    assert re.search(r"mkdir -p /run/vyvy /modelle /cache && chown vyvy /run/vyvy /modelle /cache", ausgeliefert), "ein leeres Volume übernimmt den Besitzer aus dem Abbild"


def test_vor_dem_start_prueft_ein_eigener_schritt_damit_der_start_nicht_in_neustarts_haengt():
    d = compose()["services"]
    assert d["dienst"]["depends_on"] == {"pruefen": {"condition": "service_completed_successfully"}} and d["weiterleiter"]["depends_on"] == {"dienst": {"condition": "service_healthy"}}
    assert d["pruefen"]["command"] == ["pruefen"] and d["einrichten"]["command"] == ["einrichten"]
    assert d["pruefen"]["environment"] == d["dienst"]["environment"], "geprüft wird, was auch startet"
    assert d["pruefen"]["healthcheck"] == d["einrichten"]["healthcheck"] == {"disable": True}


def test_die_grafik_ist_eine_ergaenzung_und_kein_standard():
    assert "/dev/dri" not in (DIENST / "compose.yaml").read_text(encoding="utf-8")
    with pytest.raises(Fehlt, match="VYVY_GRAFIK_GRUPPE: .*stat -c %g /dev/dri/renderD128"):
        compose({}, "compose.grafik.yaml")
    g = compose({"VYVY_GRAFIK_GRUPPE": "992"}, "compose.grafik.yaml")
    assert g == {"services": {"dienst": {"image": "vyvy-dienst-vulkan", "build": {"target": "dienst_vulkan"}, "devices": ["/dev/dri:/dev/dri"], "group_add": ["992"]}}}


def test_das_token_kommt_weder_ins_repository_noch_ins_abbild():
    assert ".env" in (DIENST / ".gitignore").read_text(encoding="utf-8").split()
    assert {"**/.env", ".git", "**/*.gguf"} <= set((DIENST / "Dockerfile.dockerignore").read_text(encoding="utf-8").split()), "COPY tools/service nähme die .env sonst mit"
    werte = dict(z.split("=", 1) for z in (DIENST / ".env.beispiel").read_text(encoding="utf-8").splitlines() if z and not z.startswith("#"))
    assert werte["VYVY_DIENST_TOKEN"] == "" and werte["VYVY_ADRESSE"] == ""
    benutzt = set(re.findall(r"\$\{(\w+)", (DIENST / "compose.yaml").read_text(encoding="utf-8") + (DIENST / "compose.grafik.yaml").read_text(encoding="utf-8")))
    beispiel = set(re.findall(r"^#? ?(VYVY_\w+)=", (DIENST / ".env.beispiel").read_text(encoding="utf-8"), re.M))
    assert benutzt == beispiel, "jede Einstellung steht in der Beispieldatei und umgekehrt"


def test_der_dienst_im_container_kennt_die_ortszeit_und_der_anschluss_ist_waehlbar():
    """Ein Container läuft in UTC: um 0.30 Uhr wäre „heute“ gestern und jede Frist einen Tag falsch. Ohne die Zeitzonendaten im Abbild bliebe TZ wirkungslos."""
    assert compose()["services"]["dienst"]["environment"]["TZ"] == "Europe/Berlin" and compose({"VYVY_ZEITZONE": "Europe/Vienna"})["services"]["dienst"]["environment"]["TZ"] == "Europe/Vienna"
    stufe = DOCKERFILE.split("FROM ubuntu:24.04 AS dienst")[1].split("\nFROM ")[0]
    assert re.search(r"apt-get install [^\n]*\btzdata\b", stufe)
    assert compose({"VYVY_PORT": "8080"})["services"]["weiterleiter"]["ports"] == ["127.0.0.1:8080:8000"]


def test_das_ladewerkzeug_liegt_mit_seinen_eigenen_modulen_im_abbild():
    ausgeliefert = DOCKERFILE.split("# Nur für die Prüfung")[0]
    eigene = [m for m in re.findall(r"^import (\w+)$", (ROOT / "tools" / "hf_fetch_pinned.py").read_text(encoding="utf-8"), re.M) if (ROOT / "tools" / f"{m}.py").is_file()]
    assert eigene == ["hf_preflight"]
    for m in ("hf_fetch_pinned", *eigene):
        assert re.search(rf"^COPY [^\n]*tools/{m}[.]py", ausgeliefert, re.M), m


# ---------------------------------------------------------------- Vorprüfung: Modellwahl, Speicher, Adresse

KLEIN, GROSS = live.CFG["modell"], live.CFG["profile"]["alltag"]


def _einstieg(monkeypatch, tmp_path, rechner: float = 15.6, grenze: float | None = None, **umgebung):
    """Eine Umgebung wie im Container, mit nachgestelltem Arbeitsspeicher."""
    for k in ("VYVY_PROFIL", "VYVY_EXTERN", "VYVY_RAM_PRUEFUNG", "VYVY_ADRESSE", "VYVY_DIENST_TOKEN", "VYVY_DIENST_HOST", "VYVY_SERVER_BIN", "LLAMA_ARG_DEVICE", "VK_DRIVER_FILES", "VYVY_START_FRIST_S", "VYVY_PROFIL_GEWAEHLT"):
        monkeypatch.setenv(k, "")  # merkt sich den Stand, auch wenn der Einstieg den Wert später setzt oder löscht
        monkeypatch.delenv(k)
    monkeypatch.setenv("VYVY_MODELL_ORDNER", str(tmp_path))
    for k, v in umgebung.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(live, "HOME", tmp_path / "live")
    monkeypatch.setattr(live, "warte", live.warte)
    monkeypatch.setattr(entry, "rechner_gb", lambda: rechner)
    monkeypatch.setattr(live, "ram_gb", lambda: min(rechner, grenze or rechner))


def _lege_modell(ordner: Path, cfg: dict) -> None:
    lueckendatei(ordner / cfg["datei"], cfg["bytes"])  # die richtige Größe ohne Inhalt


@pytest.mark.parametrize("rechner, grenze, wunsch, datei", [
    (15.3, None, "", GROSS), (15.6, 12, "", GROSS), (31.2, 12, "", GROSS), (7.7, None, "", KLEIN), (7.7, 12, "", KLEIN), (14.0, None, "", KLEIN),
    (15.6, 12, "referenz", KLEIN), (7.7, None, "alltag", GROSS)])
def test_die_modellwahl_folgt_dem_rechner_nicht_der_grenze_des_containers_und_ein_gesetztes_profil_gewinnt(monkeypatch, tmp_path, rechner, grenze, wunsch, datei):
    _einstieg(monkeypatch, tmp_path, rechner, grenze, VYVY_PROFIL=wunsch)
    entry.waehle_profil()
    assert live.modell_cfg() == datei


@pytest.mark.parametrize("rechner, wunsch, datei, haelt_an", [(7.7, "", KLEIN, True), (9.7, "", KLEIN, True), (11.7, "", GROSS, False), (15.6, "", GROSS, False), (7.7, "referenz", KLEIN, False), (11.7, "alltag", GROSS, False), (7.7, "alltag", GROSS, True)])
def test_unter_windows_startet_nie_still_das_kleinere_modell(monkeypatch, tmp_path, rechner, wunsch, datei, haelt_an):
    """Ein PC mit 16 GB zeigt in WSL2 ab Werk 7,7 GB, mit memory=12GB 11,7 GB. Bis zum 22.12.2026 lief dort in beiden Fällen ohne ein Wort das 4B."""
    _einstieg(monkeypatch, tmp_path, rechner, 12, VYVY_PROFIL=wunsch)
    monkeypatch.setattr(entry.platform, "release", lambda: "6.6.87.2-microsoft-standard-WSL2")
    _lege_modell(tmp_path, datei)
    entry.waehle_profil()
    satz = entry.vorpruefung()
    assert live.modell_cfg() == datei
    if haelt_an:
        assert all(w in satz for w in (".wslconfig", "memory=12GB", "wsl --shutdown", "VYVY_PROFIL=referenz", f"{rechner:.1f}".replace(".", ",")))
    else:
        assert satz == ""


def test_unter_linux_gilt_die_bisherige_schwelle(monkeypatch, tmp_path):
    _einstieg(monkeypatch, tmp_path, 11.7)
    monkeypatch.setattr(entry.platform, "release", lambda: "6.8.0-generic")
    _lege_modell(tmp_path, KLEIN)
    entry.waehle_profil()
    assert live.modell_cfg() == KLEIN and entry.vorpruefung() == "" and "memory=12GB" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_fehlt_die_modelldatei_nennt_ein_satz_den_befehl_der_sie_laedt(monkeypatch, tmp_path):
    _einstieg(monkeypatch, tmp_path)
    entry.waehle_profil()
    satz = entry.vorpruefung()
    assert GROSS["datei"] in satz and "docker compose run --rm einrichten" in satz and satz.count(". ") == 0 and satz.endswith(".")
    _lege_modell(tmp_path, GROSS)
    assert entry.vorpruefung() == ""
    (tmp_path / GROSS["datei"]).write_bytes(b"abgebrochen")
    assert "docker compose run --rm einrichten" in entry.vorpruefung(), "eine halbe Datei ist keine"


def test_die_vorhandene_datei_des_anderen_modells_wird_benannt(monkeypatch, tmp_path):
    _einstieg(monkeypatch, tmp_path, 7.7)
    _lege_modell(tmp_path, GROSS)
    entry.waehle_profil()
    satz = entry.vorpruefung()
    assert KLEIN["datei"] in satz and "docker compose run --rm einrichten" in satz and GROSS["datei"] in satz and "16 GB" in satz, "großes Modell da, Rechner zu klein"
    (tmp_path / GROSS["datei"]).unlink()
    _einstieg(monkeypatch, tmp_path, 15.6)
    _lege_modell(tmp_path, KLEIN)
    entry.waehle_profil()
    satz = entry.vorpruefung()
    assert GROSS["datei"] in satz and KLEIN["datei"] in satz and "VYVY_PROFIL=referenz" in satz, "kleines Modell da, Rechner groß genug"


def test_zu_wenig_speicher_des_rechners_und_eine_zu_enge_grenze_sind_verschiedene_meldungen(monkeypatch, tmp_path):
    _einstieg(monkeypatch, tmp_path, 7.7, VYVY_PROFIL="alltag")
    _lege_modell(tmp_path, GROSS)
    assert "16 GB" in entry.vorpruefung() and "7,7 GB" in entry.vorpruefung() and "VYVY_PROFIL" in entry.vorpruefung()
    _einstieg(monkeypatch, tmp_path, 15.6, 6)
    entry.waehle_profil()
    assert live.modell_cfg() == GROSS and "VYVY_SPEICHER" in entry.vorpruefung() and "6,0 GB" in entry.vorpruefung()
    _einstieg(monkeypatch, tmp_path, 7.7, 6, VYVY_PROFIL="alltag", VYVY_RAM_PRUEFUNG="aus")
    assert entry.vorpruefung() == "", "wer die Prüfung ausdrücklich abschaltet, darf starten"
    _einstieg(monkeypatch, tmp_path, VYVY_PROFIL="gibtesnicht")
    assert "gibtesnicht" in entry.vorpruefung() and "referenz" in entry.vorpruefung()


def test_der_einstieg_oeffnet_ohne_token_nie_eine_andere_adresse_als_diesen_rechner(monkeypatch, tmp_path):
    _lege_modell(tmp_path, GROSS)
    _einstieg(monkeypatch, tmp_path)
    assert entry.vorpruefung() == "" or "Modelldatei" in entry.vorpruefung(), "ohne Compose gilt, was der Dienst selbst verlangt"
    assert "VYVY_DIENST_HOST" not in os.environ and not entry.einzelplatz()
    for adresse in ("", "127.0.0.1", "127.0.0.5"):
        _einstieg(monkeypatch, tmp_path, VYVY_ADRESSE=adresse)
        assert entry.adresse_mangel() == "" and os.environ["VYVY_DIENST_HOST"] == "127.0.0.1" and entry.einzelplatz()
    for adresse in ("192.168.1.10", "0.0.0.0", "buero-box"):
        for token in ("", "kurz"):
            _einstieg(monkeypatch, tmp_path, VYVY_ADRESSE=adresse, VYVY_DIENST_TOKEN=token)
            assert "VYVY_DIENST_TOKEN" in entry.adresse_mangel(), (adresse, token)
        _einstieg(monkeypatch, tmp_path, VYVY_ADRESSE=adresse, VYVY_DIENST_TOKEN=BOX["VYVY_DIENST_TOKEN"])
        assert entry.adresse_mangel() == "" and os.environ["VYVY_DIENST_HOST"] == "0.0.0.0" and not entry.einzelplatz(), "der Dienst prüft das Token noch einmal selbst"


def test_pruefen_meldet_und_startet_nichts(monkeypatch, tmp_path, capsys):
    _einstieg(monkeypatch, tmp_path)
    monkeypatch.setattr(live, "start", lambda: pytest.fail("darf nicht starten"))
    assert entry.main(["pruefen"]) == 2 and "docker compose run --rm einrichten" in capsys.readouterr().err
    _lege_modell(tmp_path, GROSS)
    _einstieg(monkeypatch, tmp_path, 15.6, 12)
    assert entry.main(["pruefen"]) == 0 and "Qwen3.5-9B" in capsys.readouterr().out


def test_ein_abgebrochenes_laden_heisst_nicht_falsche_pruefsumme_und_behaelt_den_anfang(monkeypatch, tmp_path, capsys):
    """Lauf 51042052115: Der Ladevorgang endete vorzeitig, der Einstieg meldete eine falsche Prüfsumme und löschte die Datei. Ein Abbruch von außen (zu wenig Speicher, Neustart) ist keine falsche Datei."""
    _einstieg(monkeypatch, tmp_path, 7.7, 7.7)

    def abgeschossen(argv, **kw):
        (tmp_path / KLEIN["datei"]).write_bytes(b"Anfang")
        return subprocess.CompletedProcess(argv, -9)

    monkeypatch.setattr(entry.subprocess, "run", abgeschossen)
    assert entry.main(["einrichten"]) == 4
    fehler = capsys.readouterr().err
    assert "abgebrochen" in fehler and "-9" in fehler and "Prüfsumme" not in fehler and (tmp_path / KLEIN["datei"]).read_bytes() == b"Anfang"


def test_einrichten_laedt_das_passende_modell_gepinnt_und_mit_pruefsumme(monkeypatch, tmp_path, capsys):
    """Der Ladeauftrag selbst ist hier ein Ersatz: er schreibt die Datei, die das echte Werkzeug laden würde."""
    aufrufe = []
    inhalt = b"Modell fuer den Test"
    for k, v in (("bytes", len(inhalt)), ("sha256", __import__("hashlib").sha256(inhalt).hexdigest())):
        monkeypatch.setitem(GROSS, k, v)
    _einstieg(monkeypatch, tmp_path, 15.6)

    def lade(daten, rc=0):
        def f(argv, **kw):
            aufrufe.append(argv)
            (tmp_path / GROSS["datei"]).write_bytes(daten)
            return subprocess.CompletedProcess(argv, rc)
        return f

    monkeypatch.setattr(entry.subprocess, "run", lade(b"etwas anderes, gleich"[: len(inhalt)]))
    assert entry.main(["einrichten"]) == 3 and not (tmp_path / GROSS["datei"]).exists(), "eine falsche Datei bleibt nicht liegen"
    monkeypatch.setattr(entry.subprocess, "run", lade(b"halb", 4))
    assert entry.main(["einrichten"]) == 4 and (tmp_path / GROSS["datei"]).exists() and "noch einmal" in capsys.readouterr().err, "ein abgebrochenes Laden setzt der nächste Aufruf fort"
    monkeypatch.setattr(entry.subprocess, "run", lade(inhalt))
    assert entry.main(["einrichten"]) == 0 and "docker compose up -d" in capsys.readouterr().out
    w = " ".join(aufrufe[-1]).replace("\\", "/")
    assert "tools/hf_fetch_pinned.py" in w and "--verify-sha" in w and f"--revision {GROSS['revision']}" in w and f"--pattern {GROSS['datei']}" in w and f"--repo {GROSS['repo']}" in w
    n = len(aufrufe)
    assert entry.main(["einrichten"]) == 0 and len(aufrufe) == n, "ein zweiter Aufruf lädt nichts"


# ---------------------------------------------------------------- Ersatz für den Modellserver: Start, Absturz, Rückfall

ERSATZ = """import json, os, signal, sys, http.server
from pathlib import Path
hier = Path(__file__).resolve().parent
grafik = os.environ.get("LLAMA_ARG_DEVICE") != "none" and (hier / "libggml-vulkan.so").exists()
if "--list-devices" in sys.argv:
    print((hier / "geraete.txt").read_text())
    raise SystemExit(int((hier / "abfrage.code").read_text()))
if "--help" in sys.argv or "--version" in sys.argv:
    print("--reasoning\\nversion: 1 (ersatz)")
    raise SystemExit(0)
with (hier / "starts.txt").open("a") as f:
    f.write(json.dumps([os.environ.get("LLAMA_ARG_DEVICE", ""), os.environ.get("VK_DRIVER_FILES", "")]) + "\\n")
if grafik or (hier / "immer_kaputt").exists():
    print("letzte Zeile vor dem Absturz", flush=True)
    os.kill(os.getpid(), signal.SIGSEGV)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"[]")
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""
INTEL = "Available devices:\n  Vulkan0: Intel(R) UHD Graphics 770 (ADL-S GT1) (15817 MiB, 14235 MiB free)\n"
LLVMPIPE = "Available devices:\n  Vulkan0: llvmpipe (LLVM 20.1.2, 256 bits) (15817 MiB, 15817 MiB free)\n"
KEINE = "Available devices:\n  (none)\n"


def _freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def ersatz(monkeypatch, tmp_path):
    """Der echte Einstieg und der echte Live-Start mit einem Ersatzprogramm statt des Modellservers und des Dienstes."""
    _einstieg(monkeypatch, tmp_path, VYVY_SERVER_BIN=str(tmp_path / "llama-server"))
    ersatzprogramm(tmp_path / "llama-server", ERSATZ)
    (tmp_path / "geraete.txt").write_text(INTEL)
    (tmp_path / "abfrage.code").write_text("0")
    monkeypatch.setattr(entry, "vorpruefung", lambda: "")
    monkeypatch.setattr(live, "ocr_bereit", lambda: True)
    monkeypatch.setattr(live, "modell_ok", lambda *a: True)
    monkeypatch.setattr(live, "_hat_dev_shm", lambda: False)
    monkeypatch.setattr(live.tempfile, "gettempdir", lambda: str(tmp_path))
    (tmp_path / KLEIN["datei"]).write_bytes(b"")
    monkeypatch.setitem(live.CFG["ports"], "modell", _freier_port())
    monkeypatch.setitem(live.CFG["ports"], "dienst", live.CFG["ports"]["modell"])  # die Gesundheit des „Dienstes“ beantwortet derselbe Ersatz
    echtes = subprocess.Popen
    monkeypatch.setattr(live.subprocess, "Popen", lambda argv, **kw: echtes([sys.executable, "-c", "import time; time.sleep(600)"] if "vyvy_core.dienst" in argv else argv, **{k: v for k, v in kw.items()}))
    alte = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    FERTIG.clear()
    monkeypatch.setenv("VYVY_PROFIL", "referenz")
    yield tmp_path
    FERTIG.set()
    for s, h in alte.items():
        signal.signal(s, h)
    for name in ("dienst", "modell"):
        live.stoppe(name)


def _starts(ordner: Path) -> list:
    return [json.loads(z) for z in (ordner / "starts.txt").read_text().splitlines()]


FERTIG = threading.Event()


def _wenn_es_laeuft(ordner: Path, starts: int, dann) -> None:
    """Ruft `dann` auf, sobald der Modellserver zum x-ten Mal gestartet ist und der Dienst dazu läuft; nie nach dem Ende des Tests."""
    def warte():
        while not FERTIG.wait(0.1):
            if (ordner / "starts.txt").exists() and len(_starts(ordner)) == starts and (live.HOME / "dienst.pid").exists():
                if not FERTIG.wait(0.5):
                    dann()
                return
    threading.Thread(target=warte, daemon=True).start()


def _beende() -> None:
    signal.raise_signal(signal.SIGTERM)  # an diesen Prozess; os.kill beendete ihn unter Windows ohne Behandlung


def test_ein_absturz_mit_grafik_faellt_genau_einmal_auf_die_cpu_zurueck_und_steht_in_einer_zeile(ersatz, capsys):
    (ersatz / "libggml-vulkan.so").write_bytes(b"")
    _wenn_es_laeuft(ersatz, 2, _beende)
    assert entry.main([]) == 0
    s = _starts(ersatz)
    assert [x[0] for x in s] == ["Vulkan0", "none"] and s[1][1], "der zweite Start lädt keinen Grafiktreiber mehr"
    zeilen = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Grafik:")]
    assert len([z for z in zeilen if "CPU" in z]) == 1 and "Intel" in zeilen[0], zeilen


def test_ein_absturz_ohne_grafik_beendet_den_container_statt_eine_halbe_stunde_zu_warten(ersatz, capsys):
    (ersatz / "libggml-vulkan.so").write_bytes(b"")
    (ersatz / "immer_kaputt").write_bytes(b"")
    t0 = time.monotonic()
    assert entry.main([]) == 1 and time.monotonic() - t0 < 60
    assert len(_starts(ersatz)) == 2, "einmal mit Grafik, einmal ohne, dann Schluss"
    assert "letzte Zeile vor dem Absturz" in capsys.readouterr().err


@pytest.mark.parametrize("ausgabe, code, grund", [(KEINE, 0, "kein nutzbares Grafikgerät"), (LLVMPIPE, 0, "Nachbildung"), (INTEL, 139, "abgestürzt")])
def test_ohne_echtes_geraet_startet_der_server_gleich_auf_der_cpu(ersatz, capsys, ausgabe, code, grund):
    (ersatz / "libggml-vulkan.so").write_bytes(b"")
    (ersatz / "geraete.txt").write_text(ausgabe)
    (ersatz / "abfrage.code").write_text(str(code))
    _wenn_es_laeuft(ersatz, 1, _beende)
    assert entry.main([]) == 0
    assert [x[0] for x in _starts(ersatz)] == ["none"]
    zeilen = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Grafik:")]
    assert len(zeilen) == 1 and grund in zeilen[0] and "CPU" in zeilen[0], zeilen


def test_neben_einem_echten_geraet_wird_die_nachbildung_nicht_benutzt(ersatz):
    (ersatz / "geraete.txt").write_text(LLVMPIPE + INTEL.splitlines()[1].replace("Vulkan0", "Vulkan1"))
    assert entry.grafik_geraete()[0] == [("Vulkan1", "Intel(R) UHD Graphics 770 (ADL-S GT1)")]


def test_fehlende_rechte_am_grafikgeraet_werden_benannt(ersatz, monkeypatch):
    (ersatz / "geraete.txt").write_text(KEINE)
    knoten = ersatz / "dri"
    knoten.mkdir()
    (knoten / "renderD128").write_bytes(b"")
    monkeypatch.setattr(entry, "GRAFIK_KNOTEN", knoten)
    assert "Rechte" not in entry.grafik_geraete()[1]
    monkeypatch.setattr(entry.os, "access", lambda *a: False)
    assert "Rechte" in entry.grafik_geraete()[1] and "VYVY_GRAFIK_GRUPPE" in entry.grafik_geraete()[1]


def test_ohne_die_grafikbibliothek_fragt_der_einstieg_nicht_nach_geraeten(ersatz, capsys):
    _wenn_es_laeuft(ersatz, 1, _beende)
    assert entry.main([]) == 0
    assert [x[0] for x in _starts(ersatz)] == [""] and "Grafik" not in capsys.readouterr().out


def test_stirbt_der_modellserver_im_betrieb_endet_der_container_und_das_ende_dauert_keine_minute(ersatz):
    """Ein beendeter Kindprozess bleibt bis zum Abholen in der Prozesstabelle stehen und galt als lebend: der Container lief ohne Modellserver weiter, und „docker stop“ brauchte im Lauf 51018185176 genau 60 s."""
    _wenn_es_laeuft(ersatz, 1, lambda: os.kill(int((live.HOME / "modell.pid").read_text()), getattr(signal, "SIGKILL", signal.SIGTERM)))  # Windows: beides beendet sofort
    t0 = time.monotonic()
    assert entry.main([]) == 1 and time.monotonic() - t0 < 25


# ---------------------------------------------------------------- Weiterleiter

@pytest.fixture()
def ziel():
    """Ein kleiner Server, der die Anfrage bis zum Ende des Sendens liest und mit Länge und Inhalt antwortet."""
    srv = socket.create_server(("127.0.0.1", 0))

    def bediene(c):
        with c:
            daten = b""
            while block := c.recv(65536):
                daten += block
            c.sendall(b"%d:" % len(daten) + daten)

    def laufe():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=bediene, args=(c,), daemon=True).start()

    threading.Thread(target=laufe, daemon=True).start()
    yield srv.getsockname()
    srv.close()


def _hin_und_zurueck(port: int, daten: bytes) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=20) as c:
        threading.Thread(target=lambda: (c.sendall(daten), c.shutdown(socket.SHUT_WR)), daemon=True).start()
        antwort = b""
        while block := c.recv(65536):
            antwort += block
    return antwort


def test_der_weiterleiter_reicht_bytes_unveraendert_durch_auch_gleichzeitig(ziel):
    port = weiterleiter.im_hintergrund(("127.0.0.1", 0), ziel)
    gross = bytes(range(256)) * 8192  # 2 MB, alle Bytewerte
    assert _hin_und_zurueck(port, gross) == b"%d:" % len(gross) + gross
    ergebnisse = {}
    faeden = [threading.Thread(target=lambda i=i: ergebnisse.update({i: _hin_und_zurueck(port, b"%d" % i * 1000)})) for i in range(20)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(20)
    assert ergebnisse == {i: b"%d:" % len(b"%d" % i * 1000) + b"%d" % i * 1000 for i in range(20)}


def test_eine_wartende_verbindung_ueberlebt_das_aufraeumen_des_speichers():
    """Lauf 51092451673: zwei von zwanzig Antworten kamen leer zurück. Hatte die Gegenstelle fertig gesendet, hielt niemand die laufende Verbindung fest, und Python räumte sie weg."""
    import gc

    srv, weiter = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def bediene():
        c, _ = srv.accept()
        with c:
            while c.recv(65536):
                pass
            weiter.wait(20)
            c.sendall(b"angekommen")

    threading.Thread(target=bediene, daemon=True).start()
    port = weiterleiter.im_hintergrund(("127.0.0.1", 0), srv.getsockname())
    antwort = []
    f = threading.Thread(target=lambda: antwort.append(_hin_und_zurueck(port, b"Frage")))
    f.start()
    for _ in range(10):
        time.sleep(0.05)
        gc.collect()
    weiter.set()
    f.join(20)
    srv.close()
    assert antwort == [b"angekommen"]


def test_die_seite_und_alle_aufrufe_laufen_durch_zwei_weiterleiter_wie_am_einzelplatz(tmp_path, capsys):
    import smoke
    from tests.test_vyvy_dienst import Modell, starte

    m = Modell()
    _, httpd, url = starte(m, tmp_path)
    try:
        innen = weiterleiter.im_hintergrund(("127.0.0.1", 0), ("127.0.0.1", int(url.rsplit(":", 1)[1])))
        aussen = weiterleiter.im_hintergrund(("127.0.0.1", 0), ("127.0.0.1", innen))
        assert smoke.main([f"http://127.0.0.1:{aussen}"]) == 0, capsys.readouterr().out
        with urllib.request.urlopen(f"http://127.0.0.1:{aussen}/", timeout=10) as r:
            assert r.read() == urllib.request.urlopen(url + "/", timeout=10).read()
    finally:
        httpd.shutdown()
        httpd.server_close()
        m.schliessen()


def test_der_weiterleiter_schliesst_ohne_ziel_die_verbindung_und_lebt_weiter(ziel):
    toter = _freier_port()
    port = weiterleiter.im_hintergrund(("127.0.0.1", 0), ("127.0.0.1", toter))
    assert _hin_und_zurueck(port, b"") == b""
    srv = socket.create_server(("127.0.0.1", toter))
    threading.Thread(target=lambda: srv.accept()[0].close(), daemon=True).start()
    assert _hin_und_zurueck(port, b"") == b""
    srv.close()
    with pytest.raises(OSError):
        weiterleiter.im_hintergrund(ziel, ziel)  # die Adresse ist belegt: der Start scheitert sichtbar


def test_der_weiterleiter_als_programm_protokolliert_nichts_und_endet_auf_sigterm(ziel):
    port = _freier_port()
    p = subprocess.Popen([sys.executable, str(DIENST / "weiterleiter.py"), f"127.0.0.1:{port}", f"127.0.0.1:{ziel[1]}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        for _ in range(100):
            try:
                assert _hin_und_zurueck(port, b"GEHEIM") == b"6:GEHEIM"
                break
            except ConnectionRefusedError:
                time.sleep(0.1)
        abbruch = socket.create_connection(("127.0.0.1", port))
        abbruch.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, __import__("struct").pack("ii", 1, 0))
        abbruch.sendall(b"weg")
        abbruch.close()  # ein Browser, der mitten in der Anfrage verschwindet
        time.sleep(0.3)
        p.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGTERM))  # Windows: Strg+Untbr an die eigene Prozessgruppe
        assert p.wait(10) == 0 and p.stdout.read() == b""
    finally:
        p.kill()
    quelle = (DIENST / "weiterleiter.py").read_text(encoding="utf-8")
    assert set(re.findall(r"^(?:import|from) (\w+)", quelle, re.M)) <= {"__future__", "asyncio", "contextlib", "queue", "signal", "sys", "threading"}, "nur Standardbibliothek, kein Protokoll"


def test_am_einzelplatz_bleibt_der_dienst_auf_der_loopback_adresse_und_der_einstieg_reicht_durch(monkeypatch, tmp_path):
    _einstieg(monkeypatch, tmp_path, VYVY_ADRESSE="")
    monkeypatch.setattr(entry, "vorpruefung", entry.adresse_mangel)
    gestartet = []
    monkeypatch.setattr(weiterleiter, "im_hintergrund", lambda *a: gestartet.append(a))
    monkeypatch.setattr(entry, "eigene_adresse", lambda: "172.20.0.2")
    monkeypatch.setattr(live, "start", lambda: 2)
    monkeypatch.setattr(live, "stop", lambda: 0)
    entry.main([])
    assert gestartet == [(("172.20.0.2", 8000), ("127.0.0.1", 8000))] and os.environ["VYVY_DIENST_HOST"] == "127.0.0.1"
    gestartet.clear()
    _einstieg(monkeypatch, tmp_path, **BOX)
    entry.main([])
    assert gestartet == [] and os.environ["VYVY_DIENST_HOST"] == "0.0.0.0"


def test_die_readme_nennt_die_befehle_fuer_beide_faelle_und_was_nicht_gemessen_ist():
    r = (ROOT / "README.md").read_text(encoding="utf-8").split("## Start mit Docker Compose", 1)[1].split("\n## ", 1)[0]
    for muss in ("docker compose build", "docker compose run --rm einrichten", "docker compose up -d", "VYVY_ADRESSE=", "VYVY_DIENST_TOKEN=", "http://127.0.0.1:8000/", "Docker Engine 28", "nicht gemessen", "compose.grafik.yaml"):
        assert muss in r, muss
    assert "HIER-EIN-LANGES-GEHEIMNIS" not in (ROOT / "README.md").read_text(encoding="utf-8")


def test_der_arbeitsablauf_prueft_compose_mit_echten_versuchen_statt_nur_der_konfiguration():
    auftrag = FLUSS.split("\n  compose:\n", 1)[1].split("\n  vulkan:\n", 1)[0]
    for muss in ("docker compose config", "docker compose run --rm einrichten", "docker compose up -d", "http://127.0.0.1:8000/health", "hostname -I", "create_connection", "docker compose down", "kill -9", "/cache"):
        assert muss in auftrag, muss
    assert "secrets." not in auftrag and "VYVY_PROFIL=referenz" in FLUSS
