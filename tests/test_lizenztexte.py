"""tools/lizenztexte.py: die Texte aller mitgelieferten Bestandteile werden eingesammelt, Fehlendes und abweichende Lizenzen fallen auf (Kriterium 4.1)."""

import json
import sys
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import lizenztexte as L  # noqa: E402

APACHE = "Apache License\nVersion 2.0, January 2004\n...\nEND OF TERMS AND CONDITIONS\n"


def _paket(site: Path, name: str, dateien: dict[str, str]) -> None:
    info = f"{name}-1.0.dist-info"
    alle = {f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n", **{k.replace("INFO", info): v for k, v in dateien.items()}}
    for pfad, inhalt in alle.items():
        (site / pfad).parent.mkdir(parents=True, exist_ok=True)
        (site / pfad).write_text(inhalt, encoding="utf-8")
    (site / info / "RECORD").write_text("".join(f"{p},,\n" for p in alle), encoding="utf-8")


def _sammle(tmp_path: Path, **extra) -> dict:
    site, wurzel = tmp_path / "site", tmp_path / "wurzel"
    _paket(site, "gut", {"INFO/licenses/LICENSE": "MIT License\nCopyright (c) Beispiel\n", "INFO/licenses/LICENSE.APACHE": APACHE, "gut.libs/libfoo-1.so.2": "x",
                         "INFO/sboms/a.cdx.json": json.dumps({"metadata": {"tools": [{"name": "certifi", "licenses": [{"license": {"id": "MPL-2.0"}}]}]},
                                                              "components": [{"name": "wahl", "licenses": [{"expression": "Apache-2.0 OR GPL-2.0-only"}]},
                                                                             {"name": "streng", "licenses": [{"license": {"id": "MPL-2.0"}}]}]})})
    _paket(site, "Ohne_Text", {"INFO/AUTHORS": "Jemand\n", "ohne/__init__.py": ""})
    _paket(site, "kopiert", {"kopiert/COPYING": "GNU Lesser General Public\n   License, version 2.1\n"})
    wurzel.mkdir()
    (wurzel / "LICENSE").write_text("GNU AFFERO GENERAL PUBLIC LICENSE\n", encoding="utf-8")
    umfang = {"pakete": {n: {"lizenz": "MIT"} for n in ("gut", "ohne-text", "kopiert", "fehlt")}, "modelle": [{"name": "Modell", "lizenz": "Apache-2.0", "revision": "r1"}], **extra}
    return L.sammle(tmp_path / "aus", umfang, suchpfad=[str(site)], wurzel=wurzel)


def test_texte_werden_eingesammelt_und_zusammengefuegt(tmp_path):
    b = _sammle(tmp_path)
    k = {x["komponente"]: x for x in b["komponenten"]}
    assert {"licenses/LICENSE", "licenses/LICENSE.APACHE", "sboms/a.cdx.json"} == {t["quelle"] for t in k["gut"]["texte"]}
    assert k["gut"]["eingebundene_bibliotheken"] == ["gut.libs/libfoo-1.so.2"]
    assert [t["quelle"] for t in k["Modell"]["texte"]] == ["Apache-2.0-Volltext aus gut"]
    alles = (tmp_path / "aus" / "LIZENZTEXTE.txt").read_text(encoding="utf-8")
    assert "Copyright (c) Beispiel" in alles and "GNU AFFERO" in alles and "certifi" not in alles
    assert json.loads((tmp_path / "aus" / "verzeichnis.json").read_text(encoding="utf-8"))["offen"] == b["offen"]


def test_fehlende_texte_und_copyleft_fallen_auf(tmp_path):
    b = _sammle(tmp_path, mitgebrachte_teile=[{"in": "gut", "teil": "Schrift", "text": "vera*"}])
    assert b["offen"] == ["ohne-text: kein Lizenztext gefunden", "fehlt: kein Lizenztext gefunden", "Schrift (in gut): Text vera* fehlt"]
    funde = {(f["komponente"], f["kennung"]) for f in b["copyleft_funde"]}
    assert funde == {("kopiert", "LGPL"), ("gut", "MPL")}  # die Wahlmöglichkeit mit OR und die Werkzeugangabe der Stückliste zählen nicht, der eigene Code auch nicht
    assert len(b["unerklaert"]) == 2


def test_eine_erklaerung_gilt_je_bestandteil_und_kennung(tmp_path):
    b = _sammle(tmp_path, lizenzfunde_erklaert=[{"komponente": "kopiert", "kennung": "LGPL", "erklaerung": "geprüft"}])
    assert b["unerklaert"] == ["gut: MPL in Stückliste: streng (MPL-2.0)"]


def test_die_installierten_pakete_haben_texte_und_nur_erklaerte_funde(tmp_path):
    umfang = json.loads((ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))
    da = {L.normal(d.metadata["Name"]) for d in metadata.distributions()}
    fehlt = [n for n in umfang["pakete"] if L.normal(n) not in da]
    if fehlt:
        pytest.skip(f"hier nicht installiert: {fehlt}")
    b = L.sammle(tmp_path / "aus", umfang)
    assert [x for x in b["offen"] if not x.startswith("llama.cpp:")] == []  # dessen Quelle liegt nur im Arbeitsablauf lizenztexte.yml vor
    # DarkGarden (GPL) liegt nur in einer Umgebung, in der tools/schriften_beschneiden.py nicht gelaufen ist; bei der Auslieferung muss der Fund verschwunden sein
    assert [x for x in b["unerklaert"] if "DarkGarden" not in x] == []
