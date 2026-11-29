# ==============================================================================
# LUKA-CANVAS — PORTABLE VISUAL PDF TRANSLATOR CLI
# ==============================================================================
# Entry point bundled via PyInstaller into `tools\pdf_translator\pdf_translator.exe`.
# Modes:
#   - prepare    : Render 250 DPI pages, previews, vector barriers, and hybrid Native + OCR spans
#   - ocr-region : Zoomed 2x region OCR with optional 90/270 deg rotation probe
#   - render     : Erase original text (solid/gradient/stroke_mask), draw NFC Vietnamese, run Auto-QA
#   - build-pdf  : Sequential PyMuPDF PDF assembly with searchable Vietnamese text layer & safe cleanup
# ==============================================================================
"""CLI entry point for Luka-Canvas portable visual PDF translation tool."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Callable
from pathlib import Path

from path_guards import assert_local_no_unc_path, get_repo_root
from pdf_builder import build_pdf
from prepare_engine import ocr_region, parse_page_spec, prepare_pdf
from render_engine import FontRegistry, find_fonts_dir, render_page
from transcript import find_latest_pdf_in_transcript


def _configure_utf8_stdio() -> None:
    """Force UTF-8 stdout/stderr on Windows so Vietnamese logs never raise UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def _number_in_range(cast: Callable[[str], float], lo: float, hi: float, flag: str) -> Callable[[str], float]:
    """Build an argparse type validator requiring `lo <= value <= hi` and rejecting NaN/inf."""

    def _parse(value: str) -> float:
        number = cast(value)
        if not math.isfinite(number) or number < lo or number > hi:
            shown = value if cast is float else number
            raise argparse.ArgumentTypeError(f"{flag} must be between {lo} and {hi} (got {shown})")
        return number

    _parse.__name__ = cast.__name__
    return _parse


def _parse_box_arg(value: str) -> list[int]:
    parts = [p.strip() for p in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"--box must have 4 comma-separated integers x1,y1,x2,y2 (got {value!r})")
    try:
        vals = [int(round(float(p))) for p in parts]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid coordinates in --box: {value!r}") from exc
    if vals[2] <= vals[0] or vals[3] <= vals[1]:
        raise argparse.ArgumentTypeError(f"--box must satisfy x2 > x1 and y2 > y1 (got {vals})")
    return vals


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Luka-Canvas portable visual PDF translator engine.")
    p.add_argument(
        "--mode",
        choices=["prepare", "ocr-region", "render", "build-pdf"],
        required=True,
        help="Operation mode.",
    )
    p.add_argument("pdf_path", nargs="?", default="", help="Input PDF path (for --mode prepare).")
    p.add_argument("--transcript", default="", help="Antigravity transcript.jsonl path to resolve latest PDF.")
    p.add_argument("--print-resolved", action="store_true", help="Print 'Resolved PDF -> <path>' on stdout.")
    p.add_argument("--work-dir", default="work", help="Working directory for intermediate files (default: work).")
    p.add_argument(
        "--dpi",
        type=_number_in_range(int, 72, 600, "--dpi"),
        default=250,
        help="Render DPI for page bitmaps (default: 250).",
    )
    p.add_argument(
        "--preview-max-px",
        type=_number_in_range(int, 400, 4000, "--preview-max-px"),
        default=1600,
        help="Max long-side pixel size for JPEG previews (default: 1600).",
    )
    p.add_argument("--pages", default="", help="1-based page filter (e.g. '1', '1-3', '1,4-6').")
    p.add_argument("--force-ocr", action="store_true", help="Force Tesseract OCR even when native PDF text exists.")
    p.add_argument(
        "--ocr-timeout",
        type=_number_in_range(int, 5, 300, "--ocr-timeout"),
        default=45,
        help="Per-page Tesseract OCR timeout in seconds (default: 45).",
    )
    # ocr-region options
    p.add_argument("--page", type=_number_in_range(int, 1, 100000, "--page"), default=1, help="1-based page number.")
    p.add_argument("--box", type=_parse_box_arg, default=None, help="Region box 'x1,y1,x2,y2' in 250 DPI pixels.")
    p.add_argument("--rotate-probe", action="store_true", help="Probe 0/90/270 deg rotations during ocr-region.")
    # build-pdf options
    p.add_argument("--out-pdf", default="", help="Output PDF path (for --mode build-pdf).")
    p.add_argument(
        "--quality",
        type=_number_in_range(int, 1, 100, "--quality"),
        default=92,
        help="JPEG quality for photo-rich pages (default: 92).",
    )
    p.add_argument("--no-searchable", action="store_true", help="Disable invisible searchable Vietnamese text layer.")
    p.add_argument("--clean-dir", default="", help="Optional temp directory inside work\\ to clean after export.")
    return p


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    args = build_arg_parser().parse_args(argv)
    repo_root = get_repo_root()

    if args.mode == "prepare":
        if args.transcript:
            resolved_pdf = find_latest_pdf_in_transcript(args.transcript)
            print(f"Resolved PDF -> {resolved_pdf}")
        elif args.pdf_path:
            assert_local_no_unc_path(args.pdf_path, "-PdfPath")
            resolved_pdf = Path(os.path.abspath(args.pdf_path))
            if not resolved_pdf.is_file():
                raise FileNotFoundError(f"PDF file not found: {args.pdf_path}")
            if args.print_resolved:
                print(f"Resolved PDF -> {resolved_pdf}")
        else:
            raise ValueError("Either pdf_path or --transcript must be provided for --mode prepare.")

        manifest = prepare_pdf(
            resolved_pdf,
            args.work_dir,
            dpi=int(args.dpi),
            preview_max_px=int(args.preview_max_px),
            pages_spec=args.pages,
            force_ocr=bool(args.force_ocr),
            ocr_timeout_seconds=int(args.ocr_timeout),
            project_root=repo_root,
        )
        abs_work = Path(os.path.abspath(args.work_dir))
        n_prep = len(manifest["pages"])
        total = manifest["total_pages"]
        print(f"Prepared {n_prep}/{total} page(s) -> {abs_work}")
        print(f"Wrote manifest -> {abs_work / 'manifest.json'}")
        if manifest.get("overview_txt"):
            print(f"Wrote overview -> {manifest['overview_txt']}")
        for pinfo in manifest["pages"]:
            warn = f" | OCR_WARNING: {pinfo['ocr_warning']}" if pinfo.get("ocr_warning") else ""
            print(
                f"  Page {pinfo['page']}: mode={pinfo['mode']} | {pinfo['width_px']}x{pinfo['height_px']}px | "
                f"spans={pinfo['span_count']} (translatable~{pinfo['translatable_hint_count']}){warn}"
            )
        return 0

    if args.mode == "ocr-region":
        if args.box is None:
            raise ValueError("--box x1,y1,x2,y2 is required for --mode ocr-region.")
        res = ocr_region(
            args.work_dir,
            int(args.page),
            args.box,
            rotate_probe=bool(args.rotate_probe),
            ocr_timeout_seconds=int(args.ocr_timeout),
            project_root=repo_root,
        )
        print("=== OCR REGION JSON START ===")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        print("=== OCR REGION JSON END ===")
        return 0

    if args.mode == "render":
        abs_work = Path(os.path.abspath(args.work_dir))
        manifest_path = abs_work / "manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Manifest not found (run prepare first): {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        total_pages = int(manifest["total_pages"])
        if args.pages:
            target_pages = parse_page_spec(args.pages, total_pages)
        else:
            # Render all pages that have a translation JSON in work/translations/
            trans_dir = abs_work / "translations"
            target_pages = []
            if trans_dir.is_dir():
                for p in sorted(trans_dir.glob("page_*.json")):
                    try:
                        target_pages.append(int(p.stem.split("_")[1]))
                    except (IndexError, ValueError):
                        pass
            if not target_pages:
                raise FileNotFoundError(f"No translation JSON files found in: {trans_dir}")

        fonts = FontRegistry(find_fonts_dir(repo_root))
        total_errors = 0
        for pno in target_pages:
            res = render_page(pno, abs_work, fonts, preview_max_px=int(args.preview_max_px))
            print(
                f"[RENDER OK] page {pno}: {res['rendered_items']} items | "
                f"warnings: {len(res['warnings'])} | errors: {len(res['errors'])}"
            )
            for err in res["errors"]:
                print(err, file=sys.stderr)
                total_errors += 1
            for warn in res["warnings"]:
                print(warn)
        if total_errors > 0:
            raise RuntimeError(f"Render finished with {total_errors} schema error(s); fix translation JSON and retry.")
        return 0

    if args.mode == "build-pdf":
        if not args.out_pdf or not args.out_pdf.strip():
            raise ValueError("--out-pdf is required for --mode build-pdf.")
        build_pdf(
            args.work_dir,
            args.out_pdf,
            fonts_dir=find_fonts_dir(repo_root),
            jpeg_quality=int(args.quality),
            searchable=not bool(args.no_searchable),
            clean_dir=args.clean_dir,
        )
        return 0

    raise ValueError(f"Unsupported mode: {args.mode}")


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - clean CLI error formatting
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
