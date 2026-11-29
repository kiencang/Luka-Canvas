"""Unit tests for ocr_parser word grouping, barrier splitting, and page spec parsing."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ocr_parser import group_words_into_spans, is_likely_keep  # noqa: E402
from prepare_engine import parse_page_spec  # noqa: E402


def _word(x1: int, y1: int, w: int, h: int, text: str, conf: float = 95.0) -> dict:
    return {"x1": x1, "y1": y1, "x2": x1 + w, "y2": y1 + h, "w": w, "h": h, "text": text, "conf": conf}


class TestOcrParser(unittest.TestCase):
    def test_is_likely_keep_recognizes_numbers_threads_and_codes(self) -> None:
        for keep in ("113.1", "0.7", "M5x0.8", "Rc1/8", "ACQ50X45S", "PA", "Φ20", "40µm"):
            self.assertTrue(is_likely_keep(keep), f"expected likely_keep=True for {keep!r}")
        for translate in ("Single acting", "Push side", "Compact cylinder", "Without magnet"):
            self.assertFalse(is_likely_keep(translate), f"expected likely_keep=False for {translate!r}")

    def test_no_y_div_10_line_splitting(self) -> None:
        # y=99 and y=100 sit on opposite sides of y//10 boundary, yet belong to the exact same line
        words = [_word(100, 99, 60, 18, "Compact"), _word(168, 100, 72, 18, "cylinder")]
        spans = group_words_into_spans(words)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0]["text"], "Compact cylinder")

    def test_vertical_barrier_keeps_adjacent_table_cells_separate(self) -> None:
        words = [_word(200, 100, 52, 18, "Single"), _word(262, 100, 42, 18, "Push")]
        v_lines = [[257.0, 80.0, 257.0, 180.0]]
        spans = group_words_into_spans(words, v_lines=v_lines)
        self.assertEqual([s["text"] for s in spans], ["Single", "Push"])

    def test_pipe_merged_token_splits_across_vertical_rule(self) -> None:
        words = [_word(92, 1270, 100, 16, "Bore|Rod", conf=70.0)]
        v_lines = [[143.0, 1250.0, 143.0, 1320.0]]
        spans = group_words_into_spans(words, v_lines=v_lines)
        self.assertEqual([s["text"] for s in spans], ["Bore", "Rod"])

    def test_standalone_pipe_on_border_and_tall_icon_do_not_corrupt_spans(self) -> None:
        words = [
            _word(96, 1914, 150, 26, "Installation"),
            _word(256, 1914, 48, 26, "and"),
            _word(312, 1914, 140, 26, "application"),
            _word(480, 1870, 62, 72, "A", conf=55.0),  # tall warning triangle icon next to heading
            _word(200, 1500, 50, 18, "acting"),
            _word(256, 1498, 4, 22, "|", conf=45.0),  # vertical table border OCR'd as '|'
            _word(266, 1500, 70, 18, "Pull side"),
        ]
        v_lines = [[258.0, 1480.0, 258.0, 1560.0]]
        spans = group_words_into_spans(words, v_lines=v_lines)
        texts = [s["text"] for s in spans]
        self.assertIn("Installation and application", texts)
        self.assertIn("acting", texts)
        self.assertIn("Pull side", texts)
        self.assertNotIn("Installation and application A", texts)

    def test_parse_page_spec(self) -> None:
        self.assertEqual(parse_page_spec("", 4), [1, 2, 3, 4])
        self.assertEqual(parse_page_spec("1,3-5,3", 6), [1, 3, 4, 5])
        with self.assertRaises(ValueError):
            parse_page_spec("0-2", 5)
        with self.assertRaises(ValueError):
            parse_page_spec("4-2", 5)
        with self.assertRaises(ValueError):
            parse_page_spec("7", 5)


if __name__ == "__main__":
    unittest.main()
