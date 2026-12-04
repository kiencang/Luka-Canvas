"""Stray marks an old OCR layer reads off stipple and line ends are trimmed off native lines."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from prepare_engine import _extract_native_spans  # noqa: E402

SCALE = 250 / 72


def _line(text: str) -> dict:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_text((60, 100), text, fontsize=12)
    (span,) = _extract_native_spans(page, SCALE)
    return span


class TestNativeSpeckle(unittest.TestCase):
    def test_stray_marks_before_a_label_go_with_their_width(self) -> None:
        clean, noisy = _line("REGION OF"), _line("'\"'' 'REGION OF")
        self.assertEqual(noisy["text"], "REGION OF")
        lead = 60 * SCALE + pymupdf.get_text_length("'\"'' '", fontsize=12) * SCALE
        self.assertAlmostEqual(noisy["box"][0], lead, delta=2)
        self.assertAlmostEqual(noisy["box"][2] - noisy["box"][0], clean["box"][2] - clean["box"][0], delta=1)

    def test_trailing_marks_go_and_real_punctuation_stays(self) -> None:
        self.assertEqual(_line("Note: see table :;").get("text"), "Note: see table")
        self.assertEqual(_line("'90s models").get("text"), "'90s models")
        self.assertEqual(_line("\"Quoted\" text").get("text"), "\"Quoted\" text")
        self.assertEqual(_line(":: ;").get("text"), ":: ;")  # nothing but marks: left as read


if __name__ == "__main__":
    unittest.main()
