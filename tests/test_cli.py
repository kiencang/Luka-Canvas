"""End-to-end CLI tests (prepare -> render -> build-pdf, transcript resolution, input validation)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "tools" / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import cli  # noqa: E402


class TestCli(unittest.TestCase):
    def _make_digital_pdf(self, path: Path) -> None:
        doc = pymupdf.open()
        page = doc.new_page(width=500, height=600)
        page.insert_text((50, 70), "Compact Pneumatic Cylinder Technical Manual", fontsize=16)
        body = (
            "This pneumatic cylinder operates smoothly across standard industrial pressure ranges "
            "and provides reliable linear force with minimal maintenance requirements for factory "
            "automation systems and compact fixture assemblies worldwide."
        )
        page.insert_textbox(pymupdf.Rect(50, 110, 450, 260), body, fontsize=11)
        doc.save(str(path))
        doc.close()

    def test_full_digital_pipeline_via_cli_and_transcript(self) -> None:
        with tempfile.TemporaryDirectory(prefix="luka_cli_test_") as td:
            root = Path(td)
            pdf = root / "manual.pdf"
            self._make_digital_pdf(pdf)

            # Create synthetic Antigravity transcript.jsonl pointing to `pdf`
            transcript = root / "transcript.jsonl"
            transcript.write_text(
                json.dumps({"type": "USER_INPUT", "media": [{"mime_type": "application/pdf", "uri": str(pdf)}]}) + "\n",
                encoding="utf-8",
            )
            work = root / "work"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["--mode", "prepare", "--transcript", str(transcript), "--work-dir", str(work), "--dpi", "150"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("Resolved PDF ->", out)
            self.assertIn("Prepared 1/1 page(s) ->", out)
            self.assertIn("Wrote overview ->", out)
            self.assertIn("mode=digital", out)

            manifest = json.loads((work / "manifest.json").read_text(encoding="utf-8"))
            overview_path = Path(manifest["overview_txt"])
            ai_txt_path = Path(manifest["pages"][0]["ai_spans_txt"])
            self.assertTrue(overview_path.is_file())
            self.assertTrue(ai_txt_path.is_file())
            self.assertIn("Compact Pneumatic Cylinder Technical Manual", overview_path.read_text(encoding="utf-8"))
            self.assertIn("Compact Pneumatic Cylinder Technical Manual", ai_txt_path.read_text(encoding="utf-8"))

            spans_data = json.loads((work / "pages" / "page_0001_spans.json").read_text(encoding="utf-8"))
            self.assertEqual(spans_data["mode"], "digital")
            self.assertGreaterEqual(len(spans_data["spans"]), 2)
            first_sid = spans_data["spans"][0]["id"]

            (work / "translations").mkdir(parents=True, exist_ok=True)
            (work / "translations" / "page_0001.json").write_text(
                json.dumps({"page": 1, "items": [{"id": "T1", "span_ids": [first_sid], "text": "Tài liệu kỹ thuật xi-lanh khí nén nhỏ gọn"}]}, ensure_ascii=False),
                encoding="utf-8",
            )

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli.main(["--mode", "render", "--work-dir", str(work), "--pages", "1"])
            self.assertEqual(rc2, 0)
            self.assertIn("[RENDER OK] page 1: 1 items", buf2.getvalue())

            out_pdf = root / "output" / "manual_visual_vi.pdf"
            buf3 = io.StringIO()
            with redirect_stdout(buf3):
                rc3 = cli.main(["--mode", "build-pdf", "--work-dir", str(work), "--out-pdf", str(out_pdf)])
            self.assertEqual(rc3, 0)
            self.assertIn("Exported PDF ->", buf3.getvalue())
            self.assertTrue(out_pdf.is_file())
            with pymupdf.open(out_pdf) as res_doc:
                self.assertIn("xi-lanh khí nén", res_doc[0].get_text())

    def test_symbol_font_spans_are_omitted_from_ai_view(self) -> None:
        from prepare_engine import _SYMBOL_FONT, format_ai_spans_txt

        self.assertTrue(_SYMBOL_FONT.search("psosymwingdingb"))
        self.assertTrue(_SYMBOL_FONT.search("metasond"))
        self.assertFalse(_SYMBOL_FONT.search("metacondlf-roman"))
        base = {"likely_keep": True, "source": "native"}
        spans = [
            {"id": "S1", "box": [10, 10, 40, 30], "text": "aJ", "style": {"bold": False, "size_px": 20, "color": "#000000", "rotate": 0, "symbol": True}, **base},
            {"id": "S2", "box": [10, 50, 200, 70], "text": "Piston rod", "style": {"bold": False, "size_px": 20, "color": "#000000", "rotate": 0}, "likely_keep": False, "source": "native"},
        ]
        ai_txt, shown = format_ai_spans_txt(1, 500, 500, "native", spans)
        self.assertEqual(shown, 1)
        self.assertNotIn("aJ", ai_txt)
        self.assertIn("Piston rod", ai_txt)

    def test_invalid_cli_arguments_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            cli.main(["--mode", "prepare", "--dpi", "10"])
        with self.assertRaises(SystemExit):
            cli.main(["--mode", "ocr-region", "--box", "100,100,50,200"])

    def test_compact_ai_view_preserves_original_ids_and_two_column_overview(self) -> None:
        from prepare_engine import _extract_page_overview_lines, format_ai_spans_txt

        spans = [
            {"id": "S1", "box": [100, 60, 1400, 110], "text": "Technical Guide", "likely_keep": False, "source": "ocr", "conf": 95.0, "style": {"bold": True, "size_px": 40, "color": "#0060AF", "rotate": 0}},
            {"id": "S2", "box": [100, 220, 140, 240], "text": "20.5", "likely_keep": True, "source": "ocr", "conf": 96.0, "style": {"bold": False, "size_px": 15, "color": "#111111", "rotate": 0}},
            {"id": "S3", "box": [200, 220, 320, 240], "text": "F-ACQ12LB", "likely_keep": True, "source": "ocr", "conf": 92.0, "style": {"bold": False, "size_px": 15, "color": "#111111", "rotate": 0}},
            {"id": "S4", "box": [100, 300, 750, 325], "text": "Left paragraph one", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S5", "box": [920, 300, 1600, 325], "text": "Right paragraph five", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S6", "box": [100, 360, 750, 385], "text": "Left paragraph two", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S7", "box": [920, 360, 1600, 385], "text": "Right paragraph six", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S8", "box": [100, 420, 750, 445], "text": "Left paragraph three", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S9", "box": [920, 420, 1600, 445], "text": "Right paragraph seven", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S10", "box": [100, 480, 750, 505], "text": "Left paragraph four", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S11", "box": [920, 480, 1600, 505], "text": "Right paragraph eight", "likely_keep": False, "source": "ocr", "conf": 94.0, "style": {"bold": False, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S12", "box": [100, 560, 220, 585], "text": "TOTAL", "likely_keep": True, "source": "ocr", "conf": 96.0, "style": {"bold": True, "size_px": 18, "color": "#111111", "rotate": 0}},
            {"id": "S13", "box": [50, 620, 70, 760], "text": "Load (kg)", "likely_keep": False, "source": "native", "style": {"bold": False, "size_px": 14, "color": "#111111", "rotate": 90}},
            {"id": "S14", "box": [600, 620, 625, 640], "text": "Fa", "likely_keep": False, "source": "ocr", "conf": 25.0, "style": {"bold": False, "size_px": 14, "color": "#111111", "rotate": 0}},
        ]

        ai_txt, shown = format_ai_spans_txt(1, 1792, 2451, "ocr", spans, spans_filename="page_0001_spans.json")
        # 14 spans - 2 numeric/code (S2, S3) - 1 OCR speckle (S14 "Fa", conf 25) = 11 shown
        self.assertEqual(shown, 11)
        self.assertIn("2 numeric/code omitted, 1 OCR noise omitted", ai_txt)
        self.assertNotIn("S14", ai_txt)
        self.assertNotIn("20.5", ai_txt)
        self.assertNotIn("F-ACQ12LB", ai_txt)
        # Exact original IDs preserved (no renumbering past omitted S2/S3)
        self.assertIn("S1 [100,60,1400,110] 40pxB #0060AF | Technical Guide", ai_txt)
        self.assertIn("S4 [100,300,750,325] 18px | Left paragraph one", ai_txt)
        # Pure-alphabetic ALL-CAPS headings must NEVER be hidden
        self.assertIn("S12 [100,560,220,585] 18pxB | TOTAL", ai_txt)
        self.assertIn("S13 [50,620,70,760] 14px rot90 | Load (kg)", ai_txt)

        # Two-column overview reads entire left column before right column, and skips low-conf OCR noise 'Fa'
        ov_lines = _extract_page_overview_lines(spans, 1792, 2451)
        joined = "\n".join(ov_lines)
        self.assertNotIn("Fa", ov_lines)
        self.assertLess(joined.index("Left paragraph four"), joined.index("Right paragraph five"))


if __name__ == "__main__":
    unittest.main()
