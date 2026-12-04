"""Phase 1 preparation: render 250 DPI pages, hybrid Native + Tesseract OCR extraction, style & barriers."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections import deque
from collections.abc import Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
from PIL import Image

from item_markers import MARKER_PREFIX, split_item_markers
from layerless_text import ocr_layerless_text
from layout_barriers import extract_vector_barriers
from ocr_parser import find_tesseract_bin, group_words_into_spans, is_likely_keep, run_tesseract_tsv
from ocr_style import apply_page_styles, measure_page_spans, regular_stroke_ratio
from path_guards import assert_local_no_unc_path, is_reparse_point, resolve_safe_out_directory
from rotated_labels import merge_rotated_labels, ocr_rotated_labels
from diagonal_labels import ocr_slanted_labels
from span_quality import is_noise_span

# Per-document artifacts inside work\ that must never leak from one source PDF into another
_CTRL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_DOC_ARTIFACT_SUBDIRS = ("pages", "previews", "translations", "rendered", "rendered_previews")
_DOC_ARTIFACT_FILES = ("manifest.json", "document_overview.txt", "glossary.md", "repeat.json")


def file_sha256(path: Path) -> str:
    """Return the hex SHA-256 of `path`, streamed in 1 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _purge_stale_document_artifacts(work_dir: Path) -> int:
    """Delete per-document files left in `work_dir` by a different (or unknown) source PDF.

    Only regular files directly inside the known artifact folders are removed; symlinks/junctions are
    refused and unknown files or folders are left untouched. Returns the number of files removed.
    """
    removed = 0
    targets: list[Path] = [work_dir / name for name in _DOC_ARTIFACT_FILES]
    for sub in _DOC_ARTIFACT_SUBDIRS:
        sub_dir = work_dir / sub
        if is_reparse_point(sub_dir):
            raise ValueError(f"Refusing to clean symlink/junction inside -WorkDir: {sub_dir}")
        if sub_dir.is_dir():
            with os.scandir(sub_dir) as it:
                targets.extend(Path(entry.path) for entry in it)
    for target in targets:
        if is_reparse_point(target):
            raise ValueError(f"Refusing to clean symlink/junction inside -WorkDir: {target}")
        if target.is_file():
            target.unlink()
            removed += 1
    return removed


def parse_page_spec(spec: str, total_pages: int) -> list[int]:
    """Parse a 1-based page specification like '1', '1,3,5' or '2-4,7' into sorted unique page numbers."""
    raw = (spec or "").strip()
    if not raw:
        return list(range(1, total_pages + 1))
    pages: set[int] = set()
    for part in raw.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            pieces = tok.split("-", 1)
            try:
                start, end = int(pieces[0].strip()), int(pieces[1].strip())
            except ValueError as exc:
                raise ValueError(f"Invalid page range '{tok}' in '{spec}'") from exc
            if start < 1 or end < start or end > total_pages:
                raise ValueError(f"Page range '{tok}' out of valid range (1..{total_pages})")
            pages.update(range(start, end + 1))
        else:
            try:
                num = int(tok)
            except ValueError as exc:
                raise ValueError(f"Invalid page number '{tok}' in '{spec}'") from exc
            if num < 1 or num > total_pages:
                raise ValueError(f"Page number {num} out of valid range (1..{total_pages})")
            pages.add(num)
    if not pages:
        raise ValueError(f"Empty page specification: '{spec}'")
    return sorted(pages)


_SYMBOL_FONT = re.compile(r"symbol|dingbat|wingding|webding|zapf|metasond")


def _angle_from_dir(dx: float, dy: float) -> int:
    """Snap PyMuPDF line direction vector to 0, 90, 180, or 270 degrees CCW."""
    ang = math.degrees(math.atan2(-dy, dx)) % 360.0
    return int(round(ang / 90.0) * 90) % 360


# Old OCR layers over scans read stipple and line ends as stray marks ("'"'' 'REGION OF"): whole words of such
# marks at either end of a line, and the marks they leave stuck to the next word, are trimmed off the span so its
# box covers the real label only.
_SPECKLE = frozenset("'\"`^:;.,~�")
_SPECKLE_LEAD = frozenset("'`^:;~�")


def _trim_speckle(chars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop stray-mark words at both ends of a line's characters (and marks stuck to the word after them)."""
    words: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for c in chars:
        if c["c"].isspace():
            if cur:
                words.append(cur)
            cur = []
        else:
            cur.append(c)
    if cur:
        words.append(cur)

    def junk(wd: list[dict[str, Any]]) -> bool:
        return all(c["c"] in _SPECKLE for c in wd)

    lead = trail = 0
    while lead < len(words) - 1 and junk(words[lead]):
        lead += 1
    while len(words) - trail - 1 > lead and junk(words[len(words) - trail - 1]):
        trail += 1
    if not lead and not trail:
        return chars
    kept = words[lead:len(words) - trail]
    if lead:
        first = kept[0]
        i = 0
        while i < len(first) - 1 and first[i]["c"] in _SPECKLE_LEAD:
            i += 1
        kept[0] = first[i:]
    if not any(c["c"].isalnum() for wd in kept for c in wd):
        return chars
    out: list[dict[str, Any]] = []
    for wd in kept:
        if out:
            out.append({"c": " ", "bbox": wd[0]["bbox"]})
        out.extend(wd)
    return out


def _extract_native_spans(page: pymupdf.Page, scale: float) -> list[dict[str, Any]]:
    """Extract native PDF text lines as spans in pixel coordinates (at target DPI)."""
    d = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    # PyMuPDF reports text geometry in the unrotated page frame, whereas the rendered pixmap honours /Rotate.
    # Map every box (and text direction) into the displayed frame so span boxes line up with the page image.
    page_rotation = int(getattr(page, "rotation", 0) or 0) % 360
    rot_matrix = page.rotation_matrix if page_rotation else None
    spans: list[dict[str, Any]] = []
    for blk in d.get("blocks", []):
        if blk.get("type", 0) != 0:
            continue
        for line in blk.get("lines", []):
            dx, dy = line.get("dir", (1.0, 0.0))
            rot = (_angle_from_dir(dx, dy) - page_rotation) % 360
            for s_ in line.get("spans", []):
                s_["text"] = "".join(c["c"] for c in s_.get("chars", []))
            parts = [s for s in line.get("spans", []) if (s.get("text") or "").strip()]
            if not parts:
                continue
            chars: list[dict[str, Any]] = []
            for s_ in parts:
                if chars:
                    chars.append({"c": " ", "bbox": s_["bbox"]})
                chars.extend({"c": _CTRL_CHARS.sub(" ", c["c"]) or " ", "bbox": c["bbox"]} for c in s_["chars"])
            trimmed = _trim_speckle(chars) if dx > 0.99 else chars  # along x only for upright lines
            # Source text layers sometimes carry control characters (thin-space markers); keep them out of spans.
            txt = " ".join("".join(c["c"] for c in trimmed).split())
            if not txt:
                continue
            if trimmed is chars:
                ux0 = min(s["bbox"][0] for s in parts)
                uy0 = min(s["bbox"][1] for s in parts)
                ux1 = max(s["bbox"][2] for s in parts)
                uy1 = max(s["bbox"][3] for s in parts)
            else:  # the stray marks went: the box spans what is left (full line height kept)
                ink = [c for c in trimmed if not c["c"].isspace()]
                ux0, ux1 = min(c["bbox"][0] for c in ink), max(c["bbox"][2] for c in ink)
                uy0 = min(s["bbox"][1] for s in parts)
                uy1 = max(s["bbox"][3] for s in parts)
            if rot_matrix is not None:
                ux0, uy0, ux1, uy1 = tuple(pymupdf.Rect(ux0, uy0, ux1, uy1) * rot_matrix)
            bx0, by0, bx1, by1 = ux0 * scale, uy0 * scale, ux1 * scale, uy1 * scale
            main = max(parts, key=lambda s: len(s.get("text", "")))
            flags = int(main.get("flags", 0))
            font_name = str(main.get("font", "")).lower()
            is_symbol = bool(_SYMBOL_FONT.search(font_name))
            is_bold = bool(flags & 16) or ("bold" in font_name) or ("black" in font_name)
            color_int = int(main.get("color", 0))
            color_hex = f"#{color_int:06X}"
            size_px = max(10, int(round(float(main.get("size", 10.0)) * scale)))
            spans.append({
                "box": [int(round(bx0)), int(round(by0)), int(round(bx1)), int(round(by1))],
                "text": txt,
                "source": "native",
                "likely_keep": is_symbol or is_likely_keep(txt),
                "style": {
                    "bold": is_bold,
                    "size_px": size_px,
                    "color": color_hex,
                    "rotate": rot,
                    **({"symbol": True} if is_symbol else {}),
                },
            })
    return spans


def _split_native_at_rules(
    page: pymupdf.Page, spans: list[dict[str, Any]], v_lines: list[list[float]], gray: np.ndarray, scale: float,
) -> list[dict[str, Any]]:
    """Cut native lines that run across a visible vertical table rule ("size(mm) size(mm)" over two cells).

    A cut needs the rule to pass through the gap between two characters and to be drawn in dark ink over the
    whole line height: invisible or white separators that PDFs also carry never cut a line.
    """
    if int(getattr(page, "rotation", 0) or 0) % 360 or not v_lines:
        return spans
    out: list[dict[str, Any]] = []
    page_chars: list[dict[str, Any]] | None = None  # read once, only if some line crosses a rule
    for sp in spans:
        x1, y1, x2, y2 = sp["box"]
        lh = max(1, y2 - y1)
        rules = [vx for vx, vy0, _, vy1 in v_lines
                 if x1 + 4 < vx < x2 - 4 and vy0 <= y1 + 0.2 * lh and vy1 >= y2 - 0.2 * lh]
        if sp["style"].get("rotate") or not rules:
            out.append(sp)
            continue
        if page_chars is None:
            raw = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
            page_chars = [c for blk in raw.get("blocks", []) for ln in blk.get("lines", [])
                          for s_ in ln.get("spans", []) for c in s_.get("chars", [])]
        chars = [c for c in page_chars
                 if c["bbox"][2] * scale > x1 - 2 and c["bbox"][0] * scale < x2 + 2
                 and c["bbox"][3] * scale > y1 + 0.3 * lh and c["bbox"][1] * scale < y2 - 0.3 * lh]
        chars.sort(key=lambda c: c["bbox"][0])
        cuts = set()
        for i, (a, b) in enumerate(pairwise(chars)):
            ax, bx = a["bbox"][2] * scale, b["bbox"][0] * scale
            for vx in rules:
                x = int(round(vx))
                if ax - 1 <= vx <= bx + 1 and 0 < x < gray.shape[1] - 1:
                    col = gray[y1:y2, x - 1:x + 2].min(axis=1)
                    bg = float(np.percentile(gray[y1:y2, max(0, int(ax) - 2):int(bx) + 3], 90))
                    if col.size and float((col < bg - 40).mean()) >= 0.9:
                        cuts.add(i + 1)
        if not cuts:
            out.append(sp)
            continue
        bounds = [0, *sorted(cuts), len(chars)]
        for lo, hi in pairwise(bounds):
            part = chars[lo:hi]
            txt = " ".join(_CTRL_CHARS.sub(" ", "".join(c["c"] for c in part)).split())
            if not txt:
                continue
            ink = [c for c in part if c["c"].strip()]
            out.append({
                **sp,
                "box": [int(round(min(c["bbox"][0] for c in ink) * scale)), y1,
                        int(round(max(c["bbox"][2] for c in ink) * scale)), y2],
                "text": txt,
                "likely_keep": sp["style"].get("symbol", False) or is_likely_keep(txt),
                "style": dict(sp["style"]),
            })
    return out


def _invisible_text_share(page: pymupdf.Page) -> float:
    """Share of the page's characters drawn invisibly (render mode 3): an OCR layer laid over a scan image."""
    try:
        trace = page.get_texttrace()
    except Exception:  # noqa: BLE001 - a malformed content stream only means "not a known scan layer"
        return 0.0
    total = invisible = 0
    for sp in trace:
        n = len(sp.get("chars") or ())
        total += n
        if sp.get("type") == 3:
            invisible += n
    return invisible / total if total else 0.0


def _box_iou(a: list[int], b: list[int]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    aa = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    ab = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(aa + ab - inter)


def _is_safe_omit_from_ai_view(sp: dict[str, Any]) -> bool:
    """True only for unambiguous numeric/symbol/alphanumeric-code clutter safe to omit from compact AI views.

    Never omits 2+ letter pure-alphabetic words (even ALL-CAPS headings like TOTAL, PRICE, SCOPE),
    preventing false hiding across non-catalog documents (reports, slides, invoices, contracts).
    """
    if not sp.get("likely_keep", False):
        return False
    if (sp.get("style") or {}).get("symbol"):
        return True  # glyphs from symbol/dingbat fonts (boxed numbers, arrows) carry no translatable words
    t = (sp.get("text") or "").strip()
    if not t or len(t) == 1:
        return True
    if not any(ch.isalpha() for ch in t):
        return True
    return any(ch.isdigit() for ch in t)


def format_ai_spans_txt(
    page_no: int,
    width_px: int,
    height_px: int,
    mode: str,
    spans: list[dict[str, Any]],
    *,
    spans_filename: str = "",
    ocr_warning: str | None = None,
) -> tuple[str, int]:
    """Build a compact 1-line-per-span text view for the AI Agent while preserving exact original `S...` IDs."""
    kept: list[dict[str, Any]] = []
    code_omitted = noise_omitted = 0
    for sp in spans:
        if _is_safe_omit_from_ai_view(sp):
            code_omitted += 1
        elif is_noise_span(sp):
            noise_omitted += 1  # OCR speckle on drawings/photos: nothing the translator should see
        else:
            kept.append(sp)
    total = len(spans)
    shown = len(kept)
    noise_note = f", {noise_omitted} OCR noise omitted" if noise_omitted else ""
    src_note = f"; full JSON: {spans_filename}" if spans_filename else ""
    warn_note = f" | OCR_WARNING: {ocr_warning}" if ocr_warning else ""
    lines = [
        f"# Page {page_no} | {width_px}x{height_px}px | mode={mode} | "
        f"showing {shown}/{total} spans ({code_omitted} numeric/code omitted{noise_note}{src_note}){warn_note}"
    ]
    for sp in kept:
        x1, y1, x2, y2 = sp["box"]
        st = sp.get("style") or {}
        sz = int(st.get("size_px") or 16)
        bold_flag = "B" if st.get("bold") else ""
        color = str(st.get("color") or "").upper()
        color_part = f" {color}" if color and color not in ("#111111", "#000000", "#101010") else ""
        rot = int(st.get("rotate") or 0) % 360
        rot_part = f" rot{rot}" if rot else ""
        flat_txt = " ".join(str(sp.get("text") or "").split())
        lines.append(f"{sp['id']} [{x1},{y1},{x2},{y2}] {sz}px{bold_flag}{color_part}{rot_part} | {flat_txt}")
    return "\n".join(lines) + "\n", shown


def _spans_to_visual_lines(spans: list[dict[str, Any]]) -> list[str]:
    """Group spans that share a horizontal visual baseline into readable lines."""
    if not spans:
        return []
    ordered = sorted(spans, key=lambda s: ((s["box"][1] + s["box"][3]) * 0.5, s["box"][0]))
    groups: list[list[dict[str, Any]]] = []
    for sp in ordered:
        cy = 0.5 * (sp["box"][1] + sp["box"][3])
        h = max(8.0, float(sp["box"][3] - sp["box"][1]))
        placed = False
        for grp in reversed(groups[-4:]):
            g_cy = sum(0.5 * (g["box"][1] + g["box"][3]) for g in grp) / len(grp)
            g_h = max(8.0, max(float(g["box"][3] - g["box"][1]) for g in grp))
            if abs(cy - g_cy) <= 0.55 * max(h, g_h):
                grp.append(sp)
                placed = True
                break
        if not placed:
            groups.append([sp])

    groups.sort(key=lambda grp: min(g["box"][1] for g in grp))
    out_lines: list[str] = []
    for grp in groups:
        grp.sort(key=lambda g: g["box"][0])
        parts: list[str] = []
        prev_x2: int | None = None
        prev_h = 16.0
        for g in grp:
            txt = " ".join(str(g.get("text") or "").split())
            if not txt:
                continue
            if prev_x2 is not None:
                gap = g["box"][0] - prev_x2
                parts.append("  " if gap > max(24.0, 1.8 * prev_h) else " ")
            parts.append(txt)
            prev_x2 = g["box"][2]
            prev_h = max(10.0, float(g["box"][3] - g["box"][1]))
        line = "".join(parts).strip()
        if line:
            out_lines.append(line)
    return out_lines


def _extract_page_overview_lines(spans: list[dict[str, Any]], width_px: int, height_px: int) -> list[str]:
    """Build clean coordinate-free reading lines for one page (column-aware for 2-column layouts)."""
    clean: list[dict[str, Any]] = []
    for sp in spans:
        if _is_safe_omit_from_ai_view(sp) or is_noise_span(sp):
            continue
        txt = " ".join(str(sp.get("text") or "").split())
        if not txt:
            continue
        if sp.get("source") == "ocr" and float(sp.get("conf", 100.0)) < 45.0 and len(txt) <= 4:
            continue
        clean.append(sp)
    if not clean:
        return []

    top_band = [sp for sp in clean if sp["box"][3] <= 0.11 * height_px]
    bot_band = [sp for sp in clean if sp["box"][1] >= 0.93 * height_px and sp not in top_band]
    mid_band = [sp for sp in clean if sp not in top_band and sp not in bot_band]

    # Detect clean 2-column body (e.g. academic papers, manuals, multi-column instructions)
    best_gutter: tuple[int, float, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]] | None = None
    for frac in (0.46, 0.48, 0.50, 0.52, 0.54):
        gx = width_px * frac
        left = [sp for sp in mid_band if sp["box"][2] <= gx + 6]
        right = [sp for sp in mid_band if sp["box"][0] >= gx - 6 and sp not in left]
        cross = [sp for sp in mid_band if sp not in left and sp not in right]
        # Allow up to 2 crossing headings/banners when both columns have clear multi-line content
        if len(left) >= 4 and len(right) >= 4 and len(cross) <= 2:
            if best_gutter is None or len(cross) < best_gutter[0]:
                best_gutter = (len(cross), gx, left, right, cross)

    if best_gutter is not None:
        _, _, left, right, cross = best_gutter
        lines = _spans_to_visual_lines(top_band)
        if cross:
            min_col_y = min(sp["box"][1] for sp in left + right)
            pre = [sp for sp in cross if sp["box"][1] <= min_col_y + 12]
            post = [sp for sp in cross if sp not in pre]
            lines.extend(_spans_to_visual_lines(pre))
        else:
            post = []
        lines.extend(_spans_to_visual_lines(left))
        lines.append("")
        lines.extend(_spans_to_visual_lines(right))
        if post:
            lines.extend(_spans_to_visual_lines(post))
        lines.extend(_spans_to_visual_lines(bot_band))
        return lines

    return _spans_to_visual_lines(clean)


def write_document_overview(
    work_dir: Path,
    ordered_pages: list[dict[str, Any]],
    *,
    total_pages: int,
) -> Path:
    """Write coordinate-free `document_overview.txt` across all prepared pages for global context & glossary."""
    overview_path = work_dir / "document_overview.txt"
    out: list[str] = [
        "# Document Overview (coordinate-free English text for global context & glossary)",
        f"# Prepared pages: {len(ordered_pages)}/{total_pages}",
        "",
    ]
    for pinfo in ordered_pages:
        pno = int(pinfo["page"])
        mode = str(pinfo.get("mode") or "unknown")
        spans_file = Path(pinfo["spans_json"])
        if not spans_file.is_file():
            continue
        payload = json.loads(spans_file.read_text(encoding="utf-8-sig"))
        w_px = int(payload.get("width_px") or pinfo.get("width_px") or 1792)
        h_px = int(payload.get("height_px") or pinfo.get("height_px") or 2451)
        page_lines = _extract_page_overview_lines(payload.get("spans", []), w_px, h_px)
        out.append(f"=== Page {pno} (mode={mode}) ===")
        if page_lines:
            out.extend(page_lines)
        else:
            out.append("(no translatable text detected)")
        out.append("")
    overview_path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    return overview_path


def _ocr_worker(args: tuple[str, str, str, int, int, int]) -> tuple[list[dict[str, Any]], str | None]:
    """Top-level picklable worker for parallel Tesseract OCR across multiple pages."""
    png_str, exe_str, td_str, psm, timeout_s, omp_threads = args
    try:
        words = run_tesseract_tsv(
            Path(png_str),
            Path(exe_str),
            Path(td_str),
            psm=psm,
            timeout_seconds=timeout_s,
            omp_threads=omp_threads,
        )
        return words, None
    except Exception as exc:  # noqa: BLE001 - isolate one page OCR failure/timeout without aborting multi-page prepare
        return [], f"{type(exc).__name__}: {exc}"


def _rotated_worker(args: tuple[str, str, str, int, int]) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], str | None]:
    """Top-level picklable worker: vertical and slanted label OCR passes for one scanned page."""
    png_str, exe_str, td_str, timeout_s, omp_threads = args
    try:
        labels = ocr_rotated_labels(Path(png_str), Path(exe_str), Path(td_str), timeout_seconds=timeout_s,
                                    omp_threads=omp_threads)
        # Slanted chart labels join the vertical ones (they never overlap: different directions of the same ink)
        return labels + ocr_slanted_labels(Path(png_str), Path(exe_str), Path(td_str), timeout_seconds=timeout_s,
                                           omp_threads=omp_threads), None
    except Exception as exc:  # noqa: BLE001 - vertical labels are a bonus; never abort prepare over them
        return [], f"{type(exc).__name__}: {exc}"


def _layerless_worker(
    args: tuple[str, list[list[int]], list[list[float]], str, str, int, int],
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], str | None]:
    """Top-level picklable worker: text a digital page draws outside its native text layer."""
    png_str, boxes, v_lines, exe_str, td_str, timeout_s, omp_threads = args
    try:
        return ocr_layerless_text(Path(png_str), boxes, Path(exe_str), Path(td_str), v_lines=v_lines,
                                  timeout_seconds=timeout_s, omp_threads=omp_threads), None
    except Exception as exc:  # noqa: BLE001 - layerless text is a bonus; never abort prepare over it
        return [], f"{type(exc).__name__}: {exc}"


def _ocr_task(task: tuple[str, tuple[Any, ...]]) -> Any:
    """Dispatch one pool task: ("page", page-OCR args), ("rot", vertical-label args) or ("lay", layerless args)."""
    kind, args = task
    if kind == "page":
        return _ocr_worker(args)
    return _rotated_worker(args) if kind == "rot" else _layerless_worker(args)


class _OcrRunner:
    """OCR passes of a prepare: worker processes for several pages (submitted while later pages still render), or
    run in place for a single page. Results come back as tasks finish; tasks may be submitted while collecting."""

    def __init__(self, project_root: Path | None, timeout_seconds: int) -> None:
        self.project_root = project_root
        self.timeout = timeout_seconds
        self.pooled = False
        self._bin: tuple[str, str] | None = None
        self._pool: ProcessPoolExecutor | None = None
        self._pending: dict[Future[Any], tuple[str, int]] = {}
        self._queue: deque[tuple[str, int, tuple[str, tuple[Any, ...]]]] = deque()

    def tess(self) -> tuple[str, str]:
        if self._bin is None:
            exe, td = find_tesseract_bin(self.project_root)
            self._bin = (str(exe), str(td))
        return self._bin

    def submit(self, kind: str, st_idx: int, png: str, *, boxes: list[list[int]] | None = None,
               v_lines: list[list[float]] | None = None) -> None:
        """kind: "page" (page OCR), "rot" (vertical labels), "lay" / "res" (text outside `boxes`)."""
        exe, td = self.tess()
        # One OpenMP thread per worker process: N workers x 4 threads would thrash
        omp = 1 if self.pooled else 2
        if kind == "page":
            task: tuple[str, tuple[Any, ...]] = ("page", (png, exe, td, 11, self.timeout, omp))
        elif kind == "rot":
            task = ("rot", (png, exe, td, self.timeout, omp))
        else:
            task = ("lay", (png, boxes, v_lines, exe, td, self.timeout, omp))
        if not self.pooled:
            self._queue.append((kind, st_idx, task))
            return
        if self._pool is None:
            self._pool = ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 2))
        self._pending[self._pool.submit(_ocr_task, task)] = (kind, st_idx)

    def busy(self) -> bool:
        return bool(self._pending or self._queue)

    def results(self) -> Iterator[tuple[str, int, Any]]:
        while self._pending or self._queue:
            if self._queue:
                kind, st_idx, task = self._queue.popleft()
                yield kind, st_idx, _ocr_task(task)
                continue
            done, _ = wait(list(self._pending), return_when=FIRST_COMPLETED)
            for fut in sorted(done, key=lambda f: self._pending[f][1]):
                kind, st_idx = self._pending.pop(fut)
                yield kind, st_idx, fut.result()

    def close(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(cancel_futures=True)
            self._pool = None


def _mask_boxes(sp: dict[str, Any]) -> list[list[int]]:
    """Boxes that paint a span out: its box, or for a slanted label small boxes along its rotated rectangle (its
    axis bounds cover much of the chart around it)."""
    if not sp.get("rbox"):
        return [sp["box"]]
    cx, cy, length, thick = sp["rbox"]
    rad = math.radians(float((sp.get("style") or {}).get("rotate", sp.get("rotate", 0))))
    ux, uy = math.cos(rad), -math.sin(rad)
    n = max(1, int(math.ceil(length / max(1.0, thick))))
    out = []
    for i in range(n):
        t = -length / 2 + (i + 0.5) * length / n
        px, py = cx + t * ux, cy + t * uy
        r = 0.5 * (length / n * max(abs(ux), abs(uy)) + thick)
        out.append([int(px - r), int(py - r), int(px + r), int(py + r)])
    return out


def _first_pass_spans(
    st: dict[str, Any],
    ocr_spans: list[dict[str, Any]],
    rot_labels: list[tuple[dict[str, Any], dict[str, Any]]],
    force_ocr: bool,
) -> list[dict[str, Any]]:
    """The spans a scanned page holds after its first passes, as the final assembly builds them (boxes only: no
    style is applied, it needs the document-wide weight baseline)."""
    if st["need_ocr"]:
        spans = [{**s, "source": "ocr"} for s in ocr_spans]
        if st["native_spans"] and not force_ocr:
            for ns in st["native_spans"]:
                if not any(_box_iou(ns["box"], os_["box"]) > 0.45 for os_ in spans):
                    spans.append(ns)
    else:
        spans = list(st["native_spans"])
    if rot_labels:
        labels = [{**{k: v for k, v in lab.items() if k != "rotate"}, "style": {"rotate": lab["rotate"]}}
                  for lab, _ in rot_labels]
        spans = merge_rotated_labels(spans, labels)
    return spans


def prepare_pdf(
    pdf_path: Path | str,
    work_dir: Path | str,
    *,
    dpi: int = 250,
    preview_max_px: int = 1600,
    pages_spec: str = "",
    force_ocr: bool = False,
    ocr_timeout_seconds: int = 45,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Prepare selected pages of `pdf_path`: 250 DPI PNGs, previews, barriers, and hybrid spans JSON."""
    assert_local_no_unc_path(pdf_path, "-PdfPath")
    assert_local_no_unc_path(work_dir, "-WorkDir")
    abs_pdf = Path(os.path.abspath(str(pdf_path).strip()))
    if not abs_pdf.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    safe_work = resolve_safe_out_directory(work_dir, param_name="-WorkDir", create=True)
    source_sha256 = file_sha256(abs_pdf)

    # Reuse work\ only for incremental page ranges of the SAME source PDF (same path and content);
    # otherwise purge leftovers (translations, rendered pages, glossary) of an earlier/aborted run.
    manifest_path = safe_work / "manifest.json"
    existing_by_page: dict[int, dict[str, Any]] = {}
    same_source = False
    if manifest_path.is_file():
        try:
            old_m = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            if old_m.get("source_pdf") == str(abs_pdf) and old_m.get("source_sha256") == source_sha256:
                same_source = True
                for p in old_m.get("pages", []):
                    existing_by_page[int(p["page"])] = p
        except (ValueError, KeyError, TypeError, OSError):
            existing_by_page = {}
            same_source = False
    if not same_source:
        n_purged = _purge_stale_document_artifacts(safe_work)
        if n_purged:
            print(f"Cleared {n_purged} stale file(s) from a previous document -> {safe_work}")

    pages_dir = safe_work / "pages"
    previews_dir = safe_work / "previews"
    pages_dir.mkdir(parents=True, exist_ok=True)
    previews_dir.mkdir(parents=True, exist_ok=True)

    scale = dpi / 72.0
    staged: list[dict[str, Any]] = []
    rot_pages: set[int] = set()
    ocr = _OcrRunner(project_root, ocr_timeout_seconds)

    with pymupdf.open(abs_pdf) as doc:
        total_pages = len(doc)
        selected = parse_page_spec(pages_spec, total_pages)
        # Several pages: OCR runs in worker processes while the next pages are still being rendered.
        ocr.pooled = len(selected) > 1

        for pno in selected:
            page = doc[pno - 1]
            tag = f"page_{pno:04d}"
            png_path = pages_dir / f"{tag}.png"
            prev_path = previews_dir / f"{tag}.jpg"

            rect = page.rect
            eff_scale = scale
            if max(rect.width, rect.height) * eff_scale > 6000.0:
                eff_scale = 6000.0 / max(rect.width, rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(eff_scale, eff_scale), alpha=False)
            pix.save(str(png_path))
            w_px, h_px = pix.width, pix.height

            with Image.open(png_path) as raw_im:
                img_pil = raw_im.convert("RGB")
                if max(w_px, h_px) > preview_max_px:
                    ratio = preview_max_px / float(max(w_px, h_px))
                    prev_img = img_pil.resize((int(w_px * ratio), int(h_px * ratio)), Image.Resampling.LANCZOS)
                else:
                    prev_img = img_pil
                prev_img.save(str(prev_path), format="JPEG", quality=88)

            h_lines, v_lines, diag_lines = extract_vector_barriers(page, eff_scale)
            barriers_path = pages_dir / f"{tag}_barriers.json"
            barriers_path.write_text(
                json.dumps({"h_lines": h_lines, "v_lines": v_lines, "diag_lines": diag_lines}, ensure_ascii=False),
                encoding="utf-8",
            )

            native_spans = [] if force_ocr else _extract_native_spans(page, eff_scale)
            if native_spans:
                gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h_px, w_px, pix.n)[..., :3].mean(axis=2)
                native_spans = _split_native_at_rules(page, native_spans, v_lines, gray, eff_scale)
            native_word_count = sum(len(s["text"].split()) for s in native_spans)
            need_ocr = force_ocr or (native_word_count < 30)
            # Scans (OCRed here, or carrying an invisible OCR layer) get extra passes for vertical labels.
            scan_page = need_ocr or (bool(native_spans) and _invisible_text_share(page) >= 0.9)

            staged.append({
                "page": pno,
                "tag": tag,
                "width_px": w_px,
                "height_px": h_px,
                "width_pt": round(rect.width, 2),
                "height_pt": round(rect.height, 2),
                "dpi": round(eff_scale * 72.0, 1),
                "png_path": png_path,
                "prev_path": prev_path,
                "barriers_path": barriers_path,
                "h_lines": h_lines,
                "v_lines": v_lines,
                "native_spans": native_spans,
                "native_word_count": native_word_count,
                "need_ocr": need_ocr,
            })
            st_idx = len(staged) - 1
            if need_ocr:
                ocr.submit("page", st_idx, str(png_path))
            if scan_page:
                rot_pages.add(st_idx)
                ocr.submit("rot", st_idx, str(png_path))
            elif native_spans:
                # Digital page: look for outlined CAD lettering and text in pictures outside the text layer.
                ocr.submit("lay", st_idx, str(png_path), boxes=[s["box"] for s in native_spans], v_lines=v_lines)

    ocr_results: dict[int, tuple[list[dict[str, Any]], str | None]] = {}
    rot_results: dict[int, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    lay_results: dict[int, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    res_results: dict[int, tuple[list[tuple[dict[str, Any], dict[str, Any]]], str | None]] = {}
    ocr_spans_by_idx: dict[int, list[dict[str, Any]]] = {}
    ocr_meas_by_idx: dict[int, list[dict[str, Any]]] = {}
    res_jobs = sorted({st_idx for st_idx, st in enumerate(staged) if st["need_ocr"]} | rot_pages)

    def _first_pass_done(st_idx: int) -> None:
        # Scans get a second pass over what the first passes left: the page pass misses text it found crowded (a
        # label on a dimension line, a legend over a chart). Painting out every span read so far and OCRing the rest
        # once more picks those up (~1 s per page). It starts as soon as this page's first passes are in.
        st = staged[st_idx]
        if st_idx not in res_jobs or (st["need_ocr"] and st_idx not in ocr_spans_by_idx) or (
            st_idx in rot_pages and st_idx not in rot_results
        ):
            return
        spans = _first_pass_spans(st, ocr_spans_by_idx.get(st_idx, []), rot_results.get(st_idx, []), force_ocr)
        ocr.submit("res", st_idx, str(st["png_path"]), boxes=[b for sp in spans for b in _mask_boxes(sp)],
                   v_lines=st["v_lines"])

    def _handle(kind: str, st_idx: int, res: Any) -> None:
        st = staged[st_idx]
        if kind == "page":
            ocr_results[st_idx] = res
            ocr_spans_by_idx[st_idx] = group_words_into_spans(res[0], v_lines=st["v_lines"])
            with Image.open(st["png_path"]) as im_p:
                img_rgb = np.array(im_p.convert("RGB"))
            # Measured while the workers OCR other pages; boldness is decided later against one regular-weight
            # baseline pooled over all pages (single pages may be dominated by bold table headers).
            ocr_meas_by_idx[st_idx] = measure_page_spans(img_rgb, ocr_spans_by_idx[st_idx])
        elif kind == "rot":
            labels, rot_warn = res
            if rot_warn:
                print(f"WARNING: vertical-label OCR skipped on page {st['page']}: {rot_warn}")
            rot_results[st_idx] = labels
        elif kind == "lay":
            found, lay_warn = res
            if lay_warn:
                print(f"WARNING: layerless-text OCR skipped on page {st['page']}: {lay_warn}")
            lay_results[st_idx] = found
            return
        else:
            res_results[st_idx] = res
            return
        _first_pass_done(st_idx)

    retry: list[int] = []
    try:
        for kind, st_idx, res in ocr.results():
            if kind == "page" and ocr.pooled and res[1] and "TimeoutExpired" in res[1]:
                retry.append(st_idx)  # retried once the workers are idle
            else:
                _handle(kind, st_idx, res)
            if retry and not ocr.busy():
                # Retry any timed-out page once sequentially without parallel CPU contention
                for r_idx in retry:
                    _handle("page", r_idx, _ocr_worker((str(staged[r_idx]["png_path"]), *ocr.tess(), 11,
                                                        max(ocr_timeout_seconds, 60), 2)))
                retry = []
    finally:
        ocr.close()

    regular_ratio = regular_stroke_ratio([ocr_meas_by_idx[i] for i in sorted(ocr_meas_by_idx)])

    built: list[tuple[list[dict[str, Any]], str, str | None]] = []
    for st_idx, st in enumerate(staged):
        spans: list[dict[str, Any]] = []
        ocr_warning: str | None = None
        if st["need_ocr"]:
            ocr_warning = ocr_results[st_idx][1]
            ocr_spans = ocr_spans_by_idx[st_idx]
            mode = "ocr" if st["native_word_count"] < 15 else "hybrid"
            apply_page_styles(ocr_spans, ocr_meas_by_idx[st_idx], regular_ratio)
            for s in ocr_spans:
                s["source"] = "ocr"
                s.pop("words", None)
                spans.append(s)
            if st["native_spans"] and not force_ocr:
                for ns in st["native_spans"]:
                    if not any(_box_iou(ns["box"], os_["box"]) > 0.45 for os_ in spans):
                        spans.append(ns)
        else:
            mode = "digital"
            spans = st["native_spans"]
            if lay_results.get(st_idx):
                extra = [sp for sp, _ in lay_results[st_idx]]
                apply_page_styles(extra, [m for _, m in lay_results[st_idx]], regular_ratio)
                for sp in extra:
                    sp["likely_keep"] = is_likely_keep(sp["text"])
                spans = spans + extra
        if rot_results.get(st_idx):
            labels = [lab for lab, _ in rot_results[st_idx]]
            apply_page_styles(labels, [m for _, m in rot_results[st_idx]], regular_ratio)
            for lab in labels:
                lab["style"]["rotate"] = lab.pop("rotate")
                lab["likely_keep"] = is_likely_keep(lab["text"])
            spans = merge_rotated_labels(spans, labels)

        built.append((spans, mode, ocr_warning))

    for st_idx in res_jobs:
        found, res_warn = res_results[st_idx]
        if res_warn:
            print(f"WARNING: second OCR pass skipped on page {staged[st_idx]['page']}: {res_warn}")
        if found:
            extra = [sp for sp, _ in found]
            apply_page_styles(extra, [m for _, m in found], regular_ratio)
            for sp in extra:
                sp["likely_keep"] = is_likely_keep(sp["text"])
            spans, mode, ocr_warning = built[st_idx]
            built[st_idx] = (merge_rotated_labels(spans, extra), mode, ocr_warning)

    manifest_pages: list[dict[str, Any]] = []
    for st_idx, st in enumerate(staged):
        spans, mode, ocr_warning = built[st_idx]
        if any(sp.get("source") == "ocr" and MARKER_PREFIX.match(sp.get("text") or "") for sp in spans):
            with Image.open(st["png_path"]) as im_p:
                spans = split_item_markers(spans, np.asarray(im_p.convert("L"), dtype=np.float32))
        spans.sort(key=lambda s: (s["box"][1] // 16, s["box"][0]))
        for s_idx, sp in enumerate(spans, start=1):
            sp["id"] = f"S{s_idx}"

        spans_payload = {
            "page": st["page"],
            "width_px": st["width_px"],
            "height_px": st["height_px"],
            "width_pt": st["width_pt"],
            "height_pt": st["height_pt"],
            "dpi": st["dpi"],
            "mode": mode,
            "ocr_warning": ocr_warning,
            "preview_image": str(st["prev_path"]),
            "spans": spans,
        }
        spans_path = pages_dir / f"{st['tag']}_spans.json"
        spans_path.write_text(json.dumps(spans_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        ai_txt, ai_shown = format_ai_spans_txt(
            st["page"],
            st["width_px"],
            st["height_px"],
            mode,
            spans,
            spans_filename=spans_path.name,
            ocr_warning=ocr_warning,
        )
        ai_txt_path = pages_dir / f"{st['tag']}_ai.txt"
        ai_txt_path.write_text(ai_txt, encoding="utf-8")

        manifest_pages.append({
            "page": st["page"],
            "mode": mode,
            "width_px": st["width_px"],
            "height_px": st["height_px"],
            "width_pt": st["width_pt"],
            "height_pt": st["height_pt"],
            "dpi": st["dpi"],
            "span_count": len(spans),
            "translatable_hint_count": sum(1 for s in spans if not s["likely_keep"]),
            "ai_span_count": ai_shown,
            "h_barriers": len(st["h_lines"]),
            "v_barriers": len(st["v_lines"]),
            "ocr_warning": ocr_warning,
            "png": str(st["png_path"]),
            "preview": str(st["prev_path"]),
            "spans_json": str(spans_path),
            "ai_spans_txt": str(ai_txt_path),
            "barriers_json": str(st["barriers_path"]),
        })

    # Merge into existing manifest if preparing incremental page ranges of the same source PDF
    for p in manifest_pages:
        existing_by_page[int(p["page"])] = p

    ordered_pages = [existing_by_page[k] for k in sorted(existing_by_page)]
    overview_path = write_document_overview(safe_work, ordered_pages, total_pages=total_pages)

    manifest = {
        "source_pdf": str(abs_pdf),
        "source_sha256": source_sha256,
        "total_pages": total_pages,
        "dpi": dpi,
        "overview_txt": str(overview_path),
        "pages": ordered_pages,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def ocr_region(
    work_dir: Path | str,
    page_no: int,
    box: list[int] | tuple[int, int, int, int],
    *,
    rotate_probe: bool = False,
    ocr_timeout_seconds: int = 30,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Run high-res (2x upscaled) Tesseract OCR on one cropped region of `page_no` (optionally probing 90/270 deg)."""
    assert_local_no_unc_path(work_dir, "-WorkDir")
    safe_work = Path(os.path.abspath(str(work_dir).strip()))
    tag = f"page_{page_no:04d}"
    png_path = safe_work / "pages" / f"{tag}.png"
    if not png_path.is_file():
        raise FileNotFoundError(f"Prepared page PNG not found (run prepare first): {png_path}")

    tess_exe, tess_data = find_tesseract_bin(project_root)
    with Image.open(png_path) as im_p:
        img = im_p.convert("RGB")
        w_img, h_img = img.size
        x1 = max(0, min(w_img - 1, int(box[0])))
        y1 = max(0, min(h_img - 1, int(box[1])))
        x2 = max(x1 + 1, min(w_img, int(box[2])))
        y2 = max(y1 + 1, min(h_img, int(box[3])))
        crop = img.crop((x1, y1, x2, y2))

    # Upscale 2x for tiny CAD/axis labels
    up_scale = 2
    cw, ch = crop.size
    up_crop = crop.resize((cw * up_scale, ch * up_scale), Image.Resampling.LANCZOS)

    angles = (0, 90, 270) if rotate_probe else (0,)
    best_angle = 0
    best_score = -1.0
    best_spans: list[dict[str, Any]] = []

    import tempfile

    with tempfile.TemporaryDirectory(prefix="luka_ocr_reg_") as tmp:
        for ang in angles:
            # Rotate clockwise to bring rotated text upright for Tesseract:
            # 90 CCW text (reading bottom-to-top) becomes horizontal when rotated -90 (270 CCW).
            if ang == 90:
                probe_im = up_crop.rotate(-90, expand=True)
            elif ang == 270:
                probe_im = up_crop.rotate(90, expand=True)
            else:
                probe_im = up_crop
            probe_path = Path(tmp) / f"probe_{ang}.png"
            probe_im.save(str(probe_path))
            words = run_tesseract_tsv(probe_path, tess_exe, tess_data, psm=11, timeout_seconds=ocr_timeout_seconds)
            spans = group_words_into_spans(words)
            score = sum(max(0.0, s["conf"]) * len(s["text"]) for s in spans)
            if score > best_score:
                best_score = score
                best_angle = ang
                # Map coordinates back to original 250 DPI page frame
                pw, ph = probe_im.size
                mapped: list[dict[str, Any]] = []
                for sp in spans:
                    bx1, by1, bx2, by2 = sp["box"]
                    if ang == 0:
                        px1, py1, px2, py2 = bx1 / up_scale, by1 / up_scale, bx2 / up_scale, by2 / up_scale
                    elif ang == 90:
                        # Undo -90 rotation (90 CW): (x, y) in probe -> (y, pw - x) in up_crop
                        px1, px2 = by1 / up_scale, by2 / up_scale
                        py1, py2 = (pw - bx2) / up_scale, (pw - bx1) / up_scale
                    else:
                        # Undo +90 rotation (90 CCW): (x, y) in probe -> (ph - y, x) in up_crop
                        px1, px2 = (ph - by2) / up_scale, (ph - by1) / up_scale
                        py1, py2 = bx1 / up_scale, bx2 / up_scale
                    mapped.append({
                        "box": [int(round(x1 + px1)), int(round(y1 + py1)), int(round(x1 + px2)), int(round(y1 + py2))],
                        "text": sp["text"],
                        "conf": sp["conf"],
                        "rotate": ang,
                    })
                best_spans = mapped

    return {
        "page": page_no,
        "region_box": [x1, y1, x2, y2],
        "detected_rotate": best_angle,
        "spans": best_spans,
    }
