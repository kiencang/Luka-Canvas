"""Unit tests for page-consistent OCR typography estimation (size, boldness, color)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ocr_style import _cluster_sizes, estimate_page_styles, glyph_height_ratio  # noqa: E402
from render_engine import find_fonts_dir  # noqa: E402


class _Page:
    """Synthetic 'scanned' page: draws words and records Tesseract-like tight word boxes."""

    def __init__(self, w: int = 1400, h: int = 900) -> None:
        self.img = Image.new("RGB", (w, h), (255, 255, 255))
        self.draw = ImageDraw.Draw(self.img)
        fonts_dir = find_fonts_dir(REPO_ROOT)
        self._fonts = {False: fonts_dir / "NotoSans-Regular.ttf", True: fonts_dir / "NotoSans-Bold.ttf"}

    def line(self, x: int, y: int, text: str, size: int, bold: bool = False, color=(20, 20, 20)) -> dict:
        font = ImageFont.truetype(str(self._fonts[bold]), size)
        words = []
        cx = x
        for word in text.split(" "):
            self.draw.text((cx, y), word, font=font, fill=color)
            left, t, r, b = self.draw.textbbox((cx, y), word, font=font)
            # Tesseract trims i-dots/accents off lowercase words: emulate by clipping above x-height
            if not any(ch.isupper() or ch.isdigit() or ch in "bdfhklt" for ch in word):
                t = max(t, self.draw.textbbox((cx, y), "x", font=font)[1])
            words.append([left, t, r, b, word])
            cx = r + int(size * 0.3)
        return {
            "box": [min(wd[0] for wd in words), min(wd[1] for wd in words), max(wd[2] for wd in words), max(wd[3] for wd in words)],
            "text": text,
            "words": words,
        }

    def array(self) -> np.ndarray:
        return np.array(self.img)


class TestOcrStyle(unittest.TestCase):
    def test_glyph_height_ratio_classes(self) -> None:
        self.assertAlmostEqual(glyph_height_ratio("Bore"), 0.74)
        self.assertAlmostEqual(glyph_height_ratio("size"), 0.74)  # i-dot reaches ascender height
        self.assertAlmostEqual(glyph_height_ratio("Stroke\\Item"), 0.74)  # backslash sits on the baseline
        self.assertAlmostEqual(glyph_height_ratio("[Note1]"), 0.95)
        self.assertAlmostEqual(glyph_height_ratio("sure"), 0.56)

    def test_body_text_gets_one_size_and_no_shape_dependent_bold(self) -> None:
        pg = _Page()
        body = [
            "TACQ series cylinder is designed with double guide rod",
            "Make sure the non-rotating accuracy of the fixing plate",
            "bracket and cylinder, which may cause damage",
            "is in the retraction state.",
            "on seals and air leakage or malfunction.",
            "may cause or",
            "sure source",
        ]
        spans = [pg.line(40, 40 + 40 * i, t, 24) for i, t in enumerate(body)]
        spans.append(pg.line(40, 400, "Installation and application", 34, bold=True))
        spans.append(pg.line(40, 470, "Bore size", 24, bold=True))
        spans.append(pg.line(300, 470, "Without magnet", 24, bold=True))
        estimate_page_styles(pg.array(), spans)

        body_sizes = {s["style"]["size_px"] for s in spans[: len(body)]}
        self.assertEqual(len(body_sizes), 1, [(s["text"], s["style"]) for s in spans])
        self.assertLessEqual(abs(next(iter(body_sizes)) - 24), 2)
        for s in spans[: len(body)]:
            self.assertFalse(s["style"]["bold"], s)
            self.assertEqual(s["style"]["color"], "#111111", s)
        for s in spans[len(body) :]:
            self.assertTrue(s["style"]["bold"], s)
        self.assertGreaterEqual(spans[len(body)]["style"]["size_px"], 31)

    def test_table_rules_and_stretched_boxes_do_not_inflate_size(self) -> None:
        pg = _Page()
        spans = [pg.line(40, 40 + 40 * i, "With magnet and without", 24) for i in range(6)]
        cell = pg.line(400, 300, "With magnet", 24)
        x1, y1, x2, y2 = cell["box"]
        # Table rule 3px under the descenders, vertical rule right after the word, OCR box stretched over both
        pg.draw.line([(x1 - 20, y2 + 4), (x2 + 30, y2 + 4)], fill=(150, 150, 150), width=2)
        pg.draw.line([(x2 + 6, y1 - 30), (x2 + 6, y2 + 30)], fill=(30, 30, 30), width=2)
        cell["words"][-1][2] += 9
        cell["words"][-1][3] += 6
        spans.append(cell)
        estimate_page_styles(pg.array(), spans)
        self.assertEqual(cell["style"]["size_px"], spans[0]["style"]["size_px"], cell)
        self.assertFalse(cell["style"]["bold"], cell)

    def test_colored_small_text_keeps_its_color(self) -> None:
        pg = _Page()
        spans = [pg.line(40, 40 + 40 * i, "regular body text line", 20) for i in range(5)]
        blue = pg.line(40, 300, "Unit", 20, color=(0, 96, 175))
        spans.append(blue)
        estimate_page_styles(pg.array(), spans)
        r, g, b = (int(blue["style"]["color"][i : i + 2], 16) for i in (1, 3, 5))
        self.assertLess(r, 40)
        self.assertGreater(b, 140)

    def test_cluster_sizes_snaps_levels_around_dominant_body(self) -> None:
        sizes = [20.0, 21.0, 21.5, 22.0, 22.5, 23.5, 19.6, 30.0, 31.0, 52.0]
        weights = [20.0] * 7 + [10.0, 10.0, 8.0]
        out = _cluster_sizes(sizes, weights)
        self.assertEqual(len(set(out[:7])), 1, out)
        self.assertEqual(out[7], out[8])
        self.assertNotEqual(out[0], out[7])
        self.assertEqual(out[9], 52.0)


if __name__ == "__main__":
    unittest.main()
