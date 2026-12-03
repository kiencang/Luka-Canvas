"""Tests for repeat rules (translate recurring labels once)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import numpy as np  # noqa: E402

from repeat_rules import _char_w, expand_repeat_rules, merge_rules, split_embedded_labels  # noqa: E402


def _sp(sid: str, text: str, x: int, y: int, w: int = 80, h: int = 22) -> dict:
    return {"id": sid, "text": text, "box": [x, y, x + w, y + h]}


def _page(text: str, x0: int = 20, y0: int = 10, h: int = 20, unit: float = 10.0) -> tuple[np.ndarray, dict]:
    """White page with one diagonal stroke per character (blank columns between characters, wider blank for
    spaces); like real text, every row holds only a little ink, so no row looks like a table rule."""
    gray = np.full((60, 600), 255.0)
    x = float(x0)
    for ch in text:
        w = _char_w(ch) * unit
        if not ch.isspace():
            c0, c1 = int(round(x)), max(int(round(x)) + 1, int(round(x + w)) - 2)
            for c in range(c0, c1):
                r = y0 + (c - c0) * (h - 2) // max(1, c1 - c0 - 1)
                gray[r:r + 2, c] = 0.0
        x += w
    return gray, {"id": "S1", "text": text, "box": [x0, y0, int(round(x)), y0 + h], "style": {"size_px": 22}}


class TestRepeatRules(unittest.TestCase):
    def test_single_line_rule_matches_every_occurrence(self) -> None:
        spans = [_sp("S1", "Without magnet", 10, 10), _sp("S2", "Without  magnet", 10, 50), _sp("S3", "With magnet", 10, 90)]
        items = expand_repeat_rules({"Without magnet": {"text": "Không nam châm", "align": "center"}}, spans, set())
        self.assertEqual([i["span_ids"] for i in items], [["S1"], ["S2"]], "whitespace differences are ignored")
        self.assertTrue(all(i["text"] == "Không nam châm" and i["align"] == "center" for i in items))
        self.assertEqual(len({i["id"] for i in items}), 2)

    def test_multi_line_rule_matches_stacked_lines_in_one_cell_only(self) -> None:
        spans = [
            _sp("S1", "Single", 10, 10), _sp("S2", "acting", 12, 34),  # one cell
            _sp("S3", "Single", 10, 100), _sp("S4", "acting", 12, 124),  # another cell
            _sp("S5", "Single", 300, 10), _sp("S6", "acting", 300, 400),  # far apart: not one cell
        ]
        items = expand_repeat_rules({"Single\nacting": "Tác động\nđơn"}, spans, set())
        self.assertEqual([i["span_ids"] for i in items], [["S1", "S2"], ["S3", "S4"]])
        self.assertTrue(all(i["multiline"] is True for i in items), "a translation with a line break is multi-line")

    def test_claimed_spans_are_never_reused(self) -> None:
        spans = [_sp("S1", "Output", 10, 10), _sp("S2", "Output", 10, 60)]
        items = expand_repeat_rules({"Output": "Ngõ ra"}, spans, {"S1"})
        self.assertEqual([i["span_ids"] for i in items], [["S2"]])

    def test_longer_rule_wins_over_a_shorter_rule_on_the_same_spans(self) -> None:
        spans = [_sp("S1", "Push", 10, 10), _sp("S2", "side", 10, 34)]
        rules = {"side": "mặt", "Push\nside": "Phía đẩy"}
        items = expand_repeat_rules(rules, spans, set())
        self.assertEqual([(i["span_ids"], i["text"]) for i in items], [(["S1", "S2"], "Phía đẩy")])

    def test_page_rules_override_shared_rules_and_bad_rules_are_reported(self) -> None:
        errors: list[str] = []
        merged = merge_rules({"A": "chung", "B": "chung B"}, {"A": "riêng", "": "x", "C": ""}, errors, 3)
        self.assertEqual({k: v["text"] for k, v in merged.items()}, {"A": "riêng", "B": "chung B"})
        self.assertEqual(len(errors), 2)
        self.assertTrue(all("INVALID_REPEAT" in e for e in errors))
        errors.clear()
        merge_rules(None, ["not", "an", "object"], errors, 1)
        self.assertTrue(any("INVALID_REPEAT" in e for e in errors))

    def test_ocr_tolerant_match_runs_after_every_exact_match(self) -> None:
        spans = [_sp("S1", "CB: CBtype", 10, 10), _sp("S2", "Thruhole", 10, 50), _sp("S3", "A+Stroke", 10, 90)]
        rules = {"CB: CB type": "CB: Loại CB", "Thru.hole": "Lỗ xuyên", "A+ Stroke": "A+ Hành trình", "A+Stroke": "A+Hành trình"}
        got = {i["span_ids"][0]: i["text"] for i in expand_repeat_rules(rules, spans, set())}
        self.assertEqual(got, {"S1": "CB: Loại CB", "S2": "Lỗ xuyên", "S3": "A+Hành trình"})

    def test_misread_glyph_in_a_longer_label_still_matches(self) -> None:
        spans = [_sp("S1", "AB+8troke", 10, 10), _sp("S2", "AtStroke", 10, 50), _sp("S3", "AB+Stroke", 10, 90),
                 _sp("S4", "M5", 10, 130), _sp("S5", "AB+8troka", 10, 170), _sp("S6", "A+5tr0ke", 10, 210)]
        rules = {"AB+Stroke": "AB+Hành trình", "A+Stroke": "A+Hành trình", "MS": "x"}
        got = {i["span_ids"][0]: i["text"] for i in expand_repeat_rules(rules, spans, set())}
        # One known OCR slip is tolerated; short keys ("MS" vs "M5"), other letters and two slips are not.
        self.assertEqual(got, {"S1": "AB+Hành trình", "S2": "A+Hành trình", "S3": "AB+Hành trình"})

    def test_one_line_rule_matches_a_row_of_adjacent_spans(self) -> None:
        spans = [_sp("S1", "Without", 10, 10, w=60), _sp("S2", "magnet", 80, 12, w=60), _sp("S3", "magnet", 400, 10)]
        items = expand_repeat_rules({"Without magnet": "Không nam châm"}, spans, set())
        self.assertEqual([i["span_ids"] for i in items], [["S1", "S2"]])

    def test_label_inside_a_span_is_cut_out_and_the_codes_keep_their_pixels(self) -> None:
        gray, sp = _page("M4x0.7 Thru.hole:Φ3.4")
        splits, items = split_embedded_labels({"Thru.hole": "Lỗ xuyên"}, [sp], set(), gray)
        parts = splits["S1"]
        self.assertEqual([p["text"] for p in parts], ["M4x0.7", "Thru.hole", ":Φ3.4"])
        self.assertTrue(all(p["split_from"] == "S1" for p in parts))
        pre, lab, suf = (p["box"] for p in parts)
        self.assertTrue(pre[2] <= lab[0] and lab[2] <= suf[0], "parts do not overlap")
        self.assertTrue((gray[10:30, pre[2]:lab[0]] == 255).all(), "the cut before the label is in blank columns")
        self.assertEqual(items, [{"id": "RP1", "span_ids": ["S1b"], "text": "Lỗ xuyên", "align": "right"}],
                         "glued to the ':' that follows")

    def test_label_inside_a_span_is_left_alone_when_unsafe(self) -> None:
        rules = {"Stroke": "Hành trình", "Note": "Ghi chú", "Thru.hole": "Lỗ xuyên"}
        for text, why in (
            ("F+Stroke+Adjustable", "another English word: never half translate"),
            ("A [Note1]", "glued to a code character"),
        ):
            gray, sp = _page(text)
            sp["text"] = text.replace("1", "")  # OCR drops the digit next to the label
            self.assertEqual(split_embedded_labels(rules, [sp], set(), gray), ({}, []), why)
        gray, sp = _page("M8x1.25 Thru.hole:Φ6.8")
        sp["text"] = "M8x1.25 Thruhole:6.8"  # OCR lost the dot and the Φ: the cut lands past ':Φ'
        splits, _ = split_embedded_labels(rules, [sp], set(), gray)
        if splits:
            lab = splits["S1"][1]["box"]
            glyph_cols = (gray[10:30, lab[0]:lab[2]] < 128).any(axis=0)
            runs = int(glyph_cols[0]) + int(((~glyph_cols[:-1]) & glyph_cols[1:]).sum())
            self.assertLessEqual(runs, 9, "never erase more glyphs than the key has characters")


if __name__ == "__main__":
    unittest.main()
