"""Unit tests for ocr_parser word grouping, barrier splitting, and page spec parsing."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ocr_parser import fix_diameter_misreads, group_words_into_spans, is_likely_keep, parse_tsv_words  # noqa: E402
from prepare_engine import parse_page_spec  # noqa: E402


def _word(x1: int, y1: int, w: int, h: int, text: str, conf: float = 95.0) -> dict:
    return {"x1": x1, "y1": y1, "x2": x1 + w, "y2": y1 + h, "w": w, "h": h, "text": text, "conf": conf}


class TestOcrParser(unittest.TestCase):
    def test_is_likely_keep_recognizes_numbers_threads_and_codes(self) -> None:
        for keep in ("113.1", "0.7", "M5x0.8", "Rc1/8", "ACQ50X45S", "PA", "Φ20", "40µm", "F-ACQ12LB", "F-M5X080U", "CMSG", "SPCC", "x", "a"):
            self.assertTrue(is_likely_keep(keep), f"expected likely_keep=True for {keep!r}")
        for translate in ("Single acting", "Push side", "Compact cylinder", "Without magnet", "Body", "Item", "Hole", "MAX"):
            self.assertFalse(is_likely_keep(translate), f"expected likely_keep=False for {translate!r}")

    def test_tsv_with_unescaped_double_quote_does_not_swallow_rows(self) -> None:
        import tempfile

        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t100\t100\t40\t18\t95.0\t\"1/8\"\n"
            "5\t1\t1\t1\t1\t2\t150\t100\t35\t18\t94.0\t\"1/4\n"
            "5\t1\t1\t1\t2\t1\t100\t140\t80\t18\t96.0\tWithout\n"
            "5\t1\t1\t1\t2\t2\t188\t140\t75\t18\t96.0\tmagnet\n"
        )
        with tempfile.TemporaryDirectory(prefix="luka_tsv_q_") as td:
            p = Path(td) / "sample.tsv"
            p.write_text(tsv, encoding="utf-8")
            words = parse_tsv_words(p)
        self.assertEqual(len(words), 4)
        self.assertEqual([w["text"] for w in words], ['"1/8"', '"1/4', "Without", "magnet"])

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

    def test_wide_pipe_token_on_rule_splits_cells(self) -> None:
        # Real JIS scan: Tesseract reads the rule as an 11 px wide '|' that fills the gap between cells
        words = [_word(210, 1830, 50, 20, "acting"), _word(268, 1826, 11, 29, "|"), _word(282, 1831, 30, 16, "Pull")]
        v_lines = [[274.7, 1318.8, 274.7, 1852.5]]
        spans = group_words_into_spans(words, v_lines=v_lines)
        self.assertEqual([s["text"] for s in spans], ["acting", "Pull"])

    def test_pipe_token_splits_cells_without_vector_rules(self) -> None:
        # Raster scan with no vector rules at all: the OCR '|' itself is the only trace of the rule
        words = [_word(411, 1558, 55, 16, "St<50"), _word(474, 1551, 11, 30, "|"), _word(494, 1558, 55, 16, "St=75")]
        spans = group_words_into_spans(words)
        self.assertEqual([s["text"] for s in spans], ["St<50", "St=75"])

    def test_word_with_several_embedded_pipes_is_cut_at_each(self) -> None:
        words = [_word(254, 760, 85, 30, "sizeltem|"), _word(350, 764, 15, 16, "A"), _word(626, 1579, 115, 24, "|30.5|3.5/29|")]
        spans = group_words_into_spans(words)
        texts = [s["text"] for s in spans]
        self.assertIn("sizeltem", texts)
        self.assertIn("A", texts)
        self.assertNotIn("sizeltem A", texts)
        self.assertIn("30.5", texts)
        self.assertIn("3.5/29", texts)

    def test_parse_page_spec(self) -> None:
        self.assertEqual(parse_page_spec("", 4), [1, 2, 3, 4])
        self.assertEqual(parse_page_spec("1,3-5,3", 6), [1, 3, 4, 5])
        with self.assertRaises(ValueError):
            parse_page_spec("0-2", 5)
        with self.assertRaises(ValueError):
            parse_page_spec("4-2", 5)
        with self.assertRaises(ValueError):
            parse_page_spec("7", 5)


class TestDiameterMisreads(unittest.TestCase):
    def test_look_alikes_of_the_diameter_sign_are_restored(self) -> None:
        cases = {
            "M6x1.0 Thru.hole:®5.2": "M6x1.0 Thru.hole:Ø5.2",
            "No(®12, 16)": "No(Ø12, 16)",
            "(Bore size: ®32~d100, Stroke<100)": "(Bore size: Ø32~Ø100, Stroke<100)",
            "©32-0100(Stroke": "Ø32-Ø100(Stroke",
            "®20/025": "Ø20/Ø25",
            "®32~9100(Stroke": "Ø32~Ø100(Stroke",
            "®12~925": "Ø12~Ø25",
            "8-®J": "8-ØJ",
            "®CD": "ØCD",
        }
        for raw, fixed in cases.items():
            self.assertEqual(fix_diameter_misreads(raw), fixed)

    def test_other_uses_of_the_symbols_stay(self) -> None:
        for text in ["®Rod type", "@Bore size", "FESTO® cylinders", "Copyright ©2020", "© Festo AG", "0.5~0100", "Ø10~95",
                     "Ø50~990"]:
            self.assertEqual(fix_diameter_misreads(text), text)

    def test_grouped_spans_carry_the_fixed_text(self) -> None:
        words = [{"x1": 10, "y1": 10, "x2": 90, "y2": 30, "w": 80, "h": 20, "conf": 90.0, "text": "Thru.hole:®3.4"}]
        self.assertEqual(group_words_into_spans(words)[0]["text"], "Thru.hole:Ø3.4")


if __name__ == "__main__":
    unittest.main()
