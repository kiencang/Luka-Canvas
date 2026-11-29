"""Unit tests for render_engine: ring sampling, vertical gradient, stroke_mask, NFC Vietnamese, glyph fallback, rotation, Auto-QA."""

from __future__ import annotations

import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from render_engine import FontRegistry, _erase_box, _sample_ring_and_mode, find_fonts_dir, render_page  # noqa: E402


class TestRenderEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fonts = FontRegistry(find_fonts_dir(REPO_ROOT))

    def test_per_run_glyph_fallback_for_technical_symbols(self) -> None:
        runs = self.fonts.split_runs("Đường kính ≤ 40µm Φ20 ①", "normal", False)
        families = {fam for fam, _ in runs}
        self.assertIn("normal", families)
        self.assertIn("fallback", families)
        # Ensure normal Vietnamese characters stay in NotoSans, not switched wholesale to DejaVuSans
        self.assertEqual(runs[0][0], "normal")
        self.assertTrue(runs[0][1].startswith("Đường kính"))

    def test_vertical_gradient_detection_and_erasure(self) -> None:
        # Synthetic 300x120 vertical shaded gradient banner (#DCEAF5 -> #B2CBE0) with dark text in center
        arr = np.zeros((120, 300, 3), dtype=np.uint8)
        top_rgb = np.array([220, 234, 245], dtype=np.float32)
        bot_rgb = np.array([178, 203, 224], dtype=np.float32)
        for y in range(120):
            t = y / 119.0
            arr[y, :, :] = np.round(top_rgb * (1.0 - t) + bot_rgb * t).astype(np.uint8)
        box = (40, 25, 260, 85)
        arr[40:70, 60:240, :] = 20  # dark ink block

        mode, bg_top, bg_bot, fg = _sample_ring_and_mode(arr, box, None)
        self.assertEqual(mode, "gradient_v")
        self.assertIsNotNone(bg_bot)
        self.assertLess(max(fg), 60)

        _erase_box(arr, box, mode, bg_top, bg_bot, fg)
        # Top row inside erased box should stay close to top gradient, bottom close to bottom gradient
        self.assertGreater(float(arr[26, 150, 0]), float(arr[83, 150, 0]) + 10.0)

    def test_stroke_mask_erases_black_text_while_preserving_colored_cad_line(self) -> None:
        arr = np.full((120, 240, 3), 255, dtype=np.uint8)
        # Draw a blue CAD reference line across the middle
        arr[60:63, 10:230, :] = np.array([30, 120, 220], dtype=np.uint8)
        # Draw black text pixels overlapping part of the box
        arr[45:55, 80:160, :] = np.array([15, 15, 15], dtype=np.uint8)

        _erase_box(arr, (60, 35, 180, 85), "stroke_mask", (255, 255, 255), None, (15, 15, 15))
        # Black text region erased back to white
        self.assertGreater(float(arr[50, 120].mean()), 240.0)
        # Blue CAD line remains intact (blue channel stays much higher than red channel)
        self.assertGreater(int(arr[61, 120, 2]) - int(arr[61, 120, 0]), 100)

    def test_render_page_table_cell_snap_nfc_rotation_and_qa_warnings(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_rend_test_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            # Build synthetic 600x400 white canvas with a crisp black table cell [40, 40, 200, 100]
            im = Image.new("RGB", (600, 400), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            draw.rectangle([40, 40, 200, 100], outline=(0, 0, 0), width=2)
            # Draw stray ')' inside the cell that must be wiped by cell snapping
            draw.text((185, 55), ")", fill=(0, 0, 0))
            im.save(work / "pages" / "page_0001.png")

            barriers = {
                "h_lines": [[40.0, 40.0, 200.0, 40.0], [40.0, 100.0, 200.0, 100.0]],
                "v_lines": [[40.0, 40.0, 40.0, 100.0], [200.0, 40.0, 200.0, 100.0]],
            }
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps(barriers), encoding="utf-8")

            spans = {
                "page": 1,
                "width_px": 600,
                "height_px": 400,
                "spans": [
                    {"id": "S1", "box": [55, 55, 175, 85], "text": "Operating pressure", "style": {"bold": True, "size_px": 20, "color": "#111111", "rotate": 0}},
                    {"id": "S2", "box": [184, 55, 192, 75], "text": ")", "likely_keep": True, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
                    {"id": "S3", "box": [260, 60, 290, 220], "text": "Thrust (N)", "style": {"bold": True, "size_px": 18, "color": "#111111", "rotate": 90}},
                ],
            }
            (work / "pages" / "page_0001_spans.json").write_text(json.dumps(spans), encoding="utf-8")

            # Use NFD Vietnamese text to prove NFC normalization works cleanly + add 1 tiny-box overflow item
            nfd_vi = unicodedata.normalize("NFD", "Áp suất làm việc ≤ 0.7")
            trans = {
                "page": 1,
                "items": [
                    {"id": "T_CELL", "span_ids": ["S1"], "text": nfd_vi, "align": "center"},
                    {"id": "T_ROT90", "span_ids": ["S3"], "text": "Lực đẩy (N)", "rotate": 90, "align": "center"},
                    {"id": "T_OVF", "box": [360, 50, 410, 66], "text": "Chuỗi văn bản quá dài chắc chắn tràn ô hẹp này", "multiline": False, "expand": False},
                ],
            }
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            self.assertEqual(res["errors"], [])
            self.assertEqual(res["rendered_items"], 3)
            self.assertTrue(any("OVERFLOW" in w and "T_OVF" in w for w in res["warnings"]), res["warnings"])

            # Verify black table border at x=40 and y=40 was NOT erased by cell snapping
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            self.assertLess(float(out_arr[40, 120].mean()), 30.0, "top table border must remain intact")
            self.assertLess(float(out_arr[70, 40].mean()), 30.0, "left table border must remain intact")
            self.assertLess(float(out_arr[70, 200].mean()), 30.0, "right table border must remain intact")
            # Verify layout.json recorded normalized NFC Vietnamese
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            t_cell = next(r for r in layout["translated"] if r["id"] == "T_CELL")
            self.assertEqual(t_cell["text"], unicodedata.normalize("NFC", nfd_vi))
            # Verify snapped cell covered x=43..197 (wiping stray ')' at x=185)
            self.assertEqual(t_cell["box"], [43, 43, 197, 97])


if __name__ == "__main__":
    unittest.main()
