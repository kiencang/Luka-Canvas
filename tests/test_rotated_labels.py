"""Vertical labels on scanned pages: rotated OCR passes, frame mapping, and merge into the page spans."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ocr_parser import find_tesseract_bin  # noqa: E402
from prepare_engine import _invisible_text_share  # noqa: E402
from rotated_labels import _to_page, detect_vertical_text, merge_rotated_labels, ocr_rotated_labels  # noqa: E402

FONT = REPO_ROOT / "tools" / "assets" / "fonts" / "NotoSans-Regular.ttf"


def _tesseract() -> tuple[Path, Path] | None:
    try:
        return find_tesseract_bin(REPO_ROOT)
    except FileNotFoundError:
        return None


def _label(box: list[int], text: str, rotate: int = 90) -> dict:
    return {"box": box, "text": text, "conf": 95.0, "source": "ocr", "style": {"rotate": rotate}}


class TestFrameMapping(unittest.TestCase):
    def test_upright_box_maps_back_onto_the_page_ink(self) -> None:
        page = Image.new("L", (300, 200), 255)
        ImageDraw.Draw(page).rectangle([40, 120, 59, 179], fill=0)  # ink at x 40..59, y 120..179
        for angle, pil_deg in ((90, -90), (270, 90)):
            with self.subTest(angle=angle):
                upright = page.rotate(pil_deg, expand=True)
                bbox = Image.eval(upright, lambda v: 255 - v).getbbox()  # ink bbox in the upright frame
                self.assertEqual(_to_page(list(bbox), angle, *upright.size), [40, 120, 60, 180])


class TestMergeRotatedLabels(unittest.TestCase):
    def test_label_replaces_the_garbage_it_covers(self) -> None:
        spans = [
            {"box": [282, 444, 312, 548], "text": "v Z", "source": "native", "style": {"rotate": 0}},
            # one garbage reading straddling two label columns
            {"box": [282, 794, 359, 833], "text": "CcE4", "source": "native", "style": {"rotate": 0}},
            {"box": [390, 712, 446, 755], "text": "105", "source": "native", "style": {"rotate": 0}},
            {"box": [419, 1517, 1466, 1582], "text": "OIL VISCOSITY", "source": "native", "style": {"rotate": 0}},
        ]
        labels = [_label([280, 440, 315, 1298], "BEARING SPEED FACTOR"), _label([326, 676, 361, 1116], "PITCH DIAMETER")]
        out = merge_rotated_labels(spans, labels)
        texts = [s["text"] for s in out]
        self.assertNotIn("v Z", texts)
        self.assertNotIn("CcE4", texts)
        self.assertIn("105", texts)  # outside the labels
        self.assertIn("OIL VISCOSITY", texts)
        self.assertIn("BEARING SPEED FACTOR", texts)
        self.assertIn("PITCH DIAMETER", texts)

    def test_label_already_read_is_not_added_twice(self) -> None:
        spans = [{"box": [100, 300, 140, 800], "text": "Allowable load", "source": "native", "style": {"rotate": 90}}]
        out = merge_rotated_labels(spans, [_label([102, 310, 138, 790], "Allowable load")])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["source"], "native")

    def test_label_inside_good_horizontal_text_is_dropped(self) -> None:
        spans = [{"box": [100, 100, 900, 160], "text": "Operating pressure range", "source": "ocr", "conf": 92.0,
                  "style": {"rotate": 0}}]
        out = merge_rotated_labels(spans, [_label([300, 110, 320, 150], "Oper")])
        self.assertEqual([s["text"] for s in out], ["Operating pressure range"])


def _synthetic_page(*, vertical: bool, table: bool) -> Image.Image:
    font = ImageFont.truetype(str(FONT), 40)
    small = ImageFont.truetype(str(FONT), 30)
    page = Image.new("RGB", (1400, 1400), "white")
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(("Make sure the lateral load on the mounting bracket",
                              "is within the limits. Any exceeding may cause damage.")):
        draw.text((260, 60 + 60 * i), line, font=font, fill="black")
    if table:  # a narrow column of stacked numbers, the typical false candidate
        for i in range(14):
            draw.text((900, 300 + 46 * i), f"{0.25 * i:.2f}", font=small, fill="black")
    if vertical:
        strip = Image.new("RGB", (700, 60), "white")
        ImageDraw.Draw(strip).text((5, 0), "PERCENT FILM THICKNESS", font=font, fill="black")
        page.paste(strip.rotate(90, expand=True), (120, 300))  # x 120..180, y 300..1000
    return page


@unittest.skipIf(not FONT.is_file(), "bundled font not available")
class TestDetectVerticalText(unittest.TestCase):
    def test_vertical_label_found_and_stacked_numbers_ignored(self) -> None:
        boxes = detect_vertical_text(np.asarray(_synthetic_page(vertical=True, table=True).convert("L")))
        self.assertTrue(any(b[0] < 180 and b[2] > 120 and b[1] < 1000 and b[3] > 300 for b in boxes), boxes)
        self.assertFalse(any(b[0] >= 850 for b in boxes), boxes)  # the number column
        self.assertFalse(any(b[3] <= 200 for b in boxes), boxes)  # the horizontal paragraph

    def test_horizontal_page_has_no_candidates_and_skips_ocr(self) -> None:
        page = _synthetic_page(vertical=False, table=True)
        self.assertEqual(detect_vertical_text(np.asarray(page.convert("L"))), [])
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "page.png"
            page.save(png)
            # No candidates: returns before any Tesseract call, so a bogus executable is never touched.
            self.assertEqual(ocr_rotated_labels(png, Path(tmp) / "missing.exe", Path(tmp)), [])


class TestInvisibleTextShare(unittest.TestCase):
    def test_ocr_layer_is_detected(self) -> None:
        doc = pymupdf.open()
        visible = doc.new_page()
        visible.insert_text((72, 100), "Visible body text", fontsize=12)
        hidden = doc.new_page()
        hidden.insert_text((72, 100), "Invisible OCR layer", fontsize=12, render_mode=3)
        self.assertEqual(_invisible_text_share(visible), 0.0)
        self.assertEqual(_invisible_text_share(hidden), 1.0)
        self.assertEqual(_invisible_text_share(doc.new_page()), 0.0)


@unittest.skipIf(_tesseract() is None or not FONT.is_file(), "portable Tesseract or bundled font not available")
class TestOcrRotatedLabels(unittest.TestCase):
    def test_vertical_labels_are_read_both_ways_and_horizontal_text_ignored(self) -> None:
        font = ImageFont.truetype(str(FONT), 40)
        page = Image.new("RGB", (1400, 1100), "white")
        draw = ImageDraw.Draw(page)
        draw.text((300, 950), "Stroke and prejudicial distance", font=font, fill="black")
        draw.text((300, 80), "Allowable lateral load", font=font, fill="black")
        # Axis label reading bottom-to-top (rotate 90): draw it flat, then turn it counter-clockwise.
        strip = Image.new("RGB", (700, 60), "white")
        ImageDraw.Draw(strip).text((5, 0), "PERCENT FILM THICKNESS", font=font, fill="black")
        page.paste(strip.rotate(90, expand=True), (120, 200))  # occupies x 120..180, y 200..900
        # Side caption reading top-to-bottom (rotate 270).
        strip2 = Image.new("RGB", (700, 60), "white")
        ImageDraw.Draw(strip2).text((5, 0), "WEAR RATE PER REVOLUTION", font=font, fill="black")
        page.paste(strip2.rotate(-90, expand=True), (1250, 200))  # x 1250..1310, y 200..900
        exe, td = _tesseract()  # type: ignore[misc]
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "page.png"
            page.save(png)
            found = [sp for sp, _ in ocr_rotated_labels(png, exe, td)]
        self.assertEqual(len(found), 2, found)
        by_rot = {sp["rotate"]: sp for sp in found}
        self.assertIn("PERCENT FILM", by_rot[90]["text"])
        x1, y1, x2, y2 = by_rot[90]["box"]
        self.assertTrue(115 <= x1 and x2 <= 185 and 195 <= y1 and y2 <= 905, by_rot[90]["box"])
        self.assertIn("WEAR RATE", by_rot[270]["text"])
        x1, y1, x2, y2 = by_rot[270]["box"]
        self.assertTrue(1245 <= x1 and x2 <= 1315 and 195 <= y1 and y2 <= 905, by_rot[270]["box"])


if __name__ == "__main__":
    unittest.main()
