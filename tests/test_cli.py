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
            self.assertIn("mode=digital", out)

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

    def test_invalid_cli_arguments_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            cli.main(["--mode", "prepare", "--dpi", "10"])
        with self.assertRaises(SystemExit):
            cli.main(["--mode", "ocr-region", "--box", "100,100,50,200"])


if __name__ == "__main__":
    unittest.main()
