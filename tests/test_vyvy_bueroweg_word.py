"""Word im Büro-Weg: Lesen so, wie die Person das Dokument sieht – nachverfolgte Einfügungen sind Text, nachverfolgte Löschungen nicht, Kopf- und Fußzeilen und Fußnoten (dort stehen oft Preis, Datum,
Vertragsnummer) werden gelesen, und die Zahl der Änderungen wird genannt. Befund 20.12.2026: python-docx lässt Text innerhalb einer nachverfolgten Einfügung aus; ein Preis, den jemand im Änderungsmodus
eingetippt hatte, fehlte im Gelesenen. Nachweisstand: selbst gebaute Dateien (Änderungen und Fußnoten per XML); keine Datei aus Word selbst."""

import io
import re
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml

from tests.test_vyvy_bueroweg import docx_bytes
from vyvy_core import bueroweg as BW

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def lauf(doc: dict, ordner: Path):
    return BW.fuehre_aus_dict(doc, ordner)


def speichere(d: Document) -> bytes:
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def mit_aenderungen() -> bytes:
    d = Document()
    p = d.add_paragraph("Der Preis beträgt")
    p._p.append(parse_xml(f'<w:ins {W} w:id="1" w:author="A" w:date="2026-12-01T10:00:00Z"><w:r><w:t xml:space="preserve"> 1.250,00 Euro</w:t></w:r></w:ins>'))
    p._p.append(parse_xml(f'<w:del {W} w:id="2" w:author="A" w:date="2026-12-01T10:00:00Z"><w:r><w:delText xml:space="preserve"> 990,00 Euro</w:delText></w:r></w:del>'))
    t = d.add_table(rows=1, cols=1)
    t.cell(0, 0).paragraphs[0]._p.append(parse_xml(f'<w:ins {W} w:id="3" w:author="A" w:date="2026-12-01T10:00:00Z"><w:r><w:t>Lieferung bis 15.01.2027</w:t></w:r></w:ins>'))
    return speichere(d)


def test_text_aus_einer_nachverfolgten_einfuegung_wird_gelesen_geloeschter_nicht_und_die_zahl_der_aenderungen_steht_dabei(tmp_path):
    (tmp_path / "v.docx").write_bytes(mit_aenderungen())
    t = lauf({"aktion": "docx_lesen", "datei": "v.docx"}, tmp_path).text
    assert "Der Preis beträgt 1.250,00 Euro" in t and "990,00" not in t and "Lieferung bis 15.01.2027" in t
    assert "enthält 3 nachverfolgte Änderung(en)" in t and "gelöschter nicht" in t


def test_ein_dokument_ohne_aenderungen_kopf_fuss_und_fussnoten_bleibt_wie_es_war(tmp_path):
    (tmp_path / "e.docx").write_bytes(docx_bytes())
    t = lauf({"aktion": "docx_lesen", "datei": "e.docx"}, tmp_path).text
    assert "nachverfolgte" not in t and "Fußnoten" not in t and "Fußzeile" not in t and "Kopfzeile" not in t


def test_kopf_und_fusszeilen_werden_gelesen_und_gleiche_zeilen_nicht_doppelt_genannt(tmp_path):
    d = Document()
    d.add_paragraph("Inhalt")
    d.sections[0].header.paragraphs[0].text = "Muster GmbH · Vertrag 4711"
    d.sections[0].footer.paragraphs[0].text = "Seite 1 · Stand 01.12.2026"
    d.add_section()
    d.sections[1].header.is_linked_to_previous = False
    d.sections[1].header.paragraphs[0].text = "Muster GmbH · Vertrag 4711"
    d.sections[1].footer.is_linked_to_previous = False
    d.sections[1].footer.paragraphs[0].text = "Anlage B"
    (tmp_path / "k.docx").write_bytes(speichere(d))
    t = lauf({"aktion": "docx_lesen", "datei": "k.docx"}, tmp_path).text
    assert t.count("Muster GmbH · Vertrag 4711") == 1 and "Kopfzeile: Muster GmbH · Vertrag 4711" in t
    assert "Fußzeile: Seite 1 · Stand 01.12.2026 | Anlage B" in t


def mit_fussnote(grundlage: bytes, text: str) -> bytes:
    """Hängt der Datei einen Fußnotenteil an (Vorgabe und Verweis), wie Word ihn schreibt: Trenner mit Typ, danach die eigentliche Fußnote."""
    ein, aus = io.BytesIO(grundlage), io.BytesIO()
    with zipfile.ZipFile(ein) as zi, zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zi.namelist():
            inhalt = zi.read(n)
            if n == "[Content_Types].xml":
                inhalt = inhalt.replace(b"</Types>", b'<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/></Types>')
            if n == "word/_rels/document.xml.rels":
                inhalt = inhalt.replace(b"</Relationships>", b'<Relationship Id="rIdFn1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/></Relationships>')
            zo.writestr(n, inhalt)
        zo.writestr("word/footnotes.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {W}>'
                                           f'<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
                                           f'<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
                                           f'<w:footnote w:id="1"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:footnote></w:footnotes>'.encode())
    return aus.getvalue()


def test_fussnoten_werden_gelesen_die_trenner_nicht(tmp_path):
    (tmp_path / "f.docx").write_bytes(mit_fussnote(docx_bytes(), "Preise netto, Stand 01.12.2026"))
    t = lauf({"aktion": "docx_lesen", "datei": "f.docx"}, tmp_path).text
    assert "Fußnoten: Preise netto, Stand 01.12.2026" in t and not re.search(r"Fußnoten: .*\|", t)


def test_text_in_einer_nachverfolgten_aenderung_ist_lesbar_aber_nicht_ersetzbar_und_das_sagt_die_meldung(tmp_path):
    import pytest

    (tmp_path / "v.docx").write_bytes(mit_aenderungen())
    with pytest.raises(ValueError, match="nachverfolgten Änderung"):
        lauf({"aktion": "docx_ersetzen", "datei": "v.docx", "ersetzungen": {"1.250,00 Euro": "1.300,00 Euro"}, "ziel": "n.docx"}, tmp_path)
    assert not (tmp_path / "n.docx").exists()
    with pytest.raises(LookupError, match="Nicht gefunden"):
        lauf({"aktion": "docx_ersetzen", "datei": "v.docx", "ersetzungen": {"gibt es nicht": "x"}, "ziel": "n.docx"}, tmp_path)
    assert "ersetzt" in lauf({"aktion": "docx_ersetzen", "datei": "v.docx", "ersetzungen": {"Der Preis": "Der Betrag"}, "ziel": "n.docx"}, tmp_path).text.lower()


def mit_teil(grundlage: bytes, name: str, inhalt: str, typ: str, beziehung: str) -> bytes:
    ein, aus = io.BytesIO(grundlage), io.BytesIO()
    with zipfile.ZipFile(ein) as zi, zipfile.ZipFile(aus, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zi.namelist():
            roh = zi.read(n)
            if n == "[Content_Types].xml":
                roh = roh.replace(b"</Types>", f'<Override PartName="/word/{name}" ContentType="{typ}"/></Types>'.encode())
            if n == "word/_rels/document.xml.rels":
                roh = roh.replace(b"</Relationships>", f'<Relationship Id="rId{name[:3]}" Type="{beziehung}" Target="{name}"/></Relationships>'.encode())
            zo.writestr(n, roh)
        zo.writestr(f"word/{name}", inhalt.encode())
    return aus.getvalue()


def test_kommentare_werden_mit_autor_gelesen(tmp_path):
    kommentare = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:comments {W}><w:comment w:id="0" w:author="Frau Berger" w:date="2026-12-01T10:00:00Z">'
                  '<w:p><w:r><w:t>Preis noch mit dem Kunden klären</w:t></w:r></w:p></w:comment></w:comments>')
    (tmp_path / "c.docx").write_bytes(mit_teil(docx_bytes(), "comments.xml", kommentare, "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
                                               "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"))
    t = lauf({"aktion": "docx_lesen", "datei": "c.docx"}, tmp_path).text
    assert "Kommentare: Frau Berger: Preis noch mit dem Kunden klären" in t


def test_ein_textfeld_wird_einmal_gelesen_nicht_zweimal_trotz_fallback(tmp_path):
    d = Document()
    p = d.add_paragraph("Angebot")
    p._p.append(parse_xml(
        f'<w:r {W} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:AlternateContent>'
        '<mc:Choice Requires="wps"><w:txbxContent><w:p><w:r><w:t>Gültig bis 31.01.2027</w:t></w:r></w:p></w:txbxContent></mc:Choice>'
        '<mc:Fallback><w:txbxContent><w:p><w:r><w:t>Gültig bis 31.01.2027</w:t></w:r></w:p></w:txbxContent></mc:Fallback>'
        '</mc:AlternateContent></w:r>'))
    (tmp_path / "t.docx").write_bytes(speichere(d))
    t = lauf({"aktion": "docx_lesen", "datei": "t.docx"}, tmp_path).text
    assert t.count("Gültig bis 31.01.2027") == 1
