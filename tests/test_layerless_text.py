"""Text a digital page draws outside its text layer (outlined CAD lettering, text in pictures)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from layerless_text import _absorb_neighbours, _has_word, _labels, _merge_boxes, _pick_readings, ocr_layerless_text  # noqa: E402
from ocr_parser import find_tesseract_bin  # noqa: E402
from ocr_style import measure_page_spans  # noqa: E402
import prepare_engine  # noqa: E402
from prepare_engine import prepare_pdf  # noqa: E402

FONT = REPO_ROOT / "tools" / "assets" / "fonts" / "NotoSans-Regular.ttf"


def _tesseract() -> tuple[Path, Path] | None:
    try:
        return find_tesseract_bin(REPO_ROOT)
    except FileNotFoundError:
        return None


def _piece(box: list[int], text: str) -> dict:
    return {"box": list(box), "text": text, "conf": 90.0, "words": [box + [text]]}


class TestFilters(unittest.TestCase):
    def test_word_filter(self) -> None:
        self.assertTrue(_has_word("ROD"))
        self.assertTrue(_has_word("(2 PLACES 180° APART)"))
        self.assertFalse(_has_word("AAA"))  # arrowheads read as letters
        self.assertFalse(_has_word("KK 0.13"))  # dimension codes
        self.assertFalse(_has_word("NPT"))  # no vowel: a code, not a word

    def test_same_line_pieces_join_the_anchor_in_reading_order(self) -> None:
        anchor = _piece([477, 826, 579, 846], "LOCATION")
        others = [_piece([594, 828, 618, 844], "OF"), _piece([440, 828, 460, 846], "C"),
                  _piece([700, 826, 760, 846], "far"), _piece([480, 900, 560, 920], "below")]
        while _absorb_neighbours(anchor, others):
            pass
        self.assertEqual(anchor["text"], "C LOCATION OF")
        self.assertEqual(anchor["box"], [440, 826, 618, 846])
        self.assertEqual([o["text"] for o in others], ["far", "below"])

    def test_adjacent_labels_join_into_one_line(self) -> None:
        def word(x1: int, text: str, y1: int = 848, h: int = 20, conf: float = 95.0) -> dict:
            return {"x1": x1, "y1": y1, "x2": x1 + 14 * len(text), "y2": y1 + h, "w": 14 * len(text), "h": h,
                    "conf": conf, "text": text}
        # Different glyph heights split the line in grouping; both halves are labels and must join again.
        spans = _labels([word(478, "MOUNTING"), word(610, "HOLES", y1=851, h=16)], None)
        self.assertEqual([s["text"] for s in spans], ["MOUNTING HOLES"])

    def test_double_scale_reading_replaces_a_weaker_one_only(self) -> None:
        def word(box: list[int], text: str, conf: float) -> dict:
            return {"x1": box[0], "y1": box[1], "x2": box[2], "y2": box[3], "w": box[2] - box[0],
                    "h": box[3] - box[1], "conf": conf, "text": text}
        base = [word([100, 100, 160, 118], "STROKE", 96), word([200, 100, 260, 118], "TROKE", 70)]
        refined = [word([101, 100, 161, 118], "STR0KE", 60), word([195, 100, 262, 118], "STROKE", 95),
                   word([300, 100, 360, 118], "OPTION", 95)]
        self.assertEqual(sorted(w["text"] for w in _pick_readings(base, refined)), ["OPTION", "STROKE", "STROKE"])
        self.assertIn(96, [w["conf"] for w in _pick_readings(base, refined)])

    def test_overlapping_crops_merge(self) -> None:
        # [15,0,32,6] links the first two, and the grown box then reaches [28,18,40,40].
        self.assertEqual(sorted(_merge_boxes([[0, 0, 10, 10], [28, 18, 40, 40], [5, 5, 20, 20], [15, 0, 32, 6]])),
                         [[0, 0, 40, 40]])
        self.assertEqual(sorted(_merge_boxes([[0, 0, 10, 10], [20, 20, 30, 30]])), [[0, 0, 10, 10], [20, 20, 30, 30]])

    def test_much_taller_neighbour_is_not_joined(self) -> None:
        anchor = _piece([100, 100, 200, 118], "BORE")
        others = [_piece([205, 90, 240, 130], "Big")]
        self.assertFalse(_absorb_neighbours(anchor, others))


def _label_png(text: str, size: int = 34) -> bytes:
    font = ImageFont.truetype(str(FONT), size)
    w = int(font.getlength(text)) + 20
    im = Image.new("RGB", (w, size + 20), "white")
    ImageDraw.Draw(im).text((10, 5), text, font=font, fill="black")
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


@unittest.skipIf(_tesseract() is None or not FONT.is_file(), "portable Tesseract or bundled font not available")
class TestLayerlessOcr(unittest.TestCase):
    def test_masked_native_text_is_not_read_again(self) -> None:
        exe, td = _tesseract()
        font = ImageFont.truetype(str(FONT), 40)
        im = Image.new("RGB", (1400, 500), "white")
        dr = ImageDraw.Draw(im)
        dr.text((60, 60), "Native heading text", font=font, fill="black")
        dr.text((60, 300), "MOUNTING HOLES", font=font, fill="black")
        dr.line([(700, 0), (700, 500)], fill="black", width=3)
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "p.png"
            im.save(png)
            found = ocr_layerless_text(png, [[55, 55, 520, 115]], exe, td)
        texts = [sp["text"] for sp, _ in found]
        self.assertEqual(texts, ["MOUNTING HOLES"])
        self.assertEqual(found[0][0]["source"], "ocr")
        self.assertNotIn("words", found[0][0])

    def test_prepare_adds_picture_text_to_a_digital_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "doc.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            body = " ".join(["The cylinder body carries the native text layer of this page."] * 6)
            page.insert_textbox(pymupdf.Rect(50, 50, 545, 300), body, fontsize=11)
            page.insert_image(pymupdf.Rect(60, 500, 300, 540), stream=_label_png("CLEARANCE HOLES"))
            doc.save(pdf)
            doc.close()
            prepare_pdf(pdf, Path(tmp) / "work", project_root=REPO_ROOT)
            data = json.loads((Path(tmp) / "work" / "pages" / "page_0001_spans.json").read_text(encoding="utf-8"))
        self.assertEqual(data["mode"], "digital")
        ocr = [s for s in data["spans"] if s["source"] == "ocr"]
        self.assertEqual([s["text"] for s in ocr], ["CLEARANCE HOLES"])
        x1, y1, x2, y2 = ocr[0]["box"]
        self.assertTrue(60 * 250 / 72 - 5 <= x1 and y1 >= 500 * 250 / 72 - 5 and y2 <= 540 * 250 / 72 + 5)
        self.assertIn("size_px", ocr[0]["style"])
        self.assertTrue(all(s["source"] == "native" for s in data["spans"] if s["box"][1] < 300 * 250 / 72))

    def test_scanned_page_gets_a_second_pass_over_what_the_first_left(self) -> None:
        font = ImageFont.truetype(str(FONT), 40)
        im = Image.new("RGB", (1240, 1754), "white")
        dr = ImageDraw.Draw(im)
        for i in range(6):
            dr.text((80, 120 + 60 * i), "The scanned page carries this printed paragraph line.", font=font, fill="black")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        seen: list[list[list[int]]] = []

        def fake(png, boxes, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            seen.append(boxes)
            sp = {"box": [100, 1500, 400, 1540], "text": "C+Stroke", "conf": 95.0,
                  "words": [[100, 1500, 400, 1540, "C+Stroke"]]}
            with Image.open(png) as page_im:
                meas = measure_page_spans(np.array(page_im.convert("RGB")), [sp])[0]
            sp.pop("words")
            sp["source"] = "ocr"
            return [(sp, meas)]

        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "scan.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            page.insert_image(page.rect, stream=buf.getvalue())
            doc.save(pdf)
            doc.close()
            # A single page runs every pass in this process, so the patched second pass is the one called.
            with mock.patch.object(prepare_engine, "ocr_layerless_text", side_effect=fake):
                prepare_pdf(pdf, Path(tmp) / "work", project_root=REPO_ROOT)
            data = json.loads((Path(tmp) / "work" / "pages" / "page_0001_spans.json").read_text(encoding="utf-8"))
        self.assertEqual(data["mode"], "ocr")
        self.assertEqual(len(seen), 1)
        first_pass = [s["box"] for s in data["spans"] if s["text"] != "C+Stroke"]
        self.assertTrue(first_pass and all(b in seen[0] for b in first_pass), "every span read so far is painted out")
        self.assertIn("C+Stroke", [s["text"] for s in data["spans"]])

    def test_several_scanned_pages_are_read_in_worker_processes(self) -> None:
        # Pages are OCRed while later pages still render, and each page's second pass follows its own first
        # passes; every page must still get its own words.
        font = ImageFont.truetype(str(FONT), 40)
        words = ["Cylinder", "Bracket", "Washer"]
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "scan.pdf"
            doc = pymupdf.open()
            for word in words:
                im = Image.new("RGB", (1240, 1754), "white")
                dr = ImageDraw.Draw(im)
                for i in range(6):
                    dr.text((80, 120 + 60 * i), f"The {word} page carries this printed paragraph line.", font=font,
                            fill="black")
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                doc.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=buf.getvalue())
            doc.save(pdf)
            doc.close()
            prepare_pdf(pdf, Path(tmp) / "work", project_root=REPO_ROOT)
            for pno, word in enumerate(words, start=1):
                data = json.loads((Path(tmp) / "work" / "pages" / f"page_{pno:04d}_spans.json").read_text(
                    encoding="utf-8"))
                text = " ".join(s["text"] for s in data["spans"])
                self.assertEqual(data["mode"], "ocr")
                self.assertIn(word, text)
                self.assertFalse([w for w in words if w != word and w in text])


if __name__ == "__main__":
    unittest.main()
