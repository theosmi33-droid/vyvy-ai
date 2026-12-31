"""tools/lizenztexte.py: die Texte aller mitgelieferten Bestandteile werden eingesammelt, Fehlendes und abweichende Lizenzen fallen auf (Kriterium 4.1)."""

import hashlib
import io
import json
import sys
import tarfile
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
    # die Quelle von llama.cpp, die Rust-Bausteine (Netz) und das Windows-Paket gibt es nur im Arbeitsablauf lizenztexte.yml
    assert [x for x in b["offen"] if not (x.startswith("llama.cpp:") or x.endswith("nicht eingesammelt"))] == []
    # DarkGarden (GPL) liegt nur in einer Umgebung, in der tools/schriften_beschneiden.py nicht gelaufen ist; bei der Auslieferung muss der Fund verschwunden sein
    assert [x for x in b["unerklaert"] if "DarkGarden" not in x] == []


def _tar(dateien: dict[str, str]) -> bytes:
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w:gz") as tar:
        for name, inhalt in dateien.items():
            info = tarfile.TarInfo(name)
            info.size = len(inhalt.encode())
            tar.addfile(info, io.BytesIO(inhalt.encode()))
    return puffer.getvalue()


def _rust(tmp_path: Path, **extra) -> dict:
    site = tmp_path / "site"
    fassung = "a" * 40
    binaer = f"x/index.crates.io-0123abcd/mit-1.0.0/src/lib.rs /rustc/{fassung}/library/core x/index.crates.io-0123abcd/fremd-2.0.0/src/lib.rs"
    _paket(site, "rostig", {"INFO/licenses/LICENSE": "MIT License\n", "INFO/licenses/LICENSE.APACHE": APACHE, "rostig/_rust.so": binaer})
    kisten = {"mit": ("MIT", {"LICENSE": "MIT License\nCopyright (c) Kiste\n"}), "doppelt": ("MIT/Apache-2.0", {}), "nurmit": ("MIT", {}),
              "streng": ("MPL-2.0", {"LICENSE": "Text\n"})}
    netz, lock = {}, 'version = 4\n[[package]]\nname = "rostig"\nversion = "1.0"\n'
    for name, (lizenz, dateien) in kisten.items():
        daten = _tar({f"{name}-1.0.0/{n}": t for n, t in {"Cargo.toml": f'[package]\nname = "{name}"\nlicense = "{lizenz}"\n', "src/license.rs": "kein Text", **dateien}.items()})
        netz[f"https://static.crates.io/crates/{name}/{name}-1.0.0.crate"] = daten
        lock += f'[[package]]\nname = "{name}"\nversion = "1.0.0"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\nchecksum = "{hashlib.sha256(daten).hexdigest()}"\n'
    sdist = _tar({"rostig-1.0/Cargo.lock": lock})
    netz["https://pypi.org/pypi/rostig/1.0/json"] = json.dumps({"urls": [{"packagetype": "sdist", "url": "sdist", "digests": {"sha256": hashlib.sha256(sdist).hexdigest()}}]}).encode()
    netz["sdist"] = sdist
    for n, inhalt in {"LICENSE-APACHE": APACHE, "LICENSE-MIT": "MIT License\n", "COPYRIGHT": "Rust\n", "library/compiler-builtins/LICENSE.txt": "MIT\n", "library/Cargo.lock": "version = 4\n"}.items():
        netz[L.RUST_QUELLE.format(fassung, n)] = inhalt.encode()
    umfang = {"pakete": {"rostig": {"lizenz": "MIT"}}, "rust_bausteine": ["rostig"], **extra}
    return L.sammle(tmp_path / "aus", umfang, suchpfad=[str(site)], wurzel=tmp_path, holer=netz.__getitem__, plattform="linux")


def test_rust_bausteine_texte_und_luecken(tmp_path):
    b = _rust(tmp_path)
    k = next(x for x in b["komponenten"] if x["komponente"] == "Rust-Bausteine in rostig")
    assert {t["quelle"] for t in k["texte"]} == {"mit-1.0.0/LICENSE", "streng-1.0.0/LICENSE", "Apache-2.0-Volltext für Kisten ohne eigene Textdatei.txt"}
    assert k["apache_gewaehlt_ohne_eigene_datei"] == ["doppelt-1.0.0"]
    assert [x for x in b["offen"] if "Vyvy" not in x] == ["Rust-Bausteine in rostig: nurmit-1.0.0 (MIT) bringt keinen Lizenztext mit und erlaubt nicht wahlweise Apache-2.0",
                                                          "Rust-Bausteine in rostig: fremd-2.0.0 steckt in der fertigen Datei, steht aber in keiner Cargo.lock"]
    assert b["unerklaert"] == ["Rust-Bausteine in rostig: MPL in Stückliste: streng (MPL-2.0)"]


def test_erklaerte_kiste_ohne_text_und_erklaerung_nur_fuer_die_genannte_datei(tmp_path):
    b = _rust(tmp_path, rust_ohne_text=[{"kiste": "nurmit", "grund": "kein Text im Paket"}],
              lizenzfunde_erklaert=[{"komponente": "Rust-Bausteine in rostig", "kennung": "MPL", "datei": "Stückliste: anders *", "erklaerung": "gilt nur dort"}])
    assert not [x for x in b["offen"] if "nurmit" in x]
    assert len(b["unerklaert"]) == 1


def test_das_windows_paket_wird_je_bestandteil_gesammelt(tmp_path):
    inst = tmp_path / "installed"
    (inst / "vcpkg" / "info").mkdir(parents=True)
    for name, text in (("tesseract", "Apache License\n"), ("zlib", "zlib\n")):
        (inst / "vcpkg" / "info" / f"{name}_1.0_x64-windows-static.list").write_text("", encoding="utf-8")
        (inst / "x64-windows-static" / "share" / name).mkdir(parents=True)
        (inst / "x64-windows-static" / "share" / name / "copyright").write_text(text, encoding="utf-8")
    vorgabe = {"triplet": "x64-windows-static", "bestandteile": ["tesseract"]}
    b = L.sammle(tmp_path / "aus", {"windows_tesseract": vorgabe}, suchpfad=[str(tmp_path)], wurzel=tmp_path, vcpkg=inst)
    assert [k["komponente"] for k in b["komponenten"][1:]] == ["tesseract für Windows: tesseract", "tesseract für Windows: zlib"]
    assert [x for x in b["offen"] if "Windows" in x] == ["tesseract für Windows: Bestandteile weichen ab, zusätzlich ['zlib'], fehlt []"]


def test_windows_pflichtangaben_ijg_und_microsoft_laufzeit(tmp_path):
    echt = json.loads((L.ROOT / "core" / "lieferumfang.json").read_text(encoding="utf-8"))["windows_tesseract"]
    inst = tmp_path / "installed"
    (inst / "vcpkg" / "info").mkdir(parents=True)
    (inst / "vcpkg" / "info" / f"libjpeg-turbo_1.0_{echt['triplet']}.list").write_text("", encoding="utf-8")
    (inst / echt["triplet"] / "share" / "libjpeg-turbo").mkdir(parents=True)
    (inst / echt["triplet"] / "share" / "libjpeg-turbo" / "copyright").write_text("BSD\n", encoding="utf-8")
    paket = tmp_path / "paket"
    for datei in ("texterkennung/vcruntime140.dll", "pakete/x.libs/msvcp140-a4c2229b.dll", "pakete/x.libs/anderes.dll"):
        (paket / datei).parent.mkdir(parents=True, exist_ok=True)
        (paket / datei).write_bytes(datei.encode())
    vorgabe = {**echt, "bestandteile": ["libjpeg-turbo"]}
    b = L.sammle(tmp_path / "aus", {"windows_tesseract": vorgabe}, suchpfad=[str(tmp_path)], vcpkg=inst, paket_ordner=paket)
    assert not [x for x in b["offen"] if "Windows" in x or "Microsoft" in x]
    alles = (tmp_path / "aus" / "LIZENZTEXTE.txt").read_text(encoding="utf-8")
    assert "This software is based in part on the work of the Independent JPEG Group." in alles and "NO WARRANTY" in alles
    assert "Microsoft Corporation" in alles and "texterkennung/vcruntime140.dll  " in alles and "msvcp140-a4c2229b.dll" in alles and "anderes.dll" not in alles
    ohne = L.sammle(tmp_path / "aus2", {"windows_tesseract": {**vorgabe, "hinweise": {"libjpeg-turbo": "core/fehlt.txt"}}}, suchpfad=[str(tmp_path)], vcpkg=inst, paket_ordner=tmp_path / "leer")
    assert len([x for x in ohne["offen"] if "Windows" in x or "Microsoft" in x]) == 2


def test_die_microsoft_laufzeit_kommt_unveraendert_aus_vc_redist(tmp_path):
    import paket_windows as P

    redist = tmp_path / "Microsoft.VC143.CRT"
    redist.mkdir()
    for name in ("vcruntime140.dll", "msvcp140.dll", "concrt140.dll"):
        (redist / name).write_bytes(name.encode())
    (tmp_path / "bau").mkdir()
    braucht = {"tesseract.exe": ["KERNEL32.dll", "MSVCP140.dll"], "msvcp140.dll": ["VCRUNTIME140.dll"], "vcruntime140.dll": []}
    dabei = P.laufzeit_beilegen(tmp_path / "bau" / "tesseract.exe", [redist], lambda d: braucht[d.name])
    assert dabei == ["msvcp140.dll", "vcruntime140.dll"]
    assert sorted(p.name for p in (tmp_path / "bau").iterdir()) == dabei
    for fehlt in (["VCOMP140.dll"], ["KERNEL32.dll"]):
        with pytest.raises(SystemExit):
            P.laufzeit_beilegen(tmp_path / "bau" / "tesseract.exe", [redist], lambda d: fehlt)


def test_der_llvm_zusatz_ist_kein_fund_jede_andere_nennung_bleibt_einer():
    zusatz = ("In addition, if you combine or link compiled forms of this Software with software that is licensed under the GPLv2 (\"Combined Software\") and if a court\n"
              "determines a conflict, you may waive such Section(s), but only in their entirety and only with respect to the Combined Software.")
    assert L.kennungen(APACHE + zusatz, L.COPYLEFT) == []
    assert L.kennungen(zusatz + "\nThis file is licensed under the GPLv2.", L.COPYLEFT) == ["GPL"]
