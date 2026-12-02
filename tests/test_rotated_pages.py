"""Regression tests: pages with /Rotate must yield span boxes and barriers in the displayed (rendered) frame."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from layout_barriers import extract_vector_barriers  # noqa: E402
from prepare_engine import _extract_native_spans  # noqa: E402

SCALE = 2.0


def _make_page(rotation: int, *, rule: bool = True) -> tuple[pymupdf.Document, pymupdf.Page]:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=600)
    page.insert_text((60, 120), "Specification of cylinder", fontsize=18)
    if rule:
        page.draw_line((50, 300), (350, 300), width=1.5)  # horizontal rule in the unrotated frame
    page.set_rotation(rotation)
    return doc, page


class TestRotatedPages(unittest.TestCase):
    def test_span_box_matches_rendered_ink_for_every_rotation(self) -> None:
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation=rotation):
                doc, page = _make_page(rotation, rule=False)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), alpha=False)
                spans = _extract_native_spans(page, SCALE)
                self.assertEqual(len(spans), 1)
                x0, y0, x1, y1 = spans[0]["box"]
                self.assertGreaterEqual(x0, 0)
                self.assertGreaterEqual(y0, 0)
                self.assertLessEqual(x1, pix.width)
                self.assertLessEqual(y1, pix.height)
                # Text is upright in the unrotated frame, so on the displayed page it is turned by -rotation (CCW degrees).
                self.assertEqual(spans[0]["style"]["rotate"], (-rotation) % 360)

                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                total_dark = int((arr < 128).sum())
                box_dark = int((arr[y0:y1, x0:x1] < 128).sum())
                self.assertGreater(total_dark, 0)
                self.assertGreaterEqual(box_dark, 0.95 * total_dark, "span box must cover the rendered text ink")
                doc.close()

    def test_vector_rule_is_mapped_into_displayed_frame(self) -> None:
        for rotation in (90, 270):
            with self.subTest(rotation=rotation):
                doc, page = _make_page(rotation)
                h_lines, v_lines, _ = extract_vector_barriers(page, SCALE)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), alpha=False)
                # The unrotated horizontal rule becomes a vertical rule once the page is rotated by 90/270 degrees.
                self.assertEqual(h_lines, [])
                self.assertEqual(len(v_lines), 1)
                x0, y0, x1, y1 = v_lines[0]
                self.assertTrue(0 <= x0 <= pix.width and 0 <= y0 <= y1 <= pix.height)
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                col = arr[int(y0) : int(y1), max(0, int(x0) - 3) : int(x0) + 4]
                self.assertLess(col.min(), 100, "mapped rule must lie on the rendered dark line")
                doc.close()


if __name__ == "__main__":
    unittest.main()
