"""Circled item numbers the OCR glued to a label ("①Model" read as "®Model") are cut off the label."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from item_markers import split_item_markers  # noqa: E402

FONT = REPO_ROOT / "tools" / "assets" / "fonts" / "DejaVuSans.ttf"


def _label(text: str, ocr_text: str) -> tuple[list[dict], np.ndarray]:
    font = ImageFont.truetype(str(FONT), 24)
    im = Image.new("L", (400, 60), 255)
    ImageDraw.Draw(im).text((20, 15), text, font=font, fill=0)
    gray = np.asarray(im, dtype=np.float32)
    ys, xs = np.nonzero(gray < 128)
    box = [int(xs.min()) - 2, int(ys.min()) - 2, int(xs.max()) + 3, int(ys.max()) + 3]
    return [{"box": box, "text": ocr_text, "source": "ocr", "likely_keep": False, "style": {}}], gray


@unittest.skipUnless(FONT.is_file(), "bundled DejaVuSans not available")
class TestItemMarkers(unittest.TestCase):
    def test_ring_is_cut_off_and_kept(self) -> None:
        spans, gray = _label("④Magnet", "@®Magnet")  # the OCR may return two symbols for one ring
        mark, label = split_item_markers(spans, gray)
        self.assertEqual((mark["text"], label["text"]), ("@®", "Magnet"))
        self.assertTrue(mark["keep_ink"] and mark["likely_keep"])
        self.assertNotIn("keep_ink", label)
        # the label box starts at the "M": no ink of it is left in the marker box
        ring_w = mark["box"][2] - mark["box"][0]
        self.assertLess(ring_w, 1.6 * (label["box"][3] - label["box"][1]))
        self.assertTrue((gray[:, mark["box"][2]:label["box"][0]] > 128).all())

    def test_letter_first_is_not_cut(self) -> None:
        spans, gray = _label("SModel", "®Model")  # what was misread is a letter, not a ring
        self.assertEqual([s["text"] for s in split_item_markers(spans, gray)], ["®Model"])

    def test_native_and_spaced_copyright_spans_are_left(self) -> None:
        spans, gray = _label("①Model", "®Model")
        spans[0]["source"] = "native"
        self.assertEqual(len(split_item_markers(spans, gray)), 1)
        spans, gray = _label("© Festo", "© Festo")
        self.assertEqual(len(split_item_markers(spans, gray)), 1)


if __name__ == "__main__":
    unittest.main()
