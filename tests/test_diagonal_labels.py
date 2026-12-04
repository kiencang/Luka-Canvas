"""Slanted chart labels on scanned pages: detection, deskewed OCR, merge into the page spans, and erasing."""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from diagonal_labels import (  # noqa: E402
    _stroke_mask,
    erase_slanted_glyphs,
    find_slanted_chains,
    ocr_slanted_labels,
    rbox_polygon,
    slant_colors,
)
from ocr_parser import find_tesseract_bin  # noqa: E402
from render_engine import _merged_rbox  # noqa: E402
from rotated_labels import merge_rotated_labels  # noqa: E402

FONT = REPO_ROOT / "tools" / "assets" / "fonts" / "NotoSans-Regular.ttf"
CENTER = (700, 500)


def _tesseract() -> tuple[Path, Path] | None:
    try:
        return find_tesseract_bin(REPO_ROOT)
    except FileNotFoundError:
        return None


def _slanted_page(text: str = "NORMAL OPERATION", angle: float = 40.0, grid: bool = True) -> Image.Image:
    """A 1400x1000 page with `text` set at `angle` degrees (CCW) around CENTER, crossed by a grid line."""
    font = ImageFont.truetype(str(FONT), 40)
    strip = Image.new("L", (900, 120), 255)
    ImageDraw.Draw(strip).text((450, 60), text, font=font, fill=0, anchor="mm")
    turned = strip.rotate(angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
    page = Image.new("L", (1400, 1000), 255)
    page.paste(turned, (CENTER[0] - turned.width // 2, CENTER[1] - turned.height // 2))
    if grid:
        ImageDraw.Draw(page).line([(100, CENTER[1]), (1300, CENTER[1])], fill=0, width=3)
    return page


class TestDetection(unittest.TestCase):
    @unittest.skipUnless(FONT.is_file(), "bundled font not available")
    def test_slanted_line_found_with_its_angle(self) -> None:
        chains = find_slanted_chains(np.asarray(_slanted_page(grid=False)))
        self.assertEqual(len(chains), 1)
        cx, cy, length, thick, ang = chains[0]
        self.assertAlmostEqual(ang, 40.0, delta=3.0)
        self.assertLess(math.hypot(cx - CENTER[0], cy - CENTER[1]), 30)
        self.assertGreater(length, 4 * thick)

    @unittest.skipUnless(FONT.is_file(), "bundled font not available")
    def test_horizontal_text_is_not_a_candidate(self) -> None:
        page = Image.new("L", (1400, 1000), 255)
        font = ImageFont.truetype(str(FONT), 40)
        for k in range(6):
            ImageDraw.Draw(page).text((100, 100 + 70 * k), "Horizontal body text line here", font=font, fill=0)
        self.assertEqual(find_slanted_chains(np.asarray(page)), [])


class TestStrokeMask(unittest.TestCase):
    def test_long_thin_stroke_is_not_a_glyph(self) -> None:
        dark = np.zeros((60, 600), dtype=bool)
        dark[50:53, 10:590] = True  # a curve running along the strip
        dark[0:60, 300:303] = True  # a grid line crossing it
        dark[15:45, 40:60] = True  # glyph-sized blobs
        dark[15:45, 70:90] = True
        strokes = _stroke_mask(dark, 60)
        self.assertTrue(strokes[51, 200])
        self.assertTrue(strokes[5, 301])
        self.assertFalse(strokes[30, 50])
        self.assertFalse(strokes[30, 80])


class TestMerge(unittest.TestCase):
    def test_slanted_label_replaces_garbage_in_its_band_only(self) -> None:
        rbox = [700.0, 500.0, 600.0, 60.0]
        label = {"box": [470, 307, 930, 693], "text": "NORMAL OPERATION", "conf": 95.0, "source": "ocr",
                 "rbox": rbox, "style": {"rotate": 40}}
        in_band = {"box": [680, 480, 720, 520], "text": "^:;", "conf": 30.0, "source": "ocr", "style": {}}
        # inside the label's axis bounds but far off its band: a tick number of the chart
        off_band = {"box": [480, 320, 520, 350], "text": "100", "conf": 90.0, "source": "ocr", "style": {}}
        merged = merge_rotated_labels([in_band, off_band], [label])
        texts = [s["text"] for s in merged]
        self.assertIn("NORMAL OPERATION", texts)
        self.assertIn("100", texts)
        self.assertNotIn("^:;", texts)


class TestErase(unittest.TestCase):
    @unittest.skipUnless(FONT.is_file(), "bundled font not available")
    def test_glyphs_go_and_the_crossing_grid_line_stays(self) -> None:
        page = _slanted_page()
        orig = np.asarray(page.convert("RGB")).copy()
        (cx, cy, length, thick, ang), = find_slanted_chains(np.asarray(page.convert("L")))
        rbox = [cx, cy, length, thick]
        bg, fg = slant_colors(orig, rbox, ang)
        self.assertGreater(min(bg), 230)
        self.assertLess(max(fg), 100)
        arr = orig.copy()
        erase_slanted_glyphs(arr, orig, rbox, ang, bg)
        gray_before = orig.mean(axis=2)
        gray_after = arr.mean(axis=2)
        poly = rbox_polygon(rbox, ang)
        xs = [int(p[0]) for p in poly]
        ys = [int(p[1]) for p in poly]
        box = (slice(min(ys), max(ys)), slice(min(xs), max(xs)))
        line_rows = slice(CENTER[1] - 1, CENTER[1] + 2)
        glyph_ink_before = (gray_before[box] < 128).sum() - (gray_before[line_rows, min(xs):max(xs)] < 128).sum()
        glyph_ink_after = (gray_after[box] < 128).sum() - (gray_after[line_rows, min(xs):max(xs)] < 128).sum()
        self.assertGreater(glyph_ink_before, 1000)
        self.assertLess(glyph_ink_after, 0.05 * glyph_ink_before)
        # the grid line through the label survives, gaps included
        self.assertGreater((gray_after[CENTER[1], 150:1250] < 128).mean(), 0.97)


    @unittest.skipUnless(FONT.is_file(), "bundled font not available")
    def test_dashes_of_a_chart_curve_inside_the_rectangle_stay(self) -> None:
        page = _slanted_page(grid=False)
        (cx, cy, length, thick, ang), = find_slanted_chains(np.asarray(page))
        letters = np.asarray(page) < 128
        rad = math.radians(ang)
        ux, uy, nx, ny = math.cos(rad), -math.sin(rad), math.sin(rad), math.cos(rad)
        off = -0.42 * thick  # a dashed curve running along the label, above its letters but inside the rectangle
        d = ImageDraw.Draw(page)
        for k in range(-5, 6):
            a, b = 40 * k - 12, 40 * k + 12
            d.line([(cx + a * ux + off * nx, cy + a * uy + off * ny), (cx + b * ux + off * nx, cy + b * uy + off * ny)],
                   fill=0, width=3)
        orig = np.asarray(page.convert("RGB")).copy()
        dash_px = [(int(round(cx + 40 * k * ux + off * nx)), int(round(cy + 40 * k * uy + off * ny))) for k in range(-5, 6)]
        self.assertTrue(all(orig[y, x].mean() < 128 for x, y in dash_px))
        arr = orig.copy()
        erase_slanted_glyphs(arr, orig, [cx, cy, length, thick], ang, slant_colors(orig, [cx, cy, length, thick], ang)[0])
        kept = sum(arr[y, x].mean() < 128 for x, y in dash_px)
        self.assertGreaterEqual(kept, 10)
        # the letters themselves are gone
        self.assertLess((arr[letters].mean(axis=1) < 128).mean(), 0.05)


@unittest.skipIf(_tesseract() is None or not FONT.is_file(), "portable Tesseract or bundled font not available")
class TestSlantedOcr(unittest.TestCase):
    def test_label_read_upright_with_its_rotation(self) -> None:
        exe, td = _tesseract()
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "page.png"
            _slanted_page(angle=-40.0).convert("RGB").save(png)
            found = ocr_slanted_labels(png, exe, td)
        self.assertEqual(len(found), 1)
        span, meas = found[0]
        self.assertEqual(span["text"], "NORMAL OPERATION")
        self.assertEqual(span["rotate"], 320)
        self.assertEqual(len(span["rbox"]), 4)
        self.assertIsNotNone(meas["em"])
        # the crossing grid line is not measured as part of the glyphs
        self.assertLess(meas["em"], 60)


class TestMultiLine(unittest.TestCase):
    @unittest.skipUnless(FONT.is_file(), "bundled font not available")
    def test_two_line_label_gives_one_chain_per_line(self) -> None:
        font = ImageFont.truetype(str(FONT), 40)
        strip = Image.new("L", (900, 200), 255)
        d = ImageDraw.Draw(strip)
        d.text((450, 75), "COMPARABLE LIFE", font=font, fill=0, anchor="mm")
        d.text((450, 125), "FOR ROTATING BEARINGS", font=font, fill=0, anchor="mm")
        turned = strip.rotate(48, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC)
        page = Image.new("L", (1400, 1200), 255)
        page.paste(turned, (700 - turned.width // 2, 600 - turned.height // 2))
        chains = find_slanted_chains(np.asarray(page))
        self.assertEqual(len(chains), 2)
        for *_, ang in chains:
            self.assertAlmostEqual(ang, 48.0, delta=3.0)

    def test_lines_of_one_label_share_one_rectangle(self) -> None:
        # two parallel lines 50 px apart across a 40 degree slant
        rad = math.radians(40)
        nx, ny = math.sin(rad), math.cos(rad)  # unit normal of the slant (image y down)
        a = {"rbox": [700.0, 500.0, 400.0, 60.0], "style": {"rotate": 40}}
        b = {"rbox": [700.0 + 50 * nx, 500.0 + 50 * ny, 500.0, 60.0], "style": {"rotate": 41}}
        cx, cy, length, thick = _merged_rbox([a, b])
        self.assertAlmostEqual(length, 500.0, delta=12)
        self.assertAlmostEqual(thick, 110.0, delta=12)
        self.assertAlmostEqual(cx, 700 + 25 * nx, delta=3)
        self.assertAlmostEqual(cy, 500 + 25 * ny, delta=3)
        self.assertIsNone(_merged_rbox([a, {"box": [0, 0, 10, 10], "style": {}}]))
        self.assertIsNone(_merged_rbox([a, {"rbox": b["rbox"], "style": {"rotate": 60}}]))


if __name__ == "__main__":
    unittest.main()
