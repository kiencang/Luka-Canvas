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
TOUCHING = ((0, 250), (520, 60))  # a straight line through the letters
CURVED = tuple((x, 145 + 40 * np.sin(x / 25.0)) for x in range(0, 521, 4))  # a wavy curve through them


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

    def test_light_text_on_dark_is_left_to_the_fill(self) -> None:
        page = np.zeros((300, 520, 3), dtype=np.uint8)
        page[:] = (0, 110, 160)
        page[130:160, 120:400] = 255
        arr = page.copy()
        self.assertFalse(erase_glyphs_textured(arr, page, BOX, (0, 110, 160), (255, 255, 255), 30, [list(BOX)],
                                               colour_ink=True))
        self.assertTrue((arr == page).all())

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

    def test_letters_touching_a_straight_line_go_and_the_line_stays(self) -> None:
        page, letters = _scan(stipple=True, curve=TOUCHING)
        arr = page.copy()
        self.assertTrue(erase_glyphs_textured(arr, page, BOX, (232, 232, 232), (15, 15, 15), 30, [list(BOX)]))
        after = arr.mean(axis=2)
        xs = np.arange(0, 520)
        ys = np.round(250 - xs * 190 / 520).astype(int)
        self.assertGreater(np.mean([after[y, x] < 100 for y, x in zip(ys, xs, strict=True)]), 0.9)
        on_line = np.zeros_like(letters)
        on_line[ys, xs] = True
        on_line = np.asarray(Image.fromarray(on_line.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(7))) > 0
        self.assertLess((after[letters & ~on_line] < 100).mean(), 0.1)

    def test_letters_fused_to_a_curve_fall_back_to_a_fill(self) -> None:
        page, _ = _scan(stipple=True, curve=CURVED)
        arr = page.copy()
        self.assertFalse(erase_glyphs_textured(arr, page, BOX, (232, 232, 232), (15, 15, 15), 30, [list(BOX)]))
        self.assertTrue((arr == page).all())

    def test_drawing_label_keeps_extension_and_coloured_lines(self) -> None:
        img = Image.new("RGB", (400, 200), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.text((100, 85), "Adjust Stroke", font=ImageFont.truetype(str(FONT), 22), fill=(17, 17, 17))
        letters = np.asarray(img).mean(axis=2) < 128
        d.line([(178, 40), (178, 160)], fill=(17, 17, 17), width=2)  # an extension line crossing the label
        d.line([(90, 98), (300, 98)], fill=(0, 0, 255), width=2)  # a blue centre line
        page = np.asarray(img).copy()
        arr = page.copy()
        # OCR split the line at the extension line: the letter under it lies between the two spans
        spans = [[100, 88, 172, 112], [184, 88, 250, 112]]
        self.assertTrue(erase_glyphs_textured(arr, page, (98, 86, 252, 114), (255, 255, 255), (17, 17, 17), 22,
                                              spans, colour_ink=True))
        after = arr.mean(axis=2)
        self.assertGreater((after[40:160, 178] < 128).mean(), 0.95)  # the extension line is whole
        self.assertTrue((arr[98, 90:300, 2] > 200).mean() > 0.9 and (arr[98, 90:300, 0] < 100).mean() > 0.6)
        near_lines = np.zeros_like(letters)
        near_lines[:, 175:182] = True
        near_lines[95:102, :] = True
        self.assertLess((after[letters & ~near_lines] < 128).mean(), 0.05)

    def test_small_label_with_a_leader_line_goes_whole_and_the_leader_stays(self) -> None:
        img = Image.new("RGB", (400, 120), (255, 255, 255))
        d = ImageDraw.Draw(img)
        # small type of thin, anti-aliased strokes, lighter than the text colour sampled for the label
        d.text((60, 50), "Analog monitor connector (CN5)", font=ImageFont.truetype(str(FONT), 10), fill=(70, 70, 70))
        letters = np.asarray(img).mean(axis=2) < 200
        d.line([(250, 58), (330, 58)], fill=(35, 31, 32), width=1)  # the leader starts inside the label's box
        page = np.asarray(img).copy()
        arr = page.copy()
        ys, xs = np.nonzero(letters)
        span = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        self.assertTrue(erase_glyphs_textured(arr, page, (span[0] - 2, span[1] - 4, 275, span[3] + 4),
                                              (255, 255, 255), (35, 31, 32), 13, [span], colour_ink=True))
        after = arr.mean(axis=2)
        self.assertGreater((after[58, 252:330] < 128).mean(), 0.95)  # the leader is whole
        self.assertLess((after[letters] < 200).mean(), 0.03)  # thin small letters leave no bits behind


if __name__ == "__main__":
    unittest.main()
