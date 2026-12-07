"""The AI mark in files and mails: embed, read back, survive re-saving, be noticed when lost by a conversion or when the text was edited without updating the mark."""

import io
import zipfile

import pytest

from tests.test_vyvy_inputs import W, CT, zipbytes
from vyvy_core import ai_act, inputs, provenance_io as pio

TEXT = "Sehr geehrter Herr Meier, vielen Dank für Ihre Anfrage."


def docx_of(text):
    return zipbytes({"[Content_Types].xml": CT, "_rels/.rels": '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>',
                     "word/document.xml": f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'})


def resave(data, new_text=None):
    """What an office program does on saving: rewrites the package, other compression, same or changed text, keeps unknown custom parts."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zout:
        for n in reversed(zin.namelist()):
            c = zin.read(n)
            if new_text is not None and n == "word/document.xml":
                c = f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>{new_text}</w:t></w:r></w:p></w:body></w:document>'.encode()
            zout.writestr(n, c)
    return out.getvalue()


AI = ai_act.provenance("ai_generated", TEXT, model_revision="qwen3.5-4b-Q6_K", runtime_revision="ba8becbe8")


def test_office_package_carries_the_mark_and_a_resave_keeps_it():
    marked = pio.embed(docx_of(TEXT), "angebot.docx", AI, TEXT)
    props = pio.read_mark(marked, "angebot.docx")
    assert props["Vyvy-AI-Origin"] == "ai_generated" and props["Vyvy-AI-Model"] == "qwen3.5-4b-Q6_K" and props["Vyvy-AI-Content-SHA256"] == AI["content_sha256"]
    assert inputs.extract(marked, "angebot.docx").status == "ok" and pio.check_export(marked, "angebot.docx", AI) == {"ok": True, "state": "intact", "kind": "docx"}
    saved = resave(marked)
    assert pio.read_mark(saved, "x.docx") == props and pio.check_export(saved, "x.docx", AI)["ok"]
    assert pio.read_mark(pio.embed_opc(marked, AI, TEXT), "x.docx") == props  # embedding twice does not duplicate or break


def test_a_conversion_that_drops_custom_properties_is_reported_as_lost():
    marked = pio.embed(docx_of(TEXT), "a.docx", AI, TEXT)
    converted = zipbytes({n: zipfile.ZipFile(io.BytesIO(marked)).read(n) for n in zipfile.ZipFile(io.BytesIO(marked)).namelist() if n != "docProps/custom.xml"})
    assert pio.check_export(converted, "a.docx", AI)["state"] == "lost"
    assert pio.check_export(TEXT.encode(), "a.txt", AI)["state"] == "lost" and not pio.can_embed("txt")
    name, side = pio.sidecar(AI, TEXT)
    assert name == ".vyvy-ai.json" and b"ai_generated" in side


def test_a_human_edit_without_a_mark_update_is_noticed_and_with_the_update_is_fine():
    marked = pio.embed(docx_of(TEXT), "a.docx", AI, TEXT)
    edited = resave(marked, "Sehr geehrter Herr Meier, vielen Dank, wir senden Ihnen das Angebot morgen.")
    r = pio.check_export(edited, "a.docx", AI)
    assert not r["ok"] and r["state"] == "unmarked_change"
    new_text = "Sehr geehrter Herr Meier, vielen Dank, wir senden Ihnen das Angebot morgen."
    human = ai_act.human_edited(AI, new_text)
    again = pio.embed(edited, "a.docx", human, new_text)
    assert human["origin"] == "human_edited" and pio.check_export(again, "a.docx", human)["ok"] and pio.read_mark(again, "a.docx")["Vyvy-AI-Origin"] == "human_edited"
    assert pio.check_export(marked, "a.docx", human)["state"] == "wrong_origin"  # the stored mark still says ai_generated while the person edited


def test_mail_export_carries_the_headers_and_survives_forwarding_as_a_new_message():
    eml = b"From: anna@beispiel.de\nTo: meier@beispiel.de\nSubject: Angebot\nContent-Type: text/plain; charset=utf-8\n\n" + TEXT.encode() + b"\n"
    marked = pio.embed(eml, "m.eml", AI, TEXT)
    h = pio.read_mark(marked, "m.eml")
    assert h["X-Vyvy-AI-Origin"] == "ai_generated" and h["X-Vyvy-AI-Model"] == "qwen3.5-4b-Q6_K" and "Vyvy-AI-Text-SHA256" not in h
    assert pio.check_export(marked, "m.eml", AI)["ok"]
    stripped = b"\n".join(line for line in marked.split(b"\n") if not line.lower().startswith(b"x-vyvy"))
    assert pio.check_export(stripped, "m.eml", AI)["state"] == "lost"


def test_html_and_pdf_carry_the_mark():
    html = pio.embed(b"<html><head><title>x</title></head><body>Text</body></html>", "a.html", AI, "Text")
    assert pio.read_mark(html, "a.html")["vyvy-ai-origin"] == "ai_generated"
    assert pio.read_mark(pio.embed(html, "a.html", AI, "Text"), "a.html")["vyvy-ai-origin"] == "ai_generated" and html.count(b'name="vyvy-ai-origin"') == 1
    pypdf = pytest.importorskip("pypdf")
    w = pypdf.PdfWriter()
    w.add_blank_page(200, 200)
    buf = io.BytesIO()
    w.write(buf)
    marked = pio.embed(buf.getvalue(), "a.pdf", AI, TEXT)
    assert pio.read_mark(marked, "a.pdf")["Vyvy-AI-Origin"] == "ai_generated"


def test_deterministic_content_needs_no_mark():
    det = ai_act.provenance("deterministic", "Heute: 2 Termine")
    assert pio.check_export(b"irgendwas", "a.txt", det)["ok"] and pio.embed_opc(docx_of("x"), det, "x") == docx_of("x")
