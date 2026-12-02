"""Integration tests for pdf_builder: >10-page numeric ordering, searchable Vietnamese layer, collision numbering, safe cleanup."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pymupdf
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pdf_builder import _hidden_text_clean, _insert_invisible_text_layer, build_pdf  # noqa: E402
from prepare_engine import prepare_pdf  # noqa: E402
from render_engine import FontRegistry, _read_ttf_cmap, find_fonts_dir, render_page  # noqa: E402


class TestPdfBuilder(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fonts_dir = find_fonts_dir(REPO_ROOT)

    def _make_12_page_pdf(self, path: Path) -> None:
        doc = pymupdf.open()
        for i in range(1, 13):
            page = doc.new_page(width=400, height=500)
            page.insert_text((50, 80), f"Original Page Marker {i:02d}", fontsize=16)
        doc.save(str(path))
        doc.close()

    def test_12_page_integer_order_searchable_vietnamese_collision_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_pdfb_test_") as td:
            root = Path(td)
            src_pdf = root / "sample12.pdf"
            self._make_12_page_pdf(src_pdf)

            work = root / "work"
            (work / "rendered").mkdir(parents=True)
            pages_meta = []
            for pno in range(1, 13):
                pages_meta.append({"page": pno, "width_pt": 400.0, "height_pt": 500.0})
            # Render page 2 and page 10 to verify integer order (page 2 before page 10, not lexicographic '10' < '2')
            for pno, vi_text in ((2, "Trang hai — Xi-lanh khí nén"), (10, "Trang mười — Lực đẩy 40µm")):
                tag = f"page_{pno:04d}"
                Image.new("RGB", (400, 500), (255, 255, 255)).save(work / "rendered" / f"{tag}.png")
                layout = {
                    "page": pno,
                    "width_px": 400,
                    "height_px": 500,
                    "translated": [
                        {"id": "T1", "box": [40, 60, 360, 100], "text": vi_text, "size_px": 20, "rotate": 0},
                        {"id": "T_ROT", "box": [18, 180, 38, 360], "text": "Khối lượng tải (kg)", "size_px": 14, "rotate": 90},
                    ],
                    "untouched": [{"id": "S2", "box": [40, 120, 140, 150], "text": f"CODE-{pno:02d}", "rotate": 0}],
                }
                (work / "rendered" / f"{tag}_layout.json").write_text(
                    json.dumps(layout, ensure_ascii=False), encoding="utf-8"
                )
            (work / "manifest.json").write_text(
                json.dumps({"source_pdf": str(src_pdf), "total_pages": 12, "dpi": 250, "pages": pages_meta}),
                encoding="utf-8",
            )

            out_dir = root / "output"
            out_pdf = out_dir / "doc_visual_vi.pdf"
            res1 = build_pdf(work, out_pdf, fonts_dir=self.fonts_dir, searchable=True)
            self.assertEqual(res1["rendered_pages"], 2)
            self.assertEqual(res1["copied_pages"], 10)
            self.assertGreaterEqual(res1["searchable_items"], 4)

            with pymupdf.open(res1["out_pdf"]) as out_doc:
                self.assertEqual(len(out_doc), 12)
                self.assertIn("Original Page Marker 01", out_doc[0].get_text())
                p2_txt = out_doc[1].get_text()
                self.assertIn("Trang hai", p2_txt)
                self.assertIn("Khối lượng tải", p2_txt)
                self.assertIn("CODE-02", p2_txt)
                # Verify rotated searchable text uses sensible small font size (<= 16pt), not bloated 36pt from height
                rot_spans = [
                    sp
                    for b in out_doc[1].get_text("dict").get("blocks", [])
                    for ln in b.get("lines", [])
                    for sp in ln.get("spans", [])
                    if "Khối lượng" in sp.get("text", "")
                ]
                self.assertTrue(rot_spans, "rotated Vietnamese text must be searchable")
                self.assertLessEqual(rot_spans[0]["size"], 18.0)
                p10_txt = out_doc[9].get_text()
                self.assertIn("Trang mười", p10_txt)
                self.assertIn("CODE-10", p10_txt)
                self.assertIn("Original Page Marker 12", out_doc[11].get_text())

            # Second build to same path must auto-number _2 and safely clean temp `work` when CWD is temp root
            prev_cwd = os.getcwd()
            try:
                os.chdir(root)
                res2 = build_pdf(work, out_pdf, fonts_dir=self.fonts_dir, searchable=True, clean_dir="work")
            finally:
                os.chdir(prev_cwd)
            self.assertTrue(Path(res2["out_pdf"]).name.endswith("_2.pdf"))
            self.assertFalse(work.exists(), "safe CleanDir should remove work/ after PDF output succeeds")

    def test_sanitizes_reserved_windows_name_and_blocks_unsafe_clean_dir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_pdfb_guard_") as td:
            root = Path(td)
            src_pdf = root / "tiny.pdf"
            doc = pymupdf.open()
            doc.new_page(width=200, height=200).insert_text((20, 40), "Hello", fontsize=12)
            doc.save(str(src_pdf))
            doc.close()

            work = root / "work"
            work.mkdir()
            (work / "manifest.json").write_text(
                json.dumps({"source_pdf": str(src_pdf), "total_pages": 1, "dpi": 250, "pages": [{"page": 1, "width_pt": 200.0, "height_pt": 200.0}]}),
                encoding="utf-8",
            )
            # Unsafe CleanDir outside work/ must fail BEFORE writing output
            with self.assertRaises(ValueError):
                build_pdf(work, root / "output" / "ok.pdf", fonts_dir=self.fonts_dir, clean_dir=str(root / "output"))
            self.assertFalse((root / "output" / "ok.pdf").exists())

            # Reserved filename CON.pdf must be sanitized to doc_CON.pdf
            res = build_pdf(work, root / "output" / "CON.pdf", fonts_dir=self.fonts_dir)
            self.assertEqual(Path(res["out_pdf"]).name, "doc_CON.pdf")

    @staticmethod
    def _make_digital_pdf(path: Path, word: str) -> None:
        # >= 30 native words per page so prepare stays in digital mode (no Tesseract needed)
        doc = pymupdf.open()
        for i in range(1, 3):
            page = doc.new_page()
            for k in range(8):
                page.insert_text((50, 80 + 30 * k), " ".join([f"{word}{i}"] * 6), fontsize=11)
        doc.save(str(path))
        doc.close()

    def _prepare_translate_render_page2(self, src_pdf: Path, work: Path) -> None:
        prepare_pdf(src_pdf, work)
        spans = json.loads((work / "pages" / "page_0002_spans.json").read_text(encoding="utf-8"))
        (work / "translations").mkdir(exist_ok=True)
        (work / "translations" / "page_0002.json").write_text(
            json.dumps({"page": 2, "items": [{"span_ids": [spans["spans"][0]["id"]], "text": "Bản dịch tài liệu A"}]}),
            encoding="utf-8",
        )
        (work / "glossary.md").write_text("# glossary A\n", encoding="utf-8")
        render_page(2, work, FontRegistry(self.fonts_dir))

    def test_prepare_of_another_pdf_purges_stale_work_artifacts(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_pdfb_stale_") as td:
            root = Path(td)
            pdf_a, pdf_b = root / "A.pdf", root / "B.pdf"
            self._make_digital_pdf(pdf_a, "ALPHA")
            self._make_digital_pdf(pdf_b, "BETA")
            work = root / "work"

            # Aborted run on A (rendered page 2, never built), then a new run on B reusing work\
            self._prepare_translate_render_page2(pdf_a, work)
            with redirect_stdout(io.StringIO()):
                prepare_pdf(pdf_b, work)
            self.assertFalse((work / "translations" / "page_0002.json").exists())
            self.assertFalse((work / "rendered" / "page_0002.png").exists())
            self.assertFalse((work / "glossary.md").exists())

            with redirect_stdout(io.StringIO()):
                res = build_pdf(work, root / "out" / "B_visual_vi.pdf", fonts_dir=self.fonts_dir)
            self.assertEqual(res["rendered_pages"], 0)
            with pymupdf.open(res["out_pdf"]) as out_doc:
                p2 = out_doc[1].get_text()
                self.assertIn("BETA2", p2)
                self.assertNotIn("ALPHA", p2)
                self.assertNotIn("tài liệu A", p2)

    def test_incremental_prepare_of_same_pdf_keeps_work_and_build_rejects_foreign_render(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_pdfb_incr_") as td:
            root = Path(td)
            pdf_a = root / "A.pdf"
            self._make_digital_pdf(pdf_a, "ALPHA")
            work = root / "work"

            self._prepare_translate_render_page2(pdf_a, work)
            prepare_pdf(pdf_a, work, pages_spec="1")  # re-prepare one page of the SAME document
            self.assertTrue((work / "translations" / "page_0002.json").exists())
            self.assertTrue((work / "rendered" / "page_0002.png").exists())

            # A rendered layout stamped with another document's fingerprint must be ignored by build-pdf
            layout_path = work / "rendered" / "page_0002_layout.json"
            layout = json.loads(layout_path.read_text(encoding="utf-8"))
            self.assertTrue(layout["source_sha256"])
            layout["source_sha256"] = "0" * 64
            layout_path.write_text(json.dumps(layout, ensure_ascii=False), encoding="utf-8")
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                res = build_pdf(work, root / "out" / "A_visual_vi.pdf", fonts_dir=self.fonts_dir)
            self.assertEqual(res["rendered_pages"], 0)
            self.assertIn("page 2 rendered image does not match", err.getvalue())

    def test_hidden_text_never_embeds_glyphs_the_font_cannot_encode(self) -> None:
        cmap = _read_ttf_cmap(find_fonts_dir(REPO_ROOT) / "NotoSans-Regular.ttf")
        raw = " Điều\x00khoản － 5 ≥ 3\nDòng hai"
        cleaned = _hidden_text_clean(raw, cmap)
        self.assertNotIn("\x00", cleaned)
        self.assertNotIn("", cleaned)
        self.assertIn("Điều khoản", cleaned)
        self.assertIn("- 5 >= 3", cleaned)
        self.assertIn("\nDòng hai", cleaned, "newlines survive so the builder can split lines")

    def test_extracted_pdf_text_has_no_nul_characters_for_symbol_font_spans(self) -> None:
        doc = pymupdf.open()
        page = doc.new_page(width=300, height=200)
        font_path = find_fonts_dir(REPO_ROOT) / "NotoSans-Regular.ttf"
        layout = {
            "width_px": 300,
            "height_px": 200,
            "translated": [],
            "untouched": [{"id": "S1", "box": [10, 10, 290, 40], "text": " Điện áp ≥ 12 V", "rotate": 0}],
        }
        self.assertEqual(_insert_invisible_text_layer(page, layout, font_path), 1)
        text = page.get_text()
        self.assertNotIn("\x00", text)
        self.assertIn("Điện áp", text)
        doc.close()


if __name__ == "__main__":
    unittest.main()
