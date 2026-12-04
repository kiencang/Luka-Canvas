"""Erasing text on scanned / stippled backgrounds: only the letters go, grain, dots and chart curves stay."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from texture_erase import erase_glyphs_textured, textured_background  # noqa: E402

FONT = REPO_ROOT / "tools" / "assets" / "fonts" / "NotoSans-Regular.ttf"
BOX = (100, 120, 420, 170)  # the label's box


CURVE = ((300, 300), (360, 0))  # crosses the label's box right of its letters
TOUCHING = ((0, 250), (520, 60))  # runs through the letters


def _scan(stipple: bool, curve: tuple = CURVE) -> tuple[np.ndarray, np.ndarray]:
    """A 300x520 grey scan page with grain (and a stipple field), a chart curve, and the label "SAMPLE".
    Returns the page and the mask of the letters' ink."""
    rng = np.random.default_rng(3)
    page = np.clip(rng.normal(232, 6, (300, 520)), 0, 255)
    if stipple:
        for y in range(4, 300, 11):
            for x in range(4 + (y // 11) % 2 * 5, 520, 11):
                page[y:y + 3, x:x + 3] = 40
    img = Image.fromarray(page.astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.line(list(curve), fill=20, width=3)
    letters = Image.new("L", img.size, 0)
    ImageDraw.Draw(letters).text((110, 122), "SAMPLE", font=ImageFont.truetype(str(FONT), 40), fill=255)
    arr = np.asarray(img).copy()
    mask = np.asarray(letters) > 128
    arr[mask] = 15
    return np.stack([arr] * 3, axis=2), mask


@unittest.skipUnless(FONT.is_file(), "bundled font not available")
class TestTextureErase(unittest.TestCase):
    def test_clean_digital_paper_is_not_textured(self) -> None:
        page = np.full((300, 520, 3), 255, dtype=np.uint8)
        page[130:160, 120:400] = 0
        self.assertFalse(textured_background(page, BOX, (255, 255, 255), (0, 0, 0)))

    def test_scan_grain_is_textured(self) -> None:
        page, _ = _scan(stipple=False)
        self.assertTrue(textured_background(page, BOX, (232, 232, 232), (15, 15, 15)))

    def test_letters_go_curve_and_dots_stay(self) -> None:
        page, letters = _scan(stipple=True)
        arr = page.copy()
        self.assertTrue(erase_glyphs_textured(arr, page, BOX, (232, 232, 232), (15, 15, 15), 30, [list(BOX)]))
        before, after = page.mean(axis=2), arr.mean(axis=2)
        ys = np.arange(0, 300)
        xs = np.round(300 + (300 - ys) * 60 / 300).astype(int)
        # the curve crossing the label's box survives
        self.assertGreater(np.mean([after[y, x] < 100 for y, x in zip(ys, xs, strict=True)]), 0.95)
        # the letters are gone
        self.assertLess((after[letters] < 100).mean(), 0.1)
        # stipple dots away from the letters are untouched; the box was not painted flat
        far = ~np.asarray(Image.fromarray(letters.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(13))).astype(bool)
        x1, y1, x2, y2 = BOX
        box = np.zeros_like(letters)
        box[y1:y2, x1:x2] = True
        dots = (before < 100) & far & box
        self.assertGreater(dots.sum(), 30)
        self.assertGreater((after[dots] < 100).mean(), 0.9)

    def test_letters_fused_to_a_curve_fall_back_to_a_fill(self) -> None:
        page, _ = _scan(stipple=True, curve=TOUCHING)
        arr = page.copy()
        self.assertFalse(erase_glyphs_textured(arr, page, BOX, (232, 232, 232), (15, 15, 15), 30, [list(BOX)]))
        self.assertTrue((arr == page).all())


if __name__ == "__main__":
    unittest.main()
