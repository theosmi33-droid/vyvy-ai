import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("pypdf")

from vsae.documents import ingest as ing  # noqa: E402
from vsae.documents import ocr  # noqa: E402
from vsae.documents import schema as sc  # noqa: E402

HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def tsv(*rows):
    return HEAD + "\n".join("\t".join(str(c) for c in r) for r in rows) + "\n"


SAMPLE = tsv((1, 1, 0, 0, 0, 0, 0, 0, 1000, 2000, -1, ""), (5, 1, 1, 1, 1, 1, 100, 100, 200, 40, 96.5, "Rechnungsnummer:"), (5, 1, 1, 1, 1, 2, 320, 100, 150, 40, 93.0, "RE-2026-0117"),
             (5, 1, 1, 1, 2, 1, 100, 160, 120, 40, 90.0, "Summe"), (5, 1, 1, 1, 2, 2, 240, 160, 200, 40, 88.0, "1.190,00"), (5, 1, 2, 1, 1, 1, 100, 400, 300, 40, 99.0, "IBAN"),
             (5, 1, 2, 1, 1, 2, 420, 400, 0, 40, 99.0, "ignored-zero-width"), (5, 1, 2, 1, 1, 3, 440, 400, 100, 40, -1, "ignored-no-confidence"))


def test_tsv_becomes_paragraphs_with_lines_boxes_and_confidence():
    paragraphs = ocr.parse_tsv(SAMPLE, 1000, 2000)
    assert [p["lines"] for p in paragraphs] == [["Rechnungsnummer: RE-2026-0117", "Summe 1.190,00"], ["IBAN"]]
    first = paragraphs[0]
    assert first["bbox"] == [0.1, 0.05, 0.47, 0.1] and first["confidence"] == pytest.approx(91.9, abs=0.1)


def test_a_garbled_tsv_gives_no_paragraphs_instead_of_an_error():
    assert ocr.parse_tsv("not\ta\ttsv\nx\ty\tz\n", 100, 100) == []


class FakeRasterizer:
    def __init__(self, fail_page=None):
        self.fail_page = fail_page

    def page_image(self, pdf, page, workdir):
        if page == self.fail_page:
            raise RuntimeError("pdftoppm failed (exit 1)")
        p = workdir / f"page{page}.png"
        p.write_bytes(ocr.make_png(1000, 2000))
        return p


class FakeRecognizer:
    def recognize(self, image):
        return SAMPLE


def scanned_doc(tmp_path, pages):
    from vsae.office.synth import make_pdf

    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([["Text"]]))
    doc = ing.ingest(path)
    doc["needs_ocr_pages"] = pages
    doc["blocks"] += [sc.block(f"p{p}.img", "image", sc.source(doc["id"], page=p), needs_ocr=True) for p in pages]
    return path, doc


def test_ocr_replaces_the_image_blocks_with_paragraphs_that_keep_page_box_and_lines(tmp_path):
    path, doc = scanned_doc(tmp_path, [2])
    out = ocr.ocr_document(path, doc, FakeRasterizer(), FakeRecognizer())
    assert sc.validate(out) == [] and out["ocr_used"] is True and out["needs_ocr_pages"] == []
    new = [b for b in out["blocks"] if b.get("ocr")]
    assert [b["lines"] for b in new][0] == ["Rechnungsnummer: RE-2026-0117", "Summe 1.190,00"]
    assert new[0]["source"]["page"] == 2 and new[0]["source"]["bbox"] == [0.1, 0.05, 0.47, 0.1] and new[0]["confidence"] > 90
    assert not [b for b in out["blocks"] if b["kind"] == "image"]


def test_a_failing_page_stays_an_image_block_with_its_reason(tmp_path):
    path, doc = scanned_doc(tmp_path, [2, 3])
    out = ocr.ocr_document(path, doc, FakeRasterizer(fail_page=3), FakeRecognizer())
    assert out["needs_ocr_pages"] == [3] and out["ocr_used"] is True
    left = [b for b in out["blocks"] if b["kind"] == "image"]
    assert len(left) == 1 and left[0]["id"] == "p3.img" and "pdftoppm failed" in left[0]["ocr_error"]
    assert ocr.ocr_document(path, {**doc, "needs_ocr_pages": []}, FakeRasterizer(), FakeRecognizer())["needs_ocr_pages"] == []


def script(tmp_path, name, body):
    """Ein ausführbarer Ersatz für das Programm `name`, mit `body` als Python-Code; unter Windows über eine .cmd-Datei, die Skripte mit Kopfzeile nicht ausführt."""
    p = tmp_path / (name + ".py" if sys.platform == "win32" else name)
    p.write_text(f"#!{sys.executable}\nimport shutil, sys\n{body}", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    if sys.platform != "win32":
        return str(p)
    start = tmp_path / (name + ".cmd")
    start.write_text(f'@"{sys.executable}" "{p}" %*\n', encoding="utf-8")
    return str(start)


def test_the_command_line_adapters_run_the_programs_and_report_their_failures(tmp_path):
    png = tmp_path / "blank.png"
    png.write_bytes(ocr.make_png(10, 20))
    pdftoppm = script(tmp_path, "pdftoppm", f'shutil.copy({str(png)!r}, sys.argv[-1] + ".png")\n')
    image = ocr.PdftoppmRasterizer(binary=pdftoppm).page_image(tmp_path / "x.pdf", 1, tmp_path)
    assert ocr.png_size(image) == (10, 20)
    tess = script(tmp_path, "tesseract", f"sys.stdout.buffer.write({SAMPLE.encode()!r})\n")
    assert "RE-2026-0117" in ocr.TesseractCli(binary=tess).recognize(image)
    bad = script(tmp_path, "bad", "sys.exit('no data for deu')\n")
    with pytest.raises(RuntimeError, match="no data for deu"):
        ocr.TesseractCli(binary=bad).recognize(image)
    with pytest.raises(RuntimeError, match="failed"):
        ocr.PdftoppmRasterizer(binary=bad).page_image(tmp_path / "x.pdf", 1, tmp_path / "nowhere")


def test_png_size_refuses_other_files(tmp_path):
    (tmp_path / "x.png").write_bytes(b"GIF89a" + b"\0" * 40)
    with pytest.raises(ValueError):
        ocr.png_size(tmp_path / "x.png")


def test_the_round_trip_harness_scores_a_recogniser_that_returns_the_text_layer(tmp_path):
    """With a recogniser that returns the original lines the harness must score 1.0: it tests the harness, not Tesseract."""
    from vsae.office import ocr_roundtrip

    class Perfect:
        """Reads the text of the PDF through pypdf and prints it in Tesseract's TSV format, one word per box."""

        def __init__(self):
            self.lines: list[str] = []

        def recognize(self, image):
            rows, y = [(1, 1, 0, 0, 0, 0, 0, 0, 1000, 2000, -1, "")], 50
            for n, line in enumerate(self.lines, 1):
                for w, word in enumerate(line.split(), 1):
                    rows.append((5, 1, 1, 1, n, w, 40 * w, y, 30, 20, 95, word))
                y += 30
            return tsv(*rows)

    perfect = Perfect()

    class Raster:
        def page_image(self, pdf, page, workdir):
            from pypdf import PdfReader

            perfect.lines = (PdfReader(str(pdf)).pages[0].extract_text() or "").splitlines()
            p = workdir / "p.png"
            p.write_bytes(ocr.make_png(1000, 2000))
            return p

    result = ocr_roundtrip.run(2, 1, Raster(), perfect)
    assert result["cases"] == 6 and result["items_exact"] == 1.0 and all(v == 1.0 for v in result["fields"].values())
