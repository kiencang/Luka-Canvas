"""Sequential low-RAM PyMuPDF PDF builder with smart compression, searchable text layer, and safe output guards."""

from __future__ import annotations

import io
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
from PIL import Image

from output_paths import (
    clean_dir_after_outputs,
    find_next_available_index,
    get_indexed_file_path,
    prepare_sanitized_output_path,
)
from path_guards import assert_local_no_unc_path, assert_safe_output_path, validate_clean_dir
from render_engine import _read_ttf_cmap


def _encode_page_image(png_path: Path, jpeg_quality: int = 92) -> bytes:
    """Choose PNG for crisp low-color CAD/table pages or high-quality JPEG for photo-rich pages."""
    raw_png = png_path.read_bytes()
    with Image.open(io.BytesIO(raw_png)) as im:
        rgb = im.convert("RGB")
        thumb = rgb.resize((min(256, rgb.width), min(256, rgb.height)), Image.Resampling.BILINEAR)
        arr = np.array(thumb) // 8
        unique_bins = len(np.unique(arr.reshape(-1, 3), axis=0))
        if unique_bins < 180:
            return raw_png
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        jpg = buf.getvalue()
        return jpg if len(jpg) < int(0.85 * len(raw_png)) else raw_png


_CONTROL_CHARS = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
# Lookalikes that the hidden-layer font lacks; anything else it cannot encode becomes a space.
_HIDDEN_TEXT_SUBST = {"－": "-", "・": "·", "≥": ">=", "≤": "<="}


def _hidden_text_clean(text: str, cmap: frozenset[int]) -> str:
    """Make `text` safe to embed with a font whose character coverage is `cmap`.

    Control characters and glyphs the font cannot encode (private-use symbol fonts such as Wingdings bullets)
    would otherwise come back as NUL when the PDF text is copied or searched.
    """
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if ch == "\n" or (code >= 0x20 and code != 0x7F and code in cmap):
            out.append(ch)
        else:
            out.append(_HIDDEN_TEXT_SUBST.get(ch, " "))
    return "".join(out)


def _insert_invisible_text_layer(
    page: pymupdf.Page,
    layout: dict[str, Any],
    font_path: Path,
) -> int:
    """Embed invisible searchable UTF-8 Vietnamese + untouched original technical text (render_mode=3)."""
    w_px = float(layout["width_px"])
    h_px = float(layout["height_px"])
    sx = page.rect.width / max(1.0, w_px)
    sy = page.rect.height / max(1.0, h_px)

    fontname = "luka_vi"
    page.insert_font(fontname=fontname, fontfile=str(font_path))
    cmap = _read_ttf_cmap(font_path)

    written = 0
    for rec in layout.get("translated", []) + layout.get("untouched", []):
        # Keep newlines (line splitting below) but never embed other control characters (NUL, thin-space markers)
        raw_txt = _CONTROL_CHARS.sub(" ", str(rec.get("text") or ""))
        txt = _hidden_text_clean(unicodedata.normalize("NFC", raw_txt), cmap).strip()
        if not txt:
            continue
        x1, y1, x2, y2 = rec["box"]
        rect = pymupdf.Rect(x1 * sx, y1 * sy, x2 * sx, y2 * sy)
        if rect.is_empty or rect.width < 1.0 or rect.height < 1.0:
            continue
        lines = [ln.strip() for ln in txt.split("\n") if ln.strip()]
        if not lines:
            continue
        n = len(lines)
        rot = int(rec.get("rotate", 0)) % 360
        lh = (rect.width / n) if rot in (90, 270) else (rect.height / n)
        fsize = max(4.0, min(lh * 0.85, 36.0))
        if rec.get("size_px") is not None:
            fsize = max(4.0, min(fsize, float(rec["size_px"]) * sy))
        for li, ln in enumerate(lines):
            if rot == 90:
                pt = pymupdf.Point(rect.x0 + (li + 0.85) * lh, rect.y1)
                page.insert_text(pt, ln, fontname=fontname, fontsize=fsize, rotate=90, render_mode=3)
            elif rot == 270:
                pt = pymupdf.Point(rect.x1 - (li + 0.85) * lh, rect.y0)
                page.insert_text(pt, ln, fontname=fontname, fontsize=fsize, rotate=270, render_mode=3)
            else:
                pt = pymupdf.Point(rect.x0, rect.y0 + (li + 0.85) * lh)
                page.insert_text(pt, ln, fontname=fontname, fontsize=fsize, render_mode=3)
        written += 1
    return written


def build_pdf(
    work_dir: Path | str,
    out_pdf_path: Path | str,
    *,
    fonts_dir: Path,
    jpeg_quality: int = 92,
    searchable: bool = True,
    clean_dir: str = "",
) -> dict[str, Any]:
    """Assemble final PDF sequentially with safe path checks, collision auto-numbering, and optional cleanup."""
    if jpeg_quality < 1 or jpeg_quality > 100:
        raise ValueError(f"JpegQuality out of valid range (1..100): {jpeg_quality}")

    assert_local_no_unc_path(work_dir, "-WorkDir")
    assert_local_no_unc_path(out_pdf_path, "-OutPdfPath")
    assert_local_no_unc_path(clean_dir, "-CleanDir")

    abs_work = Path(os.path.abspath(str(work_dir).strip()))
    manifest_path = abs_work / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest file not found in work directory: {manifest_path}")

    dest_pdf = prepare_sanitized_output_path(str(out_pdf_path), label="-OutPdfPath", expected_ext=".pdf")
    idx = find_next_available_index([dest_pdf])
    if idx > 1:
        dest_pdf = assert_safe_output_path(get_indexed_file_path(dest_pdf, idx), label="-OutPdfPath", is_directory=False)
        assert dest_pdf is not None
        print(f"Output collision avoided; auto-numbered -> {dest_pdf}")

    has_clean_dir = bool(clean_dir and clean_dir.strip())
    if has_clean_dir:
        validate_clean_dir(clean_dir, protected_paths=[dest_pdf])

    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    src_pdf = Path(manifest["source_pdf"])
    assert_local_no_unc_path(src_pdf, "ManifestSourcePdf")
    if not src_pdf.is_file():
        raise FileNotFoundError(f"Original source PDF not found: {src_pdf}")

    rendered_dir = abs_work / "rendered"
    noto_font = fonts_dir / "NotoSans-Regular.ttf"
    dest_pdf.parent.mkdir(parents=True, exist_ok=True)

    rendered_count = 0
    copied_count = 0
    searchable_items = 0

    pages_by_no = {int(p["page"]): p for p in manifest.get("pages", [])}
    total_pages = int(manifest["total_pages"])
    source_sha256 = manifest.get("source_sha256")

    with pymupdf.open(src_pdf) as src_doc, pymupdf.open() as out_doc:
        for pno in range(1, total_pages + 1):
            tag = f"page_{pno:04d}"
            rend_png = rendered_dir / f"{tag}.png"
            layout_json = rendered_dir / f"{tag}_layout.json"

            layout: dict[str, Any] | None = None
            use_rendered = rend_png.is_file() and pno in pages_by_no
            if use_rendered and layout_json.is_file():
                layout = json.loads(layout_json.read_text(encoding="utf-8-sig"))
            if use_rendered and source_sha256 and (layout is None or layout.get("source_sha256") != source_sha256):
                # Rendered bitmap belongs to another document (stale work\): keep the original page instead
                print(
                    f"WARNING: page {pno} rendered image does not match the source PDF; kept original page",
                    file=sys.stderr,
                )
                use_rendered = False

            if use_rendered:
                pinfo = pages_by_no[pno]
                w_pt = float(pinfo["width_pt"])
                h_pt = float(pinfo["height_pt"])
                new_page = out_doc.new_page(width=w_pt, height=h_pt)
                img_bytes = _encode_page_image(rend_png, jpeg_quality=jpeg_quality)
                new_page.insert_image(new_page.rect, stream=img_bytes)
                if searchable and layout is not None and noto_font.is_file():
                    searchable_items += _insert_invisible_text_layer(new_page, layout, noto_font)
                rendered_count += 1
            else:
                out_doc.insert_pdf(src_doc, from_page=pno - 1, to_page=pno - 1)
                copied_count += 1

        if searchable:
            out_doc.subset_fonts()
        out_doc.save(str(dest_pdf), garbage=4, deflate=True)

    pdf_bytes = dest_pdf.stat().st_size
    print(f"Exported PDF -> {dest_pdf} ({pdf_bytes:,} bytes | searchable: {searchable_items} items)")

    if has_clean_dir:
        clean_dir_after_outputs(clean_dir, protected_paths=[dest_pdf])

    return {
        "out_pdf": str(dest_pdf),
        "bytes": pdf_bytes,
        "rendered_pages": rendered_count,
        "copied_pages": copied_count,
        "searchable_items": searchable_items,
    }
