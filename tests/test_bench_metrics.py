"""Benchmark metrics of dev/bench.py: English left after the erase, erase damage, style checks, extra spans."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
for p in (REPO_ROOT / "dev", REPO_ROOT / "tools" / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bench  # noqa: E402

try:  # the benchmark is a development tool: its erase metrics need SciPy, which the build/CI env does not install
    import scipy  # noqa: F401
    HAVE_SCIPY = True
except ImportError:
    HAVE_SCIPY = False


def _page(tmp: Path, orig: np.ndarray, erased: np.ndarray, items: list[dict]) -> Path:
    (tmp / "pages").mkdir()
    (tmp / "rendered").mkdir()
    Image.fromarray(orig).save(tmp / "pages" / "page_0001.png")
    Image.fromarray(erased).save(tmp / "rendered" / "page_0001_erased.png")
    (tmp / "rendered" / "page_0001_erased.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    return tmp


def _item(box: list[int], **kw) -> dict:
    return {"id": "A", "mode": "solid", "rbox": None, "rotate": 0, "box": box, "bg_rgb": [255, 255, 255],
            "fg_rgb": [0, 0, 0], "src_boxes": [box], **kw}


@unittest.skipUnless(HAVE_SCIPY, "SciPy not installed (benchmark-only dependency)")
class TestEraseMetrics(unittest.TestCase):
    def test_leftover_glyph_counts_and_a_crossing_line_does_not(self) -> None:
        orig = np.full((200, 400), 255, dtype=np.uint8)
        orig[80:120, 100:110] = 0  # glyph strokes
        orig[80:120, 150:160] = 0
        orig[100:102, 0:400] = 0  # a rule running through the label and beyond
        erased = np.full_like(orig, 255)
        erased[100:102, 0:400] = 0  # the rule survives (correct)
        erased[80:120, 150:160] = orig[80:120, 150:160]  # one glyph left behind
        with tempfile.TemporaryDirectory() as t:
            wd = _page(Path(t), orig, erased, [_item([90, 70, 200, 130])])
            detail: list = []
            m = bench._erase_metrics(wd, 1, detail)
        self.assertEqual(m["erase_residue"], 1)
        self.assertGreaterEqual(m["erase_residue_px"], 380)
        self.assertLess(m["erase_residue_px"], 420)  # the rule's pixels are not counted
        self.assertEqual(m["erase_damage"], 0)

    def test_flat_fill_over_stipple_is_damage(self) -> None:
        rng = np.random.default_rng(1)
        orig = np.full((300, 400), 255, dtype=np.uint8)
        for y, x in rng.integers(0, [300, 400], size=(900, 2)):
            orig[y:y + 3, x:x + 3] = 0  # stipple dots
        orig[130:170, 150:160] = 0  # a glyph
        clean = orig.copy()
        clean[130:170, 150:160] = 255  # only the glyph erased
        flat = orig.copy()
        flat[100:200, 100:300] = 255  # the whole box painted flat: the stipple is gone
        with tempfile.TemporaryDirectory() as ta, tempfile.TemporaryDirectory() as tb:
            good = bench._erase_metrics(_page(Path(ta), orig, clean, [_item([100, 100, 300, 200])]), 1)
            bad = bench._erase_metrics(_page(Path(tb), orig, flat, [_item([100, 100, 300, 200])]), 1)
        self.assertEqual(good["erase_damage"], 0)
        self.assertEqual(bad["erase_damage"], 1)

    def test_small_thin_type_erased_cleanly_is_no_damage(self) -> None:
        orig = np.full((200, 400), 255, dtype=np.uint8)
        for x in range(100, 290, 4):  # thin letter strokes of small type: 1 px wide, 9 px tall, anti-aliased
            orig[95:104, x] = 60
            orig[95:104, x + 1] = 200
        erased = np.full_like(orig, 255)
        with tempfile.TemporaryDirectory() as t:
            m = bench._erase_metrics(_page(Path(t), orig, erased, [_item([98, 93, 292, 106])]), 1)
        self.assertEqual(m["erase_damage"], 0)

    def test_engine_without_erased_page_gives_no_value(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(bench._erase_metrics(Path(t), 1), {})


class TestStyleCheck(unittest.TestCase):
    REC = {"text": "X", "rotate": 320, "size_px": 41, "bold": False, "lines": 1}

    def test_matching_style_passes(self) -> None:
        ok, _ = bench._style_ok({"text": "X", "rotate": 319, "size": [36, 50], "bold": False, "lines": 1}, self.REC)
        self.assertTrue(ok)

    def test_each_mismatch_fails(self) -> None:
        for exp in ({"rotate": 0}, {"size": [44, 50]}, {"bold": True}, {"lines": 2}):
            ok, detail = bench._style_ok({"text": "X", **exp}, self.REC)
            self.assertFalse(ok, detail)

    def test_angle_wraps_around(self) -> None:
        ok, _ = bench._style_ok({"text": "X", "rotate": 359}, {**self.REC, "rotate": 1})
        self.assertTrue(ok)


class TestExtraSpans(unittest.TestCase):
    def test_word_spans_outside_every_region(self) -> None:
        regions = [{"box": [0, 0, 100, 50], "text": "Label"}]
        spans = [
            {"box": [10, 10, 90, 40], "text": "Label"},  # inside a region
            {"box": [200, 10, 300, 40], "text": "Stray words"},  # extra
            {"box": [200, 60, 300, 90], "text": "12.5"},  # no word: a number
        ]
        self.assertEqual(bench._extra_spans(spans, regions, lambda s: False), 1)


if __name__ == "__main__":
    unittest.main()
