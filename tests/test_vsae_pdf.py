"""PDF reading with page references. The PDFs are written by hand below (valid xref), so nothing depends on a PDF generator."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytest.importorskip("pypdf")

from vsae.documents import ingest as ing  # noqa: E402
from vsae.documents import pdf  # noqa: E402
from vsae.documents import schema as sc  # noqa: E402


def make_pdf(pages: list[list[str] | str | None], extra_catalog: str = "") -> bytes:
    """pages: a list of text lines per page, None for a page with only an image, a str for one line."""
    objs: list[bytes] = []

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    add(b"")  # 1: catalog, filled below
    add(b"")  # 2: pages
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    img = add(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Length 1 >>\nstream\n\x00\nendstream")
    kids = []
    for content in pages:
        if content is None:
            stream = b"q 100 0 0 100 10 10 cm /Im0 Do Q"
            res = f"<< /Font << /F1 {font} 0 R >> /XObject << /Im0 {img} 0 R >> >>"
        else:
            lines = [content] if isinstance(content, str) else content
            ops = ["BT /F1 12 Tf 14 TL 50 700 Td"]
            for line in lines:
                ops.append(f"({line}) Tj T*" if line else "T*")
            ops.append("ET")
            stream = "\n".join(ops).encode("latin-1")
            res = f"<< /Font << /F1 {font} 0 R >> >>"
        c = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources {res} /Contents {c} 0 R >>".encode()))
    objs[0] = f"<< /Type /Catalog /Pages 2 0 R {extra_catalog} >>".encode()
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_text_paragraphs_carry_page_and_paragraph_numbers(tmp_path):
    f = tmp_path / "rechnung.pdf"
    f.write_bytes(make_pdf([["Rechnung 2026-117", "Musterfirma GmbH", "", "Summe 1.190,00 EUR"], "Seite zwei"]))
    doc = ing.ingest(f)
    assert sc.validate(doc) == [] and doc["media_type"] == "application/pdf" and doc["pages"] == 2
    texts = [(b["source"]["page"], b["source"]["paragraph"], b["text"]) for b in doc["blocks"] if b["kind"] == "paragraph"]
    assert texts == [(1, 1, "Rechnung 2026-117 Musterfirma GmbH"), (1, 2, "Summe 1.190,00 EUR"), (2, 1, "Seite zwei")]
    assert doc["needs_ocr_pages"] == [] and doc["warnings"] == [] and doc["ocr_used"] is False


def test_an_image_only_page_is_marked_for_ocr_not_guessed(tmp_path):
    f = tmp_path / "scan.pdf"
    f.write_bytes(make_pdf(["Text vorhanden", None]))
    doc = ing.ingest(f)
    assert doc["needs_ocr_pages"] == [2]
    image = [b for b in doc["blocks"] if b["kind"] == "image"][0]
    assert image["needs_ocr"] is True and image["source"]["page"] == 2 and "text" not in image


def test_active_content_is_reported_never_run(tmp_path):
    f = tmp_path / "aktiv.pdf"
    f.write_bytes(make_pdf(["Hallo"], extra_catalog="/OpenAction << /S /JavaScript /JS (app.alert(1)) >>"))
    doc = ing.ingest(f)
    assert any("javascript" in w for w in doc["warnings"]) and any("automatic action" in w for w in doc["warnings"])
    assert [b["text"] for b in doc["blocks"]] == ["Hallo"]


def test_not_a_pdf_damaged_encrypted_and_too_long_are_refused(tmp_path, monkeypatch):
    (tmp_path / "a.pdf").write_bytes(b"hello")
    with pytest.raises(ing.Unsupported, match="not a PDF"):
        ing.ingest(tmp_path / "a.pdf")
    (tmp_path / "b.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog\n")
    with pytest.raises(ing.Unsupported, match="damaged|cannot be read"):
        ing.ingest(tmp_path / "b.pdf")
    from pypdf import PdfReader, PdfWriter
    import io

    src = tmp_path / "c.pdf"
    src.write_bytes(make_pdf(["geheim"]))
    writer = PdfWriter()
    writer.append(PdfReader(str(src)))
    writer.encrypt("pw", algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    (tmp_path / "enc.pdf").write_bytes(buf.getvalue())
    with pytest.raises(ing.Unsupported, match="encrypted"):
        ing.ingest(tmp_path / "enc.pdf")
    monkeypatch.setattr(pdf, "MAX_PAGES", 1)
    (tmp_path / "d.pdf").write_bytes(make_pdf(["eins", "zwei"]))
    with pytest.raises(ing.Unsupported, match="pages"):
        ing.ingest(tmp_path / "d.pdf")
