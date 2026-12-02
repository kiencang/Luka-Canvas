"""Tests for repeat rules (translate recurring labels once)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from repeat_rules import expand_repeat_rules, merge_rules  # noqa: E402


def _sp(sid: str, text: str, x: int, y: int, w: int = 80, h: int = 22) -> dict:
    return {"id": sid, "text": text, "box": [x, y, x + w, y + h]}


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


if __name__ == "__main__":
    unittest.main()
