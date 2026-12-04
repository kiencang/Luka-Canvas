"""Unit tests for render_engine: ring sampling, vertical gradient, stroke_mask, NFC Vietnamese, glyph fallback, rotation, Auto-QA."""

from __future__ import annotations

import json
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from layout_barriers import safe_expand_box  # noqa: E402
from render_engine import (  # noqa: E402
    FontRegistry,
    _erase_box,
    _reflow_text,
    _sample_ring_and_mode,
    _single_source_row,
    _wrap_text,
    find_fonts_dir,
    render_page,
)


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

    def _render_with(
        self, spans: list[dict], items: list[dict], figure: tuple[int, int, int, int] = (300, 150, 500, 350)
    ) -> tuple[dict, dict]:
        with tempfile.TemporaryDirectory(prefix="luka_rend_p0_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)
            im = Image.new("RGB", (800, 500), (255, 255, 255))
            # A "figure" in the middle that must survive scattered-group mistakes
            ImageDraw.Draw(im).rectangle(list(figure), fill=(30, 90, 160))
            im.save(work / "pages" / "page_0001.png")
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps({"h_lines": [], "v_lines": []}))
            (work / "pages" / "page_0001_spans.json").write_text(
                json.dumps({"page": 1, "width_px": 800, "height_px": 500, "spans": spans}), encoding="utf-8"
            )
            (work / "translations" / "page_0001.json").write_text(
                json.dumps({"page": 1, "items": items}, ensure_ascii=False), encoding="utf-8"
            )
            res = render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            res["figure_pixel"] = arr[(figure[1] + figure[3]) // 2, (figure[0] + figure[2]) // 2].tolist()
            return res, layout

    @staticmethod
    def _style() -> dict:
        return {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}

    def test_scattered_span_group_is_rejected_and_does_not_wipe_figure(self) -> None:
        spans = [
            {"id": "S1", "box": [20, 20, 140, 42], "text": "Main circuit", "style": self._style()},
            {"id": "S2", "box": [640, 440, 760, 462], "text": "Main circuit", "style": self._style()},
        ]
        res, layout = self._render_with(spans, [{"id": "T1", "span_ids": ["S1", "S2"], "text": "Mạch chính"}])
        self.assertTrue(any("GROUP_SPREAD" in e for e in res["errors"]), res["errors"])
        self.assertEqual(res["figure_pixel"], [30, 90, 160], "figure between the labels must stay untouched")
        self.assertEqual(layout["translated"], [])

    def test_labels_strung_along_one_row_are_rejected_too(self) -> None:
        # Thin bounding box (so the area ratio stays small) but the labels sit in different figures far apart
        spans = [
            {"id": "S1", "box": [20, 100, 140, 122], "text": "Connector", "style": self._style()},
            {"id": "S2", "box": [330, 100, 450, 122], "text": "Connector", "style": self._style()},
            {"id": "S3", "box": [640, 100, 760, 122], "text": "Connector", "style": self._style()},
        ]
        res, _ = self._render_with(spans, [{"id": "T1", "span_ids": ["S1", "S2", "S3"], "text": "Đầu nối"}])
        self.assertTrue(any("GROUP_SPREAD" in e and "line-heights apart" in e for e in res["errors"]), res["errors"])

    def test_one_text_line_split_into_many_spans_is_not_flagged_as_spread(self) -> None:
        # OCR often cuts a single line into several adjacent word spans; only gaps between neighbours count
        xs = [(20, 60), (68, 200), (208, 400), (408, 700)]
        spans = [{"id": f"S{i}", "box": [a, 100, b, 122], "text": f"w{i}", "style": self._style()} for i, (a, b) in enumerate(xs)]
        res, _ = self._render_with(spans, [{"id": "T1", "span_ids": [f"S{i}" for i in range(4)], "text": "Một dòng chữ dài"}])
        self.assertFalse(any("GROUP_SPREAD" in e for e in res["errors"]), res["errors"])

    def test_scattered_span_group_can_be_forced(self) -> None:
        spans = [
            {"id": "S1", "box": [20, 20, 140, 42], "text": "A", "style": self._style()},
            {"id": "S2", "box": [640, 440, 760, 462], "text": "B", "style": self._style()},
        ]
        res, _ = self._render_with(spans, [{"id": "T1", "span_ids": ["S1", "S2"], "text": "AB", "allow_spread": True}])
        self.assertFalse(any("GROUP_SPREAD" in e for e in res["errors"]), res["errors"])

    def test_stacked_paragraph_lines_are_not_flagged_as_spread(self) -> None:
        spans = [
            {"id": f"S{i}", "box": [20, 20 + i * 26, 360 - 40 * (i % 2), 42 + i * 26], "text": f"line {i}", "style": self._style()}
            for i in range(4)
        ]
        res, _ = self._render_with(spans, [{"id": "T1", "span_ids": [f"S{i}" for i in range(4)], "text": "Đoạn văn bốn dòng"}])
        self.assertEqual(res["errors"], [])

    def test_manual_box_claims_covered_spans_for_the_searchable_layer(self) -> None:
        spans = [
            {"id": "S1", "box": [20, 20, 140, 42], "text": "Operating pressure(MPa", "style": self._style()},
            {"id": "S2", "box": [600, 400, 700, 422], "text": "Untouched label", "style": self._style()},
        ]
        res, layout = self._render_with(spans, [{"id": "T1", "box": [10, 15, 150, 48], "text": "Áp suất làm việc (MPa)"}])
        self.assertEqual(res["errors"], [])
        self.assertEqual([u["id"] for u in layout["untouched"]], ["S2"], "covered source span must not be re-embedded")

    def test_untouched_english_is_hinted_and_ocr_noise_stays_out_of_layout(self) -> None:
        spans = [
            {"id": "S1", "box": [20, 20, 140, 42], "text": "Operating pressure", "style": self._style(), "source": "native"},
            {"id": "S2", "box": [600, 400, 700, 422], "text": "Forgotten label", "style": self._style(), "source": "native"},
            {"id": "S3", "box": [600, 300, 640, 320], "text": "a9", "conf": 12.0, "source": "ocr", "style": self._style()},
        ]
        res, layout = self._render_with(spans, [{"id": "T1", "span_ids": ["S1"], "text": "Áp suất làm việc"}])
        hints = [w for w in res["warnings"] if "UNTRANSLATED_HINT" in w]
        self.assertEqual(len(hints), 1, res["warnings"])
        self.assertIn("S2", hints[0])
        self.assertNotIn("S3", hints[0])
        self.assertEqual([u["id"] for u in layout["untouched"]], ["S2"])

    def test_adjacent_stacked_lines_do_not_trigger_box_collision(self) -> None:
        spans = [
            {"id": f"S{i}", "box": [20, 20 + i * 24, 220, 42 + i * 24], "text": f"label {i}", "style": self._style(), "source": "native"}
            for i in range(6)
        ]
        items = [{"id": f"T{i}", "span_ids": [f"S{i}"], "text": f"Nhãn số {i}"} for i in range(6)]
        res, _ = self._render_with(spans, items)
        self.assertFalse(any("BOX_COLLISION" in w for w in res["warnings"]), res["warnings"])

    def test_overlapping_translated_texts_still_warn(self) -> None:
        spans = [
            {"id": "S1", "box": [20, 20, 220, 42], "text": "first", "style": self._style(), "source": "native"},
            {"id": "S2", "box": [20, 24, 220, 46], "text": "second", "style": self._style(), "source": "native"},
        ]
        items = [{"id": "T1", "span_ids": ["S1"], "text": "Một"}, {"id": "T2", "span_ids": ["S2"], "text": "Hai"}]
        res, _ = self._render_with(spans, items)
        self.assertTrue(any("BOX_COLLISION" in w for w in res["warnings"]), res["warnings"])

    def test_flat_fill_is_downgraded_to_stroke_mask_when_a_picture_sits_in_the_box(self) -> None:
        # Two labels of one item on the same row with a coloured figure between them: the item's box covers the figure.
        spans = [
            {"id": "S1", "box": [250, 200, 300, 222], "text": "left", "style": self._style(), "source": "native"},
            {"id": "S2", "box": [415, 200, 465, 222], "text": "right", "style": self._style(), "source": "native"},
        ]
        res, layout = self._render_with(
            spans,
            [{"id": "T1", "span_ids": ["S1", "S2"], "text": "Trái phải", "expand": False}],
            figure=(320, 204, 395, 218),
        )
        self.assertEqual(res["errors"], [])
        rec = layout["translated"][0]
        self.assertEqual(rec["bg_mode_used"], "stroke_mask")
        self.assertEqual(res["figure_pixel"], [30, 90, 160], "picture between the labels must survive")

    def _render_labels(
        self,
        items: list[dict],
        spans: list[dict],
        wall_x: int | None = None,
        repeat: dict | None = None,
        shared_repeat: dict | None = None,
    ) -> dict:
        """Render on a blank 900x400 canvas, optionally with a dark vertical wall at `wall_x`; return the layout."""
        with tempfile.TemporaryDirectory(prefix="luka_rend_w2_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)
            im = Image.new("RGB", (900, 400), (255, 255, 255))
            if wall_x is not None:
                ImageDraw.Draw(im).rectangle([wall_x, 0, wall_x + 3, 399], fill=(20, 20, 20))
            im.save(work / "pages" / "page_0001.png")
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps({"h_lines": [], "v_lines": []}))
            (work / "pages" / "page_0001_spans.json").write_text(
                json.dumps({"page": 1, "width_px": 900, "height_px": 400, "spans": spans}), encoding="utf-8"
            )
            page_json: dict = {"page": 1, "items": items}
            if repeat is not None:
                page_json["repeat"] = repeat
            (work / "translations" / "page_0001.json").write_text(
                json.dumps(page_json, ensure_ascii=False), encoding="utf-8"
            )
            if shared_repeat is not None:
                (work / "repeat.json").write_text(json.dumps(shared_repeat, ensure_ascii=False), encoding="utf-8")
            res = render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            layout["_warnings"] = res["warnings"]
            layout["_errors"] = res["errors"]
            layout["_pixels"] = np.array(Image.open(res["out_png"]).convert("L"))
            return layout

    def test_short_label_grows_sideways_into_free_space_instead_of_shrinking(self) -> None:
        spans = [{"id": "S1", "box": [40, 100, 140, 124], "text": "Cap", "source": "native", "style": self._style()}]
        long_vi = "Nắp cuối dùng cho ổ đỡ hoặc mặt bích"
        layout = self._render_labels([{"id": "T1", "span_ids": ["S1"], "text": long_vi}], spans)
        rec = layout["translated"][0]
        self.assertGreater(rec["box"][2] - rec["box"][0], 250, "box must widen into the empty page area")
        self.assertGreaterEqual(rec["size_px"], 18, "text must keep its original 18px size")

    def test_widening_stops_at_foreign_ink(self) -> None:
        spans = [{"id": "S1", "box": [40, 100, 140, 124], "text": "Cap", "source": "native", "style": self._style()}]
        long_vi = "Nắp cuối dùng cho ổ đỡ hoặc mặt bích"
        layout = self._render_labels([{"id": "T1", "span_ids": ["S1"], "text": long_vi}], spans, wall_x=330)
        rec = layout["translated"][0]
        self.assertLess(rec["box"][2], 330, "widened box must not cross the wall")

    def test_dimension_label_boxed_in_is_squeezed_instead_of_overflowing(self) -> None:
        # CAD dimension text between extension lines: no room to widen, so squeeze the condensed face sideways
        spans = [{"id": "S1", "box": [40, 100, 100, 118], "text": "AB+Stroke", "source": "native", "style": self._style()}]
        layout = self._render_labels([{"id": "T1", "span_ids": ["S1"], "text": "AB+Hành trình"}], spans, wall_x=104)
        rec = layout["translated"][0]
        self.assertEqual(rec["font_family"], "condensed")
        self.assertGreaterEqual(rec.get("hscale", 1.0), 0.8)
        self.assertLess(rec.get("hscale", 1.0), 1.0)
        self.assertFalse(any("OVERFLOW" in w for w in layout["_warnings"]), layout["_warnings"])
        ink_cols = np.where((layout["_pixels"][95:125, :] < 128).any(axis=0))[0]
        self.assertLess(int(ink_cols[ink_cols < 104].max()), 104, "squeezed text must stay left of the wall")

    def test_flat_manual_box_holds_one_row_at_the_label_height(self) -> None:
        # a label added with a manual box (no span under it) as tall as the English capitals it replaces
        layout = self._render_labels([{"id": "T1", "box": [40, 100, 300, 150], "text": "Tốc độ mòn"}], [])
        rec = layout["translated"][0]
        self.assertEqual(rec["lines"], 1)
        self.assertGreaterEqual(rec["size_px"], 32)

    def test_text_colour_is_sampled_from_the_stroke_cores(self) -> None:
        # small black type on a scan, in a loose manual box: grey rims outnumber the dark stroke cores
        im = Image.new("RGB", (400, 120), (240, 240, 240))
        font = ImageFont.truetype(str(REPO_ROOT / "tools" / "assets" / "fonts" / "NotoSans-Regular.ttf"), 20)
        ImageDraw.Draw(im).text((60, 40), "WEAR RATE", font=font, fill=(0, 0, 0))
        im = im.filter(ImageFilter.GaussianBlur(0.5))
        _, _, _, fg = _sample_ring_and_mode(np.asarray(im), (46, 34, 181, 76), None)
        self.assertLess(max(fg), 40, "thin strokes' grey rims must not make the text colour grey")

    def test_one_row_source_label_is_not_wrapped(self) -> None:
        self.assertTrue(_single_source_row([[40, 100, 80, 144], [90, 102, 160, 140]]))
        self.assertFalse(_single_source_row([[40, 100, 160, 120], [40, 126, 160, 146]]))

    def test_widening_ignores_the_anti_aliased_edge_of_its_own_glyph(self) -> None:
        img = np.full((200, 400), 255, dtype=np.uint8)
        img[100:118, 140] = 210  # faint halo of the label's last stroke, just outside its OCR box
        img[:, 250:253] = 20  # real extension line further right
        box = (40, 100, 140, 118)
        no_halo = safe_expand_box(box, [], [], [], (400, 200), img_gray=img, bg_lum=255.0, max_pad_x=300, max_pad_y=0)
        halo = safe_expand_box(
            box, [], [], [], (400, 200), img_gray=img, bg_lum=255.0, max_pad_x=300, max_pad_y=0, halo_px=2
        )
        self.assertEqual(no_halo[2], 140)
        self.assertGreater(halo[2], 230)
        self.assertLess(halo[2], 250)

    def test_column_of_labels_shares_one_size_and_face(self) -> None:
        texts = ["Dòng ngắn", "Dòng dài vừa đủ nhé", "Vừa phải", "Rất ngắn", "Thêm một dòng"]
        spans = [
            {"id": f"S{i}", "box": [40, 40 + i * 50, 200, 64 + i * 50], "text": f"label {i}", "source": "native", "style": self._style()}
            for i in range(len(texts))
        ]
        items = [{"id": f"T{i}", "span_ids": [f"S{i}"], "text": t} for i, t in enumerate(texts)]
        # A wall just right of the column forbids widening, so every item must fit the same narrow box
        layout = self._render_labels(items, spans, wall_x=215)
        sizes = {r["size_px"] for r in layout["translated"]}
        fams = {r["font_family"] for r in layout["translated"]}
        self.assertEqual(len(sizes), 1, sizes)
        self.assertEqual(len(fams), 1, fams)

    PARA = (
        "Động cơ SureServo có thể lắp theo mọi hướng. Tuy nhiên, hãy lắp ở vị trí ngăn dầu của cơ cấu truyền "
        "động cơ khí thấm vào vỏ động cơ qua phớt trục. Các đầu nối cáp động cơ nên hướng xuống dưới."
    )

    def test_reflow_joins_hard_breaks_but_keeps_paragraph_breaks(self) -> None:
        self.assertEqual(_reflow_text("a b" + chr(10) + "c d"), "a b c d")
        self.assertEqual(_reflow_text("a" + chr(10) * 2 + "b"), "a" + chr(10) * 2 + "b")

    def test_flow_wrap_rescues_a_one_word_last_line_without_adding_lines(self) -> None:
        text = "Một hai ba bốn năm sáu bảy tám chín mười mười một mười hai"
        rescued = 0
        for width in range(250, 420, 7):
            greedy = _wrap_text(text, self.fonts, "normal", False, 20, width, True, "greedy")
            flow = _wrap_text(text, self.fonts, "normal", False, 20, width, True, "flow")
            self.assertEqual(len(greedy), len(flow), "rescue must not add lines")
            self.assertEqual(" ".join(greedy), " ".join(flow), "no word may be lost or reordered")
            for ln in flow:
                self.assertLessEqual(self.fonts.measure_line(ln, "normal", False, 20), width)
            if len(greedy) > 1 and len(greedy[-1].split(" ")) == 1:
                rescued += int(len(flow[-1].split(" ")) > 1)
            else:
                self.assertEqual(greedy, flow, "paragraphs without a widow keep the natural greedy wrap")
        self.assertGreater(rescued, 0, "the scan must contain at least one rescued widow")

    def test_flow_wrap_rescues_widow_found_in_real_sureservo_text(self) -> None:
        text = "Đầu nối CN1 cung cấp giao diện cho ba nhóm tín hiệu:"
        greedy = _wrap_text(text, self.fonts, "normal", False, 39, 983, True, "greedy")
        flow = _wrap_text(text, self.fonts, "normal", False, 39, 983, True, "flow")
        self.assertEqual(len(greedy[-1].split(" ")), 1, "precondition: greedy leaves the word 'hiệu:' alone")
        self.assertGreaterEqual(len(flow[-1].split(" ")), 2)
        self.assertEqual(len(greedy), len(flow))

    def test_reflow_drops_indentation_after_hard_breaks(self) -> None:
        self.assertEqual(_reflow_text("tham chiếu" + chr(10) + "    encoder"), "tham chiếu encoder")

    def test_paragraph_item_ignores_hard_breaks_and_fits_its_box(self) -> None:
        spans = [
            {"id": f"S{i}", "box": [40, 40 + i * 28, 400, 66 + i * 28], "text": f"line {i}", "source": "native", "style": self._style()}
            for i in range(4)
        ]
        hard = self.PARA.replace("truyền ", "truyền" + chr(10))  # translator-style hard break at an English line end
        layout = self._render_labels(
            [{"id": "T1", "span_ids": [f"S{i}" for i in range(4)], "text": hard, "paragraph": True}], spans
        )
        self.assertFalse(any("OVERFLOW" in w for w in layout["_warnings"]), layout["_warnings"])
        rec = layout["translated"][0]
        self.assertEqual(rec["text"], hard, "layout keeps the translator's original text")

    def test_justified_lines_reach_the_right_edge_and_last_line_stays_ragged(self) -> None:
        spans = [
            {"id": f"S{i}", "box": [40, 40 + i * 28, 400, 66 + i * 28], "text": f"line {i}", "source": "native", "style": self._style()}
            for i in range(4)
        ]
        layout = self._render_labels(
            [{"id": "T1", "span_ids": [f"S{i}" for i in range(4)], "text": self.PARA, "justify": True}], spans
        )
        box = layout["translated"][0]["box"]
        pix = layout["_pixels"]
        right_edges = []
        for y in range(box[1], box[3]):
            row = np.where(pix[y, box[0] : box[2] + 4] < 128)[0]
            if row.size:
                right_edges.append(box[0] + int(row.max()))
        self.assertTrue(right_edges)
        full = [e for e in right_edges if e >= box[2] - 8]
        self.assertGreaterEqual(len(full), 2, "interior lines must be stretched to the right edge")
        # the paragraph's last line is not stretched: the lowest inked row ends well short of the edge
        self.assertLess(right_edges[-1], box[2] - 20)

    @staticmethod
    def _label_spans(texts: list[str]) -> list[dict]:
        return [
            {"id": f"S{i}", "box": [40, 40 + i * 40, 200, 64 + i * 40], "text": t, "source": "native",
             "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}}
            for i, t in enumerate(texts)
        ]

    def test_repeat_rule_translates_every_occurrence_without_item_per_label(self) -> None:
        spans = self._label_spans(["Without magnet"] * 5 + ["Other"])
        layout = self._render_labels([], spans, repeat={"Without magnet": {"text": "Không nam châm", "align": "center"}})
        self.assertEqual(layout["_errors"], [])
        self.assertEqual([r["text"] for r in layout["translated"]], ["Không nam châm"] * 5)
        self.assertEqual([u["id"] for u in layout["untouched"]], ["S5"], "the unmatched label stays untouched")

    def test_explicit_item_beats_repeat_rule_and_shared_file_is_used(self) -> None:
        spans = self._label_spans(["Push side", "Push side", "Pull side"])
        layout = self._render_labels(
            [{"id": "T1", "span_ids": ["S0"], "text": "Phía đẩy (đặc biệt)"}],
            spans,
            repeat={"Push side": "Phía đẩy"},
            shared_repeat={"Pull side": "Phía kéo", "Push side": "SAI: bị ghi đè bởi quy tắc trang"},
        )
        texts = {r["id"]: r["text"] for r in layout["translated"]}
        self.assertEqual(texts["T1"], "Phía đẩy (đặc biệt)")
        self.assertEqual(sorted(t for i, t in texts.items() if i != "T1"), ["Phía kéo", "Phía đẩy"])

    def test_invalid_repeat_json_is_reported(self) -> None:
        spans = self._label_spans(["Label"])
        layout = self._render_labels([], spans, repeat={"Label": ""})
        self.assertTrue(any("INVALID_REPEAT" in e for e in layout["_errors"]), layout["_errors"])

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
            # Verify snapped cell covered x=42..198 (wiping stray ')' at x=185 while preserving border at x=40,200)
            self.assertEqual(t_cell["box"], [42, 42, 198, 98])

    def test_diagonal_split_cell_does_not_snap_full_rect(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_diag_test_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            im = Image.new("RGB", (400, 200), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            draw.rectangle([40, 40, 240, 120], outline=(0, 0, 0), width=2)
            draw.line([40, 40, 240, 120], fill=(0, 0, 0), width=2)
            im.save(work / "pages" / "page_0001.png")

            barriers = {
                "h_lines": [[40.0, 40.0, 240.0, 40.0], [40.0, 120.0, 240.0, 120.0]],
                "v_lines": [[40.0, 40.0, 40.0, 120.0], [240.0, 40.0, 240.0, 120.0]],
                "diag_lines": [[40.0, 40.0, 240.0, 120.0]],
            }
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps(barriers), encoding="utf-8")
            spans = {
                "page": 1,
                "width_px": 400,
                "height_px": 200,
                "spans": [
                    {"id": "S1", "box": [145, 48, 230, 68], "text": "Accessories", "style": {"bold": True, "size_px": 16, "color": "#111111", "rotate": 0}},
                ],
            }
            (work / "pages" / "page_0001_spans.json").write_text(json.dumps(spans), encoding="utf-8")
            trans = {"page": 1, "items": [{"id": "T1", "span_ids": ["S1"], "text": "Phụ kiện", "align": "right"}]}
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            # Must NOT snap to full [43, 43, 237, 117] because a diagonal divider crosses the cell
            box = layout["translated"][0]["box"]
            self.assertLess(box[3], 95, f"diagonal cell must not snap to bottom of full cell: {box}")
            # Diagonal slash midpoint (140, 80) must remain dark/intact!
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            self.assertLess(float(out_arr[80, 140].mean()), 60.0, "diagonal divider line must remain intact")

    def test_rotated_vertical_label_expands_along_y_and_preserves_adjacent_border(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_rot_test_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            im = Image.new("RGB", (300, 400), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            # Chart frame vertical border right beside the 90-degree Y-axis label at x=60
            draw.line([60, 40, 60, 360], fill=(0, 0, 0), width=2)
            im.save(work / "pages" / "page_0001.png")

            barriers = {"h_lines": [], "v_lines": [[60.0, 40.0, 60.0, 360.0]], "diag_lines": []}
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps(barriers), encoding="utf-8")
            (work / "pages" / "page_0001_spans.json").write_text(
                json.dumps({"page": 1, "width_px": 300, "height_px": 400, "spans": []}), encoding="utf-8"
            )
            trans = {
                "page": 1,
                "items": [
                    {
                        "id": "Y_AXIS",
                        "box": [66, 140, 86, 260],
                        "text": "Khối lượng tải (kg)",
                        "rotate": 90,
                        "align": "center",
                    }
                ],
            }
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            box = layout["translated"][0]["box"]
            # Must expand vertically along Y (text length), stay narrow along X, and NOT erase border at x=60
            self.assertLess(box[1], 130, f"expected vertical expansion along Y: {box}")
            self.assertGreater(box[3], 270, f"expected vertical expansion along Y: {box}")
            self.assertGreater(box[0], 61, f"must not cross vertical chart border at x=60: {box}")
            self.assertLessEqual(box[2] - box[0], 28, f"perpendicular X width must remain tight: {box}")
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            self.assertLess(float(out_arr[200, 60].mean()), 30.0, "chart border at x=60 must remain intact")

    def _render_vertical_span(self, source: str) -> tuple[list[int], int, np.ndarray]:
        """A scanned page (speckled grey) with one vertical label whose span box hugs the caps (32px)."""
        with tempfile.TemporaryDirectory(prefix="luka_vocr_test_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)
            rng = np.random.default_rng(7)
            arr = rng.integers(218, 238, size=(700, 400, 3)).astype(np.uint8)  # scan grain around 228
            arr[150:550, 100:132] = 40  # the label's ink, x 100..131
            arr[150:550, 132] = 190  # anti-aliased edge just outside the OCR box
            arr[100:600, 170:173] = 0  # chart axis 38px to the right
            Image.fromarray(arr).save(work / "pages" / "page_0001.png")
            (work / "pages" / "page_0001_barriers.json").write_text(
                json.dumps({"h_lines": [], "v_lines": [], "diag_lines": []}), encoding="utf-8"
            )
            span = {"id": "S1", "box": [100, 150, 132, 550], "text": "PERCENT FILM", "source": source, "conf": 96.0,
                    "style": {"bold": False, "size_px": 45, "color": "#111111", "rotate": 90}}
            (work / "pages" / "page_0001_spans.json").write_text(
                json.dumps({"page": 1, "width_px": 400, "height_px": 700, "spans": [span]}), encoding="utf-8"
            )
            trans = {"page": 1, "items": [{"id": "N9", "span_ids": ["S1"], "text": "% MÀNG DẦU", "align": "center"}]}
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")
            res = render_page(1, work, self.fonts)
            rec = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))["translated"][0]
            return rec["box"], rec["size_px"], np.array(Image.open(res["out_png"]).convert("RGB"))

    def test_vertical_ocr_label_grows_across_speckled_scan_but_stops_before_the_axis(self) -> None:
        box, size, out = self._render_vertical_span("ocr")
        native_box, native_size, _ = self._render_vertical_span("native")
        self.assertLessEqual(native_box[2] - native_box[0], 32 + 8)  # native boxes already span the line: <=4px a side
        self.assertGreater(box[2] - box[0], native_box[2] - native_box[0], box)
        self.assertGreater(size, native_size)
        self.assertLess(box[2], 170, f"must stop before the chart axis at x=170: {box}")
        self.assertLess(float(out[350, 171].mean()), 30.0, "chart axis must remain intact")

    def test_title_ocr_bleed_onto_accent_rule_is_trimmed_and_preserves_rule(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_rule_trim_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            im = Image.new("RGB", (600, 200), (255, 255, 255))
            arr = np.array(im)
            # Thick AirTAC blue horizontal divider bar at y=144..146
            arr[144:147, 40:560, :] = np.array([0, 96, 175], dtype=np.uint8)
            Image.fromarray(arr).save(work / "pages" / "page_0001.png")

            barriers = {"h_lines": [[40.0, 145.4, 560.0, 145.4]], "v_lines": [], "diag_lines": []}
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps(barriers), encoding="utf-8")
            spans = {
                "page": 1,
                "width_px": 600,
                "height_px": 200,
                "spans": [
                    # OCR box bleeds 2px past blue divider bar at y=144..146
                    {"id": "S1", "box": [60, 98, 420, 147], "text": "Compact cylinder", "style": {"bold": True, "size_px": 40, "color": "#111111", "rotate": 0}},
                ],
            }
            (work / "pages" / "page_0001_spans.json").write_text(json.dumps(spans), encoding="utf-8")
            trans = {"page": 1, "items": [{"id": "TITLE", "span_ids": ["S1"], "text": "Xi-lanh khí nén nhỏ gọn", "bold": True}]}
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            self.assertEqual(res["errors"], [])
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            # Blue divider bar across x=60..420 at y=145 must stay intact (blue >> red)
            self.assertGreater(int(out_arr[145, 240, 2]) - int(out_arr[145, 240, 0]), 120)

    def test_filled_bracket_glyph_not_extracted_as_vertical_table_barrier(self) -> None:
        import pymupdf
        from layout_barriers import extract_vector_barriers

        doc = pymupdf.open()
        page = doc.new_page(width=200, height=200)
        scale = 250.0 / 72.0
        # Filled bracket-sized glyph (~4.5px x 19px at 250 DPI -> ~1.3pt x 5.5pt)
        page.draw_rect(pymupdf.Rect(50, 50, 51.3, 55.5), fill=(0, 0, 0), width=0)
        # Real thin vertical table wall (~1.5px x 100px at 250 DPI -> ~0.43pt x 28.8pt)
        page.draw_rect(pymupdf.Rect(100, 40, 100.43, 68.8), fill=(0, 0, 0), width=0)
        _, v_lines, _ = extract_vector_barriers(page, scale)
        doc.close()
        self.assertEqual(len(v_lines), 1, f"expected only real table wall, got {v_lines}")
        self.assertAlmostEqual(v_lines[0][0], 100.215 * scale, delta=2.0)

    def test_horizontal_gradient_banner_erases_seamlessly(self) -> None:
        arr = np.zeros((100, 320, 3), dtype=np.uint8)
        left_rgb = np.array([235, 239, 248], dtype=np.float32)
        right_rgb = np.array([208, 224, 237], dtype=np.float32)
        for x in range(320):
            t = x / 319.0
            arr[:, x, :] = np.round(left_rgb * (1.0 - t) + right_rgb * t).astype(np.uint8)
        orig = arr.copy()
        box = (40, 25, 280, 75)
        arr[35:65, 60:260, :] = 20  # dark banner title text

        mode, bg_l, bg_r, fg = _sample_ring_and_mode(arr, box, None)
        self.assertEqual(mode, "gradient_h")
        self.assertIsNotNone(bg_r)
        _erase_box(arr, box, mode, bg_l, bg_r, fg, orig_arr=arr)
        # Reconstructed horizontal gradient must match original smoothly across left and right ends
        self.assertLess(float(np.abs(arr[50, 50].astype(float) - orig[50, 50].astype(float)).max()), 3.0)
        self.assertLess(float(np.abs(arr[50, 270].astype(float) - orig[50, 270].astype(float)).max()), 3.0)
        self.assertGreater(int(arr[50, 50, 0]), int(arr[50, 270, 0]) + 10)

    def test_white_cell_touching_gray_grid_line_never_triggers_false_gradient(self) -> None:
        arr = np.full((100, 200, 3), 255, dtype=np.uint8)
        # Gray horizontal table grid line sitting right above box (y=27..29)
        arr[27:30, 10:190, :] = 175
        box = (40, 30, 160, 70)
        arr[40:60, 55:145, :] = 20
        mode, bg, aux, _ = _sample_ring_and_mode(arr, box, None)
        self.assertEqual(mode, "solid")
        self.assertIsNone(aux)
        self.assertGreaterEqual(min(bg), 250)

    def test_optical_notosans_centering_in_pill_box_does_not_sag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_opt_center_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            # 48px tall pill box [20, 40, 420, 88] with light-blue fill #DFEAF7 and thin gray border #B5B6B6
            im = Image.new("RGB", (460, 140), (255, 255, 255))
            arr = np.array(im)
            arr[40:88, 20:420, :] = np.array([223, 233, 246], dtype=np.uint8)
            arr[40, 20:420, :] = arr[87, 20:420, :] = np.array([181, 182, 182], dtype=np.uint8)
            arr[40:88, 20, :] = arr[40:88, 419, :] = np.array([181, 182, 182], dtype=np.uint8)
            Image.fromarray(arr).save(work / "pages" / "page_0001.png")

            (work / "pages" / "page_0001_barriers.json").write_text(
                json.dumps({"h_lines": [], "v_lines": [], "diag_lines": []}), encoding="utf-8"
            )
            (work / "pages" / "page_0001_spans.json").write_text(
                json.dumps({"page": 1, "width_px": 460, "height_px": 140, "spans": []}), encoding="utf-8"
            )
            trans = {
                "page": 1,
                "items": [
                    {
                        "id": "PILL",
                        "box": [32, 42, 408, 86],
                        "text": "Đa dạng phụ kiện lắp đặt",
                        "bold": True,
                        "color": "#111111",
                        "size": 24,
                        "align": "center",
                        "valign": "middle",
                        "expand": False,
                    }
                ],
            }
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            pill_inner = out_arr[41:87, 25:415]
            ink_ys = np.where(pill_inner.mean(axis=2) < 120)[0]
            self.assertGreater(len(ink_ys), 20)
            top_gap = int(ink_ys.min())
            bot_gap = 45 - int(ink_ys.max())
            # Must stay optically balanced (previous NotoSans cap_top bug gave top_gap=22, bot_gap=4!)
            self.assertLessEqual(abs(top_gap - bot_gap), 8, f"pill text sagged: top_gap={top_gap}, bot_gap={bot_gap}")

    def test_rgb_barrier_preserves_light_gray_pill_border_during_expand(self) -> None:
        from layout_barriers import safe_expand_box

        arr = np.full((120, 420, 3), 255, dtype=np.uint8)
        arr[30:78, 30:390, :] = np.array([223, 233, 246], dtype=np.uint8)
        arr[30:78, 30, :] = arr[30:78, 389, :] = np.array([181, 182, 182], dtype=np.uint8)
        arr[30, 30:390, :] = arr[77, 30:390, :] = np.array([181, 182, 182], dtype=np.uint8)
        expanded = safe_expand_box(
            (40, 44, 380, 66),
            [],
            [],
            [],
            (420, 120),
            img_rgb=arr,
            bg_rgb=(223, 233, 246),
            max_pad_x=24,
            max_pad_y=12,
            border_margin=3,
        )
        self.assertGreater(expanded[0], 30, f"expanded crossed left light-gray pill border: {expanded}")
        self.assertLess(expanded[2], 389, f"expanded crossed right light-gray pill border: {expanded}")

    def test_open_side_table_cell_snaps_and_wipes_stray_right_paren(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_open_cell_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)

            im = Image.new("RGB", (340, 140), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            # Open-right table header: top & bottom rules [40..300], left divider at x=40, NO right border at x=300
            draw.line([40, 40, 300, 40], fill=(0, 0, 0), width=1)
            draw.line([40, 76, 300, 76], fill=(0, 0, 0), width=1)
            draw.line([40, 40, 40, 120], fill=(0, 0, 0), width=1)
            draw.text((284, 50), ")", fill=(0, 0, 0))
            im.save(work / "pages" / "page_0001.png")

            barriers = {
                "h_lines": [[40.0, 40.0, 300.0, 40.0], [40.0, 76.0, 300.0, 76.0]],
                "v_lines": [[40.0, 40.0, 40.0, 120.0]],
                "diag_lines": [],
            }
            (work / "pages" / "page_0001_barriers.json").write_text(json.dumps(barriers), encoding="utf-8")
            spans = {
                "page": 1,
                "width_px": 340,
                "height_px": 140,
                "spans": [
                    {"id": "S1", "box": [80, 48, 260, 68], "text": "Operating pressure(MPa", "style": {"bold": True, "size_px": 20, "color": "#111111", "rotate": 0}},
                ],
            }
            (work / "pages" / "page_0001_spans.json").write_text(json.dumps(spans), encoding="utf-8")
            trans = {"page": 1, "items": [{"id": "HDR", "span_ids": ["S1"], "text": "Áp suất làm việc (MPa)", "align": "center"}]}
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            res = render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            self.assertEqual(layout["translated"][0]["box"], [42, 42, 298, 74])
            out_arr = np.array(Image.open(res["out_png"]).convert("RGB"))
            # Stray ')' at x=284..294 must be wiped completely white
            self.assertGreater(float(out_arr[50:66, 282:295].mean()), 245.0)

    def test_group_style_follows_character_majority(self) -> None:
        from render_engine import _inherit_group_style

        spans = [
            {"text": "Make sure the", "style": {"bold": True, "size_px": 38, "color": "#4A4A4A", "rotate": 0}},
            {"text": "non-rotating accuracy of the fixing plate", "style": {"bold": False, "size_px": 22, "color": "#111111", "rotate": 0}},
            {"text": "is in range.", "style": {"bold": False, "size_px": 21, "color": "#111111", "rotate": 0}},
        ]
        st = _inherit_group_style(spans)
        self.assertFalse(st["bold"])
        self.assertEqual(st["size_px"], 22)
        self.assertEqual(st["color"], "#111111")

    def test_sibling_cohesion_locks_uniform_size(self) -> None:
        # Sibling cohesion locks uniform size_px & font_family across a multi-bullet list
        with tempfile.TemporaryDirectory(prefix="luka_cohesion_") as td:
            work = Path(td) / "work"
            (work / "pages").mkdir(parents=True)
            (work / "translations").mkdir(parents=True)
            Image.new("RGB", (600, 360), (255, 255, 255)).save(work / "pages" / "page_0001.png")
            (work / "pages" / "page_0001_barriers.json").write_text(
                json.dumps({"h_lines": [], "v_lines": [], "diag_lines": []}), encoding="utf-8"
            )
            spans = {
                "page": 1,
                "width_px": 600,
                "height_px": 360,
                "spans": [
                    {"id": "S1", "box": [40, 30, 540, 50], "text": "Line 1a", "style": {"bold": False, "size_px": 21, "color": "#111111", "rotate": 0}},
                    {"id": "S2", "box": [40, 58, 300, 78], "text": "Line 1b", "style": {"bold": False, "size_px": 21, "color": "#111111", "rotate": 0}},
                    {"id": "S3", "box": [40, 100, 540, 120], "text": "Line 2a", "style": {"bold": False, "size_px": 21, "color": "#111111", "rotate": 0}},
                    {"id": "S4", "box": [40, 128, 540, 148], "text": "Line 2b", "style": {"bold": False, "size_px": 21, "color": "#111111", "rotate": 0}},
                    {"id": "S5", "box": [40, 170, 540, 190], "text": "Line 3a", "style": {"bold": False, "size_px": 20, "color": "#111111", "rotate": 0}},
                    {"id": "S6", "box": [40, 198, 420, 218], "text": "Line 3b", "style": {"bold": False, "size_px": 20, "color": "#111111", "rotate": 0}},
                ],
            }
            (work / "pages" / "page_0001_spans.json").write_text(json.dumps(spans), encoding="utf-8")
            trans = {
                "page": 1,
                "items": [
                    {"id": "B1", "span_ids": ["S1", "S2"], "text": "1. Chọn xi-lanh có dư tải.", "align": "left"},
                    {
                        "id": "B2",
                        "span_ids": ["S3", "S4"],
                        "text": "2. Trong môi trường nhiệt độ rất cao hoặc ăn mòn mạnh, cần chọn đúng dòng xi-lanh chịu nhiệt và chống ăn mòn tương ứng cho hệ thống.",
                        "align": "left",
                    },
                    {"id": "B3", "span_ids": ["S5", "S6"], "text": "3. Lọc khí nén đến mức 40µm trở xuống trước khi vận hành.", "align": "left"},
                ],
            }
            (work / "translations" / "page_0001.json").write_text(json.dumps(trans, ensure_ascii=False), encoding="utf-8")

            render_page(1, work, self.fonts)
            layout = json.loads((work / "rendered" / "page_0001_layout.json").read_text(encoding="utf-8"))
            sizes = {r["size_px"] for r in layout["translated"]}
            fams = {r["font_family"] for r in layout["translated"]}
            self.assertEqual(len(sizes), 1, f"sibling list bullets must share uniform size: {layout['translated']}")
            self.assertEqual(len(fams), 1, f"sibling list bullets must share uniform family: {layout['translated']}")


if __name__ == "__main__":
    unittest.main()
