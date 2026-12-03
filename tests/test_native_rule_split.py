"""Native text lines that run across a visible vertical table rule are cut into one span per cell."""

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
from prepare_engine import _extract_native_spans, _split_native_at_rules  # noqa: E402

SCALE = 250 / 72


def _spans(rule_color: tuple[float, float, float]) -> list[dict]:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    # Two table cells whose texts the PDF writes as one line; a rule in the gap between them separates them.
    text = "size(mm)    size(mm)"
    page.insert_text((60, 100), text, fontsize=12)
    gap_x = 60 + pymupdf.get_text_length("size(mm)  ", fontsize=12)
    page.draw_line((gap_x, 60), (gap_x, 140), color=rule_color, width=1)
    page.draw_line((50, 60), (50, 140), color=rule_color, width=1)
    page.draw_line((260, 60), (260, 140), color=rule_color, width=1)
    page.draw_line((50, 60), (260, 60), color=rule_color, width=1)
    page.draw_line((50, 140), (260, 140), color=rule_color, width=1)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), alpha=False)
    gray = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].mean(axis=2)
    _, v_lines, _ = extract_vector_barriers(page, SCALE)
    native = _extract_native_spans(page, SCALE)
    assert any(abs(v[0] - gap_x * SCALE) < 4 for v in v_lines), "the separator must be a vector barrier"
    # The fixture must reproduce the merged line, otherwise the test proves nothing.
    assert [s["text"] for s in native] == ["size(mm) size(mm)"], native
    return _split_native_at_rules(page, native, v_lines, gray, SCALE)


class TestNativeRuleSplit(unittest.TestCase):
    def test_visible_rule_between_two_cells_cuts_the_line(self) -> None:
        spans = _spans((0, 0, 0))
        self.assertEqual([s["text"] for s in spans], ["size(mm)", "size(mm)"])
        left, right = spans
        self.assertLess(left["box"][2], right["box"][0])
        self.assertEqual(left["box"][1], right["box"][1])
        self.assertEqual(left["style"], right["style"])

    def test_invisible_separator_never_cuts(self) -> None:
        self.assertEqual([s["text"] for s in _spans((1, 1, 1))], ["size(mm) size(mm)"])


if __name__ == "__main__":
    unittest.main()
