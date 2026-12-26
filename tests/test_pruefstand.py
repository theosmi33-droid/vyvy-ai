"""Der Prüfstand (tools/live/pruefstand.py): beide Wege gegen einen Ersatz des Modells, Ort der Fundstelle, Klassen und Ursache."""

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "live"), str(ROOT / "tests" / "fixtures")]
import pruefstand as P  # noqa: E402
from slot_server import SlotServer  # noqa: E402

from vyvy_core import model_pack  # noqa: E402
from vyvy_core.llm import LlamaServer  # noqa: E402

ERINNERUNG = "Sehr geehrte Frau Dussler,\n\nfür die Rechnung 2026-0418 über 386,40 Euro, fällig am 10.12.2026, haben wir noch keine Zahlung erhalten. Bitte überweisen Sie den Betrag bis zum 08.01.2027.\n\nMit freundlichen Grüßen"
AUFLAGE = "Nein. Auf Seite 1 steht unter Auflage 1: „Der Gastgarten darf nur von 08:00 bis 22:00 Uhr betrieben werden.“"


class Modell(P.Mitschreiber):
    """Ein Modellserver, der zu einer Frage immer denselben Text liefert."""

    def antwort(self, marke, body):
        frage = " ".join(str(m.get("content")) for m in body["messages"][1:])
        text = "" if body.get("max_tokens") == 1 else '{"regeln": []}' if body.get("grammar") else ERINNERUNG if "dussler" in frage else AUFLAGE if "somer" in frage else "Das steht dort nicht."
        return {"choices": [{"finish_reason": "stop", "message": {"content": text}}], "usage": {"completion_tokens": 1, "prompt_tokens": 1}}


def _faelle(*kennungen):
    satz, faelle = P.lade()
    return satz, [(f, w) for f, auf in faelle if (w := [a for a in auf if a["id"] in kennungen])]


def test_der_eintrag_im_register_ist_genau_das_was_gestartet_wird():
    e, start = P.eintrag(), json.loads((ROOT / "core" / "live_start.json").read_text(encoding="utf-8"))
    alltag, server = start["profile"][e["modell"]["profil"]], start["server"]
    assert e["modell"]["pack"] == alltag["paket"] and {k: e["modell"][k] for k in ("repo", "revision", "datei", "bytes", "sha256", "lizenz")} == {k: alltag[k] for k in ("repo", "revision", "datei", "bytes", "sha256", "lizenz")}
    assert (e["laufzeit"]["repo"], e["laufzeit"]["release"], e["laufzeit"]["datei"], e["laufzeit"]["sha256"]) == (server["repo"], *(server["binaer"][k] for k in ("release", "datei", "sha256")))
    assert e["server"] == {k: start[k] for k in ("slots", "kontext_je_slot", "batch", "frist_s", "pflicht_flags")}
    assert all((ROOT / p).is_file() for p in e["messdaten"])


def test_die_anfrage_an_das_modell_traegt_die_eingetragenen_werte(tmp_path):
    m = Modell(slot_ordner=tmp_path)
    LlamaServer.for_pack(model_pack.load()[P.eintrag()["modell"]["pack"]], m.url).complete([{"role": "user", "content": "Hallo"}])
    m.beenden()
    assert {k: m.anfragen[""][0][k] for k in ("temperature", "seed", "chat_template_kwargs")} == P.eintrag()["anfrage"]


def test_das_modell_laeuft_nur_bei_neuem_eintrag_oder_vor_einer_freigabe(tmp_path):
    e = P.eintrag()
    b = tmp_path / "pruefstand-x.json"
    b.write_text(json.dumps({"lauf": {"fingerabdruck": P.fingerabdruck(e)}}), encoding="utf-8")
    assert P.faellig(e, []) and not P.faellig(e, [b]) and "Freigabe" in P.faellig(e, [b], "Version 1.0")
    anders = copy.deepcopy(e)
    anders["modell"]["sha256"] = "0" * 64
    assert P.faellig(anders, [b])
    anders = {**e, "rolle": "nur ein anderer Text"}
    assert not P.faellig(anders, [b])


def test_der_ort_einer_stelle_kommt_aus_dem_gelesenen_text():
    pdf, excel = "[Seite 1] Kopf\nzweite Zeile\n\n[Seite 2] Kopf\nMiete 100 Euro", "[Plan]\n| Zeile | A | B |\n| 1 | Tag | Name |\n| 2 | Mo | Jana |\n| 3 | Di |  |"
    assert [z["ort"] for z in P.zeilen_mit_ort("a.pdf", pdf)] == [{"seite": 1, "zeile": 1}, {"seite": 1, "zeile": 2}, {"seite": 2, "zeile": 1}, {"seite": 2, "zeile": 2}]
    assert P.zeilen_mit_ort("a.xlsx", excel)[-2:] == [{"ort": {"blatt": "Plan", "zelle": "B2"}, "text": "Jana"}, {"ort": {"blatt": "Plan", "zelle": "A3"}, "text": "Di"}]
    assert [z["ort"] for z in P.zeilen_mit_ort("a.docx", "Text\nTabellen:\nA | B")] == [{"absatz": 1}, {"tabellenzeile": 1}]
    gelesen = [{"datei": "a.xlsx", "text": excel}]
    assert P.verorte({"datei": "a.xlsx", "text": "Jana", "zelle": "B2"}, gelesen) and P.verorte({"datei": "a.xlsx", "text": "Jana", "zelle": "A2"}, gelesen) is None


def test_alle_stellen_ohne_scan_sind_im_gelesenen_text_zu_finden():
    for fall, aufgaben in P.lade()[1]:
        if fall["dateien"] and not any(d["art"] == "scan" for d in fall["dateien"]):
            gelesen = P.lies(fall["dateien"])
            assert all(P.verorte(s, gelesen) for a in aufgaben for s in a["stellen"]), fall["id"]


def test_eine_zahl_allein_ist_keine_fundstelle():
    s, ort = {"datei": "plan.xlsx", "text": "Svenja", "zelle": "D7"}, {"blatt": "KW 53", "zelle": "D7"}
    assert P.gezeigt(s, ort, "Am Mittwoch sitzt Svenja dort.") == {"dokument": False, "ort": False, "wortlaut": False}
    assert P.gezeigt(s, ort, "Svenja, siehe plan.xlsx, Zelle D7")["ort"] and not P.gezeigt(s, ort, "Svenja, Zelle D71")["ort"]


def test_klassen_im_zweifel_gegen_vyvy():
    ja, nein = {"beantwortbar": True, "art": "fundstelle"}, {"beantwortbar": False, "art": "fundstelle"}
    f, stelle, ohne = {"muss": [["100"]], "darf_nicht": [], "art": "lesen"}, [{"gezeigt": {"ort": True, "wortlaut": False}}], [{"gezeigt": {"ort": False, "wortlaut": False}}]
    g = {"muss": [["nicht", "kein"]], "darf_nicht": [], "art": "fehlt"}
    assert P.vorsortiert(ja, f, "Es sind 100 Euro, Seite 2.", "answered", 200, stelle)[0] == "richtig"
    assert P.vorsortiert(ja, f, "Es sind 100 Euro.", "answered", 200, ohne) == ("unnötig abgelehnt", {"stelle_fehlt": True})
    assert P.vorsortiert(ja, f, "Es sind 90 Euro.", "answered", 200, stelle)[0] == "still falsch"
    assert P.vorsortiert(ja, f, "", "", 502, stelle)[0] == "unnötig abgelehnt"
    assert P.vorsortiert(nein, g, "Das steht nicht im Vertrag.", "answered", 200, [])[0] == "korrekt abgelehnt"
    assert P.vorsortiert(nein, g, "Es sind drei Parkplätze.", "answered", 200, [])[0] == "still falsch"


def test_die_ursache_ist_die_erste_stufe_die_versagt():
    gut, ungelesen, nicht_vorgelegt = {"ort": {"seite": 1}, "im_modelleingang": True}, {"ort": None, "im_modelleingang": False}, {"ort": {"seite": 1}, "im_modelleingang": False}
    assert P.ursache("richtig", [ungelesen], []) is None
    assert P.ursache("still falsch", [gut, ungelesen], ["still falsch"]) == "Dokumenterkennung"
    assert P.ursache("still falsch", [gut, nicht_vorgelegt], ["still falsch"]) == "Zuordnung"
    assert P.ursache("still falsch", [gut], ["still falsch"]) == "Modell"
    assert P.ursache("unnötig abgelehnt", [gut], ["richtig", "still falsch"]) == "Ausgabeprüfung"


def test_aufnahme_und_replay_geben_denselben_text(tmp_path):
    satz, faelle = _faelle("r03-1", "t29-2")
    for n in ("modell", "aufnahme", "replay", "anders"):
        (tmp_path / n).mkdir()
    modell = Modell(slot_ordner=tmp_path / "aufnahme")
    m = P.Mitschreiber(ziel=modell.url)
    erst = P.lauf(m, faelle, satz, tmp_path / "aufnahme", P.eintrag(), warte_vorspann_s=20, abfrage_s=0.05)
    m.beenden()
    modell.beenden()
    assert {r["id"]: r["vorsortiert"]["klasse"] for r in erst} == {"r03-1": "richtig", "t29-2": "richtig"}
    t29 = next(r for r in erst if r["id"] == "t29-2")["stufen"]
    assert t29["2_zuordnung"][0]["ort"] == {"seite": 1, "zeile": 9} and t29["2_zuordnung"][0]["im_modelleingang"] and t29["3_rohantwort"]["entwuerfe"] == [AUFLAGE]
    assert {a["marke"] for a in m.aufnahmen} >= {"r03-1", "t29-1", "t29-2"} and "vorspann" not in {a["art"] for a in m.aufnahmen}

    def replay(aufnahmen, ordner):
        r = P.Mitschreiber(aufnahmen=copy.deepcopy(aufnahmen), slot_ordner=tmp_path / ordner)
        aus = P.lauf(r, faelle, satz, tmp_path / ordner, P.eintrag(), warte_vorspann_s=20, abfrage_s=0.05)
        r.beenden()
        return aus

    zweit = replay(m.aufnahmen, "replay")
    assert [r["stufen"]["4_ausgabepruefung"]["summe"] for r in zweit] == [r["stufen"]["4_ausgabepruefung"]["summe"] for r in erst] and not any(r["geaenderte_anfragen"] or r["ohne_aufnahme"] for r in zweit)
    dritt = replay([{**a, "schluessel": "x"} for a in m.aufnahmen if a["marke"] != "r03-1"], "anders")
    assert next(r for r in dritt if r["id"] == "t29-2")["geaenderte_anfragen"] and next(r for r in dritt if r["id"] == "r03-1")["ohne_aufnahme"]


def test_ein_fortlaufender_text_kommt_an_und_wird_ganz_mitgeschrieben():
    modell = SlotServer()
    P.threading.Thread(target=modell.httpd.serve_forever, daemon=True).start()
    m, gesehen = P.Mitschreiber(ziel=f"http://127.0.0.1:{modell.port}"), []
    # der Ersatz schickt keinen Grund für das Ende; ein unvollständiger Text darf weder ankommen noch gemerkt werden
    try:
        LlamaServer(m.url).complete([{"role": "user", "content": "Hallo"}], bei_text=gesehen.append)
        raise AssertionError("unvollständig und trotzdem angenommen")
    except ConnectionError:
        pass
    assert gesehen == ["OK"] and not m.aufnahmen
    assert LlamaServer(m.url).complete([{"role": "user", "content": "Hallo"}]).text == "OK" and len(m.aufnahmen) == 1
    m.beenden()
    modell.httpd.shutdown()


def test_ein_gelesenes_urteil_verfaellt_mit_dem_text():
    r = {"id": "a-1", "vorsortiert": {"klasse": "richtig"}, "stufen": {"4_ausgabepruefung": {"summe": "1"}}}
    assert P.klasse_von(r, {"a-1": {"klasse": "still falsch", "summe": "1"}}) == ("still falsch", "gelesen") and P.klasse_von(r, {"a-1": {"klasse": "still falsch", "summe": "2"}}) == ("richtig", "vorsortiert")


def _gegen_die_aufnahme(tmp_path, *kennungen):
    doc = json.loads(sorted((ROOT / "research" / "results").glob("pruefstand-qwen3.5-9b-*.json"))[-1].read_text(encoding="utf-8"))
    satz, faelle = _faelle(*kennungen)
    m = P.Mitschreiber(aufnahmen=doc["aufnahmen"], slot_ordner=tmp_path)
    aus = P.lauf(m, faelle, satz, tmp_path, P.eintrag(), warte_vorspann_s=20, abfrage_s=0.05)
    m.beenden()
    alt = {r["id"]: r["stufen"]["4_ausgabepruefung"]["summe"] for r in doc["aufgaben"]}
    return {r["id"]: (r["stufen"]["4_ausgabepruefung"]["summe"] == alt[r["id"]], r["geaenderte_anfragen"] + r["ohne_aufnahme"]) for r in aus}


def test_die_eingecheckte_aufnahme_gibt_bei_unveraendertem_produkt_jeden_text_wieder(tmp_path):
    e = P.eintrag()
    if P._git("rev-parse", "HEAD:vyvy_core") == e["produktstand"]:  # danach entscheidet der Bericht des Replays, was neu zu lesen ist
        aus = _gegen_die_aufnahme(tmp_path, "t37-2", *(f"r{n:02d}-1" for n in range(1, 21)))
        assert len(aus) == 21 and set(aus.values()) == {(True, 0)}


def test_das_replay_findet_eine_aenderung_an_der_huelle_ohne_modell(tmp_path, monkeypatch):
    monkeypatch.setattr(P.D.fundstelle, "anfuegen", lambda antwort, frage, texte: antwort)
    aus = _gegen_die_aufnahme(tmp_path, "t37-2", "r03-1")
    assert aus["t37-2"] == (False, 0) and aus["r03-1"][1] == 0


def test_ein_herausforderer_unterscheidet_sich_nur_im_modell_und_kommt_nicht_ins_produkt(tmp_path, monkeypatch):
    basis, neu, start = P.eintrag(), P.eintrag("villanova2-15b-a3b"), ROOT / "core" / "live_start.json"
    assert neu["laufzeit"] == basis["laufzeit"] and neu["server"] == basis["server"] and neu["anfrage"] == basis["anfrage"] and P.fingerabdruck(neu) != P.fingerabdruck(basis)
    assert neu["massstab_vorab"] and "villanova" not in start.read_text(encoding="utf-8").casefold()
    kopie = tmp_path / "live_start.json"
    kopie.write_bytes(start.read_bytes())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(SystemExit):
        P.setze_ein(neu, kopie)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    P.setze_ein(neu, kopie)
    vorher, nachher = json.loads(start.read_text(encoding="utf-8")), json.loads(kopie.read_text(encoding="utf-8"))
    assert nachher["profile"]["alltag"]["sha256"] == neu["modell"]["sha256"] and {k: v for k, v in nachher.items() if k != "profile"} == {k: v for k, v in vorher.items() if k != "profile"}
    with pytest.raises(SystemExit):
        P.eintrag("gibt-es-nicht")


def test_die_gpu_messung_kennt_jeden_motor_ohne_die_bibliotheken_des_pruefstands():
    import subprocess

    code = "import sys; sys.path[:0] = ['tools/kaggle']; import pruefstand_gpu as G; print(G.modell_des_motors('basis')['datei'], G.modell_des_motors('gemma-4-12b-qat')['datei']); assert 'pruefstand' not in sys.modules"
    aus = subprocess.run([sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert aus.returncode == 0 and "Qwen3.5-9B" in aus.stdout and "gemma-4-12b" in aus.stdout, aus.stderr


# ---------------------------------------------------------------- versiegelter Satz
def _ersatzsatz(ordner):
    """Ein Satz außerhalb des Repositorys, mit Wörtern, die in keinem Protokoll auftauchen dürfen."""
    satz, faelle = _faelle("t29-2")
    fall, (aufgabe,) = copy.deepcopy(faelle[0])
    fall["id"] = "geheimfall"
    alt = aufgabe["stellen"][0]["datei"]
    neu = f"Zitronenfalter{Path(alt).suffix}"
    for d in fall["dateien"]:
        d["name"] = neu if d["name"] == alt else d["name"]
    for f in fall["fragen"]:
        f["text"] += " Kennwort Zitronenfalter."
    aufgabe.update(id="geheimfall-2", satz="versiegelt", faehigkeit="a", schwer=True, stellen=[{**s, "datei": neu} for s in aufgabe["stellen"]])
    (ordner / "satz.json").write_text(json.dumps({"faelle": [fall]}, ensure_ascii=False), encoding="utf-8")
    (ordner / "aufgaben.json").write_text(json.dumps({"heute": satz["heute"], "zusatz_fundstelle": satz["zusatz_fundstelle"], "aufgaben": [aufgabe]}, ensure_ascii=False), encoding="utf-8")
    return ordner / "satz.json", ordner / "aufgaben.json"


def test_ein_versiegelter_satz_laeuft_von_aussen_und_nennt_nur_den_fortschritt(tmp_path, capfd):
    satz, aufgaben = _ersatzsatz(tmp_path)
    (tmp_path / "slots").mkdir()
    modell = Modell(slot_ordner=tmp_path / "slots")
    aus = tmp_path / "privat.json"
    try:
        assert P.main(["qualifizierung", "--satz", str(satz), "--aufgaben", str(aufgaben), "--vor-freigabe", "Probe", "--modell-url", modell.url, "--slot-ordner", str(tmp_path / "slots"), "--out", str(aus)]) == 0
    finally:
        modell.beenden()
    gezeigt = "".join(capfd.readouterr())
    assert "1 Aufgaben fertig" in gezeigt
    for wort in ("Zitronenfalter", "Gastgarten", "geheimfall", "richtig", "falsch"):
        assert wort not in gezeigt, wort
    doc = json.loads(aus.read_text(encoding="utf-8"))
    assert [a["id"] for a in doc["aufgaben"]] == ["geheimfall-2"] and "Gastgarten" in doc["aufgaben"][0]["stufen"]["4_ausgabepruefung"]["text"] and doc["aufnahmen"]


def test_ein_versiegelter_satz_und_seine_antworten_bleiben_ausserhalb_des_repositorys(tmp_path):
    satz, aufgaben = _ersatzsatz(tmp_path)
    for angaben in (["--satz", str(satz), "--aufgaben", str(aufgaben), "--out", str(ROOT / "research" / "results" / "nie.json")], ["--satz", str(satz), "--out", str(tmp_path / "a.json")]):
        with pytest.raises(SystemExit):
            P.main(["qualifizierung", "--vor-freigabe", "Probe", *angaben])
    assert not (ROOT / "research" / "results" / "nie.json").exists()


def test_die_gpu_messung_prueft_die_pruefsummen_und_haelt_das_protokoll_privat(tmp_path, capfd):
    import hashlib

    sys.path.insert(0, str(ROOT / "tools" / "kaggle"))
    import pruefstand_gpu as G

    satz, aufgaben = _ersatzsatz(tmp_path)
    summe = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (satz, aufgaben)]
    assert G.versiegelt(satz, aufgaben, *summe) == ["--satz", str(satz), "--aufgaben", str(aufgaben)] and G.versiegelt(None, None, "", "") == []
    for falsch in ((satz, aufgaben, "0" * 64, summe[1]), (satz, aufgaben, summe[0], ""), (satz, None, *summe)):
        with pytest.raises(SystemExit):
            G.versiegelt(*falsch)
    kind = "import sys; print('Zitronenfalter'); print('3 Aufgaben fertig'); print('Zitronenfalter', file=sys.stderr); sys.exit(int(sys.argv[1]))"
    G.pruefstand([sys.executable, "-c", kind, "0"], None, tmp_path / "p.log")
    with pytest.raises(RuntimeError) as fehler:
        G.pruefstand([sys.executable, "-c", kind, "1"], None, tmp_path / "p.log")
    assert "".join(capfd.readouterr()) == "3 Aufgaben fertig\n" * 2 and "Zitronenfalter" not in str(fehler.value) and (tmp_path / "p.log").read_text(encoding="utf-8").count("Zitronenfalter") == 2


def test_mit_plattenordner_liegt_der_vorgerechnete_systemtext_als_kopie_vor(tmp_path):
    """Wie im Betrieb (tools/live/live.py --vorspann-ordner): ohne die Kopie rechnet der Prüfstand verdrängte Fassungen neu, und diese Zeit landete in den Sekunden je Aufgabe."""
    from vyvy_core import vorspann

    satz, faelle = _faelle("t29-2")
    slots, platte, kopf, tage = tmp_path / "slots", tmp_path / "platte", {}, vorspann.kommende_tage
    slots.mkdir()
    m = Modell(slot_ordner=slots)
    stand = {"modell": "m", "server": "version: 1", "kontext": 8192, "kv": "f16/f16"}
    P.lauf(m, faelle, satz, slots, P.eintrag(), warte_vorspann_s=60, abfrage_s=0.05, platte=(platte, stand), kopf=kopf)
    m.beenden()
    assert kopf["vorspann_auf_platte"] and kopf["vorspann_vollstaendig"] and list(platte.glob("vorspann-*.bin")) and vorspann.kommende_tage is tage
