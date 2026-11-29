"""Background erasure (solid, vertical gradient, stroke_mask), NFC Vietnamese typography, and Auto-QA."""

from __future__ import annotations

import json
import struct
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from layout_barriers import cell_has_diagonal_divider, detect_table_cells_around, safe_expand_box


def _read_ttf_cmap(font_path: Path) -> frozenset[int]:
    """Read supported Unicode codepoints from a TrueType/OpenType font's cmap table (formats 4 and 12)."""
    data = font_path.read_bytes()
    if len(data) < 12:
        return frozenset()
    num_tables = struct.unpack_from(">H", data, 4)[0]
    cmap_offset = None
    for i in range(num_tables):
        off = 12 + i * 16
        if off + 16 > len(data):
            break
        tag = data[off : off + 4]
        if tag == b"cmap":
            cmap_offset = struct.unpack_from(">I", data, off + 8)[0]
            break
    if cmap_offset is None or cmap_offset + 4 > len(data):
        return frozenset()

    num_sub = struct.unpack_from(">H", data, cmap_offset + 2)[0]
    codepoints: set[int] = set()
    for i in range(num_sub):
        rec = cmap_offset + 4 + i * 8
        if rec + 8 > len(data):
            break
        plat, enc, sub_rel = struct.unpack_from(">HHI", data, rec)
        if not ((plat == 3 and enc in (1, 10)) or plat == 0):
            continue
        sub = cmap_offset + sub_rel
        if sub + 2 > len(data):
            continue
        fmt = struct.unpack_from(">H", data, sub)[0]
        if fmt == 4 and sub + 14 <= len(data):
            seg_count = struct.unpack_from(">H", data, sub + 6)[0] // 2
            end_off = sub + 14
            start_off = end_off + 2 * seg_count + 2
            for s in range(seg_count):
                end_c = struct.unpack_from(">H", data, end_off + 2 * s)[0]
                start_c = struct.unpack_from(">H", data, start_off + 2 * s)[0]
                if start_c <= end_c and end_c != 0xFFFF:
                    codepoints.update(range(start_c, end_c + 1))
        elif fmt == 12 and sub + 16 <= len(data):
            n_groups = struct.unpack_from(">I", data, sub + 12)[0]
            g_off = sub + 16
            for g in range(n_groups):
                if g_off + g * 12 + 12 > len(data):
                    break
                start_c, end_c, _ = struct.unpack_from(">III", data, g_off + g * 12)
                if start_c <= end_c and end_c <= 0x10FFFF:
                    codepoints.update(range(start_c, min(end_c, start_c + 65536) + 1))
    return frozenset(codepoints)


def find_fonts_dir(project_root: Path | None = None) -> Path:
    """Locate bundled TrueType fonts directory (works in source checkout and PyInstaller --onedir bundle)."""
    import sys

    candidates: list[Path] = []
    if project_root is not None:
        candidates.append(project_root / "tools" / "assets" / "fonts")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", exe_dir))
        candidates.extend([
            meipass / "assets" / "fonts",
            exe_dir / "assets" / "fonts",
            exe_dir.parent / "assets" / "fonts",
        ])
    here = Path(__file__).resolve().parent
    candidates.extend([
        here.parent / "assets" / "fonts",
        here / "assets" / "fonts",
    ])
    for d in candidates:
        if (d / "NotoSans-Regular.ttf").is_file() and (d / "DejaVuSans.ttf").is_file():
            return d
    raise FileNotFoundError("Bundled fonts directory (NotoSans + DejaVuSans) not found in tools\\assets\\fonts.")


class FontRegistry:
    """Manages bundled NotoSans / NotoSans-Condensed / DejaVuSans fonts with per-run glyph fallback."""

    def __init__(self, fonts_dir: Path) -> None:
        self.fonts_dir = fonts_dir
        self.paths = {
            ("normal", False): fonts_dir / "NotoSans-Regular.ttf",
            ("normal", True): fonts_dir / "NotoSans-Bold.ttf",
            ("condensed", False): fonts_dir / "NotoSans-Condensed.ttf",
            ("condensed", True): fonts_dir / "NotoSans-CondensedBold.ttf",
            ("fallback", False): fonts_dir / "DejaVuSans.ttf",
            ("fallback", True): fonts_dir / "DejaVuSans-Bold.ttf",
        }
        for key, p in list(self.paths.items()):
            if not p.is_file():
                # Graceful fallback if condensed is unavailable
                if key[0] == "condensed":
                    self.paths[key] = self.paths[("normal", key[1])]
                else:
                    raise FileNotFoundError(f"Required bundled font missing: {p}")
        self._cmaps = {
            ("normal", False): _read_ttf_cmap(self.paths[("normal", False)]),
            ("normal", True): _read_ttf_cmap(self.paths[("normal", True)]),
            ("condensed", False): _read_ttf_cmap(self.paths[("condensed", False)]),
            ("condensed", True): _read_ttf_cmap(self.paths[("condensed", True)]),
        }
        self._cache: dict[tuple[str, bool, int], ImageFont.FreeTypeFont] = {}

    def get(self, family: str, bold: bool, size: int) -> ImageFont.FreeTypeFont:
        key = (family, bold, max(6, int(size)))
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(str(self.paths[(family, bold)]), key[2])
        return self._cache[key]

    def split_runs(self, text: str, family: str, bold: bool) -> list[tuple[str, str]]:
        """Split a line into `(family_name, substring)` runs, falling back per-character to DejaVuSans."""
        cmap = self._cmaps[(family, bold)]
        runs: list[tuple[str, str]] = []
        cur_fam: str | None = None
        buf: list[str] = []
        for ch in text:
            fam = family if (ord(ch) in cmap or ch.isspace()) else "fallback"
            if fam != cur_fam:
                if buf and cur_fam is not None:
                    runs.append((cur_fam, "".join(buf)))
                cur_fam = fam
                buf = [ch]
            else:
                buf.append(ch)
        if buf and cur_fam is not None:
            runs.append((cur_fam, "".join(buf)))
        return runs

    def measure_line(self, text: str, family: str, bold: bool, size: int) -> float:
        """Total horizontal advance width of `text` with per-run fallback."""
        if not text:
            return 0.0
        total = 0.0
        for fam, sub in self.split_runs(text, family, bold):
            total += float(self.get(fam, bold, size).getlength(sub))
        return total

    def draw_line(
        self,
        draw: ImageDraw.ImageDraw,
        xy: tuple[float, float],
        text: str,
        family: str,
        bold: bool,
        size: int,
        fill: tuple[int, int, int] | tuple[int, int, int, int],
    ) -> None:
        """Draw a single line of text with per-run fallback aligned on the same top/ascender baseline."""
        x, y = xy
        base_ascent = self.get(family, bold, size).getmetrics()[0]
        for fam, sub in self.split_runs(text, family, bold):
            fnt = self.get(fam, bold, size)
            ascent = fnt.getmetrics()[0]
            dy = base_ascent - ascent
            draw.text((x, y + dy), sub, font=fnt, fill=fill)
            x += float(fnt.getlength(sub))


def _parse_hex_color(color_str: str | None) -> tuple[int, int, int] | None:
    if not color_str or color_str.lower() == "auto":
        return None
    s = color_str.strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            return None
    return None


def _sample_ring_and_mode(
    arr: np.ndarray,
    box: tuple[int, int, int, int],
    fg_rgb: tuple[int, int, int] | None,
) -> tuple[str, tuple[int, int, int], tuple[int, int, int] | None, tuple[int, int, int]]:
    """Inspect a thin ring around `box` and decide erasure mode + background/foreground RGBs.

    Returns `(detected_mode, bg_rgb, bottom_rgb_if_gradient, fg_rgb)`.
    """
    h_img, w_img = arr.shape[:2]
    x1, y1, x2, y2 = box
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w_img, max(x1 + 1, x2)), min(h_img, max(y1 + 1, y2))

    # Ring 2-3 px outside box (clamped to image)
    pad = 3
    rx1, ry1 = max(0, x1 - pad), max(0, y1 - pad)
    rx2, ry2 = min(w_img, x2 + pad), min(h_img, y2 + pad)

    top_strip = arr[ry1:y1, rx1:rx2].reshape(-1, 3) if y1 > ry1 else np.empty((0, 3), dtype=np.uint8)
    bot_strip = arr[y2:ry2, rx1:rx2].reshape(-1, 3) if ry2 > y2 else np.empty((0, 3), dtype=np.uint8)
    left_strip = arr[y1:y2, rx1:x1].reshape(-1, 3) if x1 > rx1 else np.empty((0, 3), dtype=np.uint8)
    right_strip = arr[y1:y2, x2:rx2].reshape(-1, 3) if rx2 > x2 else np.empty((0, 3), dtype=np.uint8)

    ring_parts = [p for p in (top_strip, bot_strip, left_strip, right_strip) if len(p) > 0]
    patch = arr[y1:y2, x1:x2].reshape(-1, 3)

    # Evaluate each ring side separately so a nearby CAD drawing on ONE side (e.g. above "Male thread")
    # does not falsely trigger stroke_mask when the remaining sides are clean uniform background.
    side_stats: list[tuple[np.ndarray, float, tuple[int, int, int]]] = []
    for strip in (top_strip, bot_strip, left_strip, right_strip):
        if len(strip) < 4:
            continue
        slum = strip.mean(axis=1)
        smed = float(np.median(slum))
        sinl = strip[np.abs(slum - smed) <= 25.0]
        use = sinl if len(sinl) >= max(4, int(0.5 * len(strip))) else strip
        sstd = float(np.std(use.astype(np.float32), axis=0).mean())
        srgb = tuple(int(round(v)) for v in np.median(use, axis=0))
        side_stats.append((use, sstd, srgb))

    clean_sides = [st for st in side_stats if st[1] <= 14.0]
    if len(clean_sides) >= 2:
        # Take median across the clean sides (ignoring any single side touching a CAD drawing or border)
        clean_pixels = np.concatenate([st[0] for st in clean_sides], axis=0)
        bg_rgb = tuple(int(round(v)) for v in np.median(clean_pixels, axis=0))
        ring_std = float(np.mean([st[1] for st in clean_sides]))
    elif ring_parts:
        ring = np.concatenate(ring_parts, axis=0)
        rlum = ring.mean(axis=1)
        rmed = float(np.median(rlum))
        inliers = ring[np.abs(rlum - rmed) <= 35.0]
        ring_clean = inliers if len(inliers) >= max(8, int(0.4 * len(ring))) else ring
        bg_rgb = tuple(int(round(v)) for v in np.median(ring_clean, axis=0))
        ring_std = float(np.std(ring_clean.astype(np.float32), axis=0).mean())
    else:
        lum = patch.mean(axis=1)
        thresh = float(np.percentile(lum, 75))
        sel = patch[lum >= thresh]
        bg_rgb = tuple(int(round(v)) for v in np.median(sel, axis=0)) if len(sel) else (255, 255, 255)
        ring_std = 0.0

    bg_lum = sum(bg_rgb) / 3.0
    if fg_rgb is None:
        lum = patch.mean(axis=1)
        if bg_lum >= 128.0:
            sel = patch[lum <= float(np.percentile(lum, 12))]
            fg_rgb = tuple(int(round(v)) for v in np.median(sel, axis=0)) if len(sel) else (17, 17, 17)
            if max(fg_rgb) < 55 and max(fg_rgb) - min(fg_rgb) < 20:
                fg_rgb = (17, 17, 17)
        else:
            sel = patch[lum >= float(np.percentile(lum, 88))]
            fg_rgb = tuple(int(round(v)) for v in np.median(sel, axis=0)) if len(sel) else (255, 255, 255)
            if min(fg_rgb) > 215:
                fg_rgb = (255, 255, 255)

    # Check smooth vertical gradient (e.g. shaded catalog header banners)
    if len(top_strip) >= 10 and len(bot_strip) >= 10:
        t_lum = top_strip.mean(axis=1)
        b_lum = bot_strip.mean(axis=1)
        t_in = top_strip[np.abs(t_lum - np.median(t_lum)) <= 25.0]
        b_in = bot_strip[np.abs(b_lum - np.median(b_lum)) <= 25.0]
        if len(t_in) >= 6 and len(b_in) >= 6:
            t_std = float(np.std(t_in.astype(np.float32), axis=0).mean())
            b_std = float(np.std(b_in.astype(np.float32), axis=0).mean())
            top_rgb = tuple(int(round(v)) for v in np.median(t_in, axis=0))
            bot_rgb = tuple(int(round(v)) for v in np.median(b_in, axis=0))
            delta = float(np.max(np.abs(np.array(top_rgb) - np.array(bot_rgb))))
            if t_std <= 14.0 and b_std <= 14.0 and 4.0 <= delta <= 90.0:
                return "gradient_v", top_rgb, bot_rgb, fg_rgb

    if ring_std >= 24.0:
        return "stroke_mask", bg_rgb, None, fg_rgb
    return "solid", bg_rgb, None, fg_rgb


def _dilate_mask_3x3(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    """Fast pure-NumPy 3x3 binary dilation without OpenCV/SciPy."""
    out = mask.copy()
    for _ in range(iterations):
        padded = np.pad(out, 1, mode="constant", constant_values=False)
        out = (
            padded[:-2, :-2] | padded[:-2, 1:-1] | padded[:-2, 2:]
            | padded[1:-1, :-2] | padded[1:-1, 1:-1] | padded[1:-1, 2:]
            | padded[2:, :-2] | padded[2:, 1:-1] | padded[2:, 2:]
        )
    return out


def _erase_box(
    arr: np.ndarray,
    box: tuple[int, int, int, int],
    mode: str,
    bg_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int] | None,
    fg_rgb: tuple[int, int, int],
) -> None:
    """Erase original text inside `box` in-place on `arr` (H, W, 3) uint8."""
    x1, y1, x2, y2 = box
    bh, bw = y2 - y1, x2 - x1
    if bh <= 0 or bw <= 0:
        return

    if mode == "gradient_v" and bot_rgb is not None and bh >= 2:
        top_v = np.array(bg_rgb, dtype=np.float32)
        bot_v = np.array(bot_rgb, dtype=np.float32)
        t = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None]
        grad = np.clip(np.round(top_v * (1.0 - t) + bot_v * t), 0, 255).astype(np.uint8)
        arr[y1:y2, x1:x2, :] = grad[:, None, :]
        return

    if mode == "stroke_mask":
        patch = arr[y1:y2, x1:x2, :].astype(np.float32)
        fg_v = np.array(fg_rgb, dtype=np.float32)
        bg_v = np.array(bg_rgb, dtype=np.float32)
        dist_fg = np.linalg.norm(patch - fg_v, axis=2)
        dist_bg = np.linalg.norm(patch - bg_v, axis=2)
        # Pixels genuinely close to text ink color (preserves colored CAD lines like blue/red on white)
        ink_mask = (dist_fg <= 115.0) & (dist_fg < dist_bg * 0.75) & (dist_bg > 30.0)
        ink_mask = _dilate_mask_3x3(ink_mask, iterations=1)
        bg_pixels = arr[y1:y2, x1:x2, :][~ink_mask]
        fill_rgb = tuple(int(round(v)) for v in np.median(bg_pixels, axis=0)) if len(bg_pixels) >= 12 else bg_rgb
        arr[y1:y2, x1:x2, :][ink_mask] = np.array(fill_rgb, dtype=np.uint8)
        return

    arr[y1:y2, x1:x2, :] = np.array(bg_rgb, dtype=np.uint8)


def _wrap_text(
    text: str,
    fonts: FontRegistry,
    family: str,
    bold: bool,
    size: int,
    max_width: float,
    multiline: bool,
) -> list[str]:
    """Word-wrap paragraphs respecting explicit newlines."""
    paragraphs = text.split("\n")
    if not multiline:
        return paragraphs
    out_lines: list[str] = []
    for para in paragraphs:
        words = para.split(" ")
        if not words:
            out_lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            cand = f"{cur} {w}" if cur else w
            if fonts.measure_line(cand, family, bold, size) <= max_width:
                cur = cand
            else:
                out_lines.append(cur)
                cur = w
        out_lines.append(cur)
    return out_lines


def _layout_fit(
    text: str,
    fonts: FontRegistry,
    bold: bool,
    box_w: int,
    box_h: int,
    *,
    max_size: int,
    min_size: int,
    hard_floor: int,
    multiline: bool,
) -> tuple[str, int, list[str], bool, float]:
    """Choose best `(family, size, lines, overflowed, overflow_px)` fitting `text` in `(box_w, box_h)`.

    Tries `normal` NotoSans first; if tight cells force heavy shrinking, tries `condensed` NotoSans
    and keeps it when it achieves a noticeably larger, crisper font size.
    """

    def _try_family(family: str) -> tuple[int, list[str], bool, float]:
        lo, hi = hard_floor, max(hard_floor, max_size)
        best: tuple[int, list[str]] | None = None
        while lo <= hi:
            mid = (lo + hi) // 2
            lines = _wrap_text(text, fonts, family, bold, mid, max(4.0, box_w - 2.0), multiline)
            max_lw = max((fonts.measure_line(ln, family, bold, mid) for ln in lines), default=0.0)
            line_h = mid * 1.18
            tot_h = (len(lines) - 1) * line_h + mid * 1.05
            if max_lw <= box_w and tot_h <= box_h + 2.0:
                best = (mid, lines)
                lo = mid + 1
            else:
                hi = mid - 1
        if best is not None:
            return best[0], best[1], False, 0.0
        # Even at hard_floor it overflows -> compute overflow amount for Auto-QA
        lines = _wrap_text(text, fonts, family, bold, hard_floor, max(4.0, box_w - 2.0), multiline)
        max_lw = max((fonts.measure_line(ln, family, bold, hard_floor) for ln in lines), default=0.0)
        tot_h = (len(lines) - 1) * (hard_floor * 1.18) + hard_floor * 1.05
        ov_px = max(max_lw - box_w, tot_h - (box_h + 2.0), 0.0)
        return hard_floor, lines, True, ov_px

    n_size, n_lines, n_ov, n_ovpx = _try_family("normal")
    explicit_lines = text.count("\n") + 1
    n_extra_wraps = len(n_lines) > explicit_lines
    # Try NotoSans-Condensed when normal had to shrink notably, overflowed, or broke explicit short lines
    if n_ov or n_extra_wraps or n_size < int(round(max_size * 0.88)) or n_size < min_size:
        c_size, c_lines, c_ov, c_ovpx = _try_family("condensed")
        c_extra_wraps = len(c_lines) > explicit_lines
        if (
            (not c_ov and n_ov)
            or (not c_extra_wraps and n_extra_wraps and c_size >= min(min_size, n_size))
            or (c_ov == n_ov and len(c_lines) <= len(n_lines) and c_size >= n_size + 2)
            or (c_ov and n_ov and c_ovpx < n_ovpx)
        ):
            return "condensed", c_size, c_lines, c_ov, c_ovpx
    return "normal", n_size, n_lines, n_ov, n_ovpx


def _box_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    aa = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    ab = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(aa + ab - inter)


def render_page(
    page_no: int,
    work_dir: Path,
    fonts: FontRegistry,
    *,
    preview_max_px: int = 1600,
) -> dict[str, Any]:
    """Render translated items onto page `page_no` and run Auto-QA checks."""
    tag = f"page_{page_no:04d}"
    pages_dir = work_dir / "pages"
    trans_path = work_dir / "translations" / f"{tag}.json"
    rendered_dir = work_dir / "rendered"
    prev_dir = work_dir / "rendered_previews"
    rendered_dir.mkdir(parents=True, exist_ok=True)
    prev_dir.mkdir(parents=True, exist_ok=True)

    spans_data = json.loads((pages_dir / f"{tag}_spans.json").read_text(encoding="utf-8-sig"))
    barriers_data = json.loads((pages_dir / f"{tag}_barriers.json").read_text(encoding="utf-8-sig"))
    trans_data = json.loads(trans_path.read_text(encoding="utf-8-sig"))

    spans_by_id = {sp["id"]: sp for sp in spans_data.get("spans", [])}
    h_lines = barriers_data.get("h_lines", [])
    v_lines = barriers_data.get("v_lines", [])
    diag_lines = barriers_data.get("diag_lines", [])

    orig_img = Image.open(pages_dir / f"{tag}.png").convert("RGB")
    arr = np.array(orig_img)
    h_img, w_img = arr.shape[:2]
    img_gray = arr.mean(axis=2)

    items_raw = trans_data.get("items", [])
    warnings: list[str] = []
    errors: list[str] = []

    # Step 1: Resolve all item base boxes and identify untouched spans as neighbor barriers
    claimed_span_ids: set[str] = set()
    resolved_items: list[dict[str, Any]] = []
    for i, raw in enumerate(items_raw, start=1):
        item_id = str(raw.get("id") or f"T{i}")
        text = unicodedata.normalize("NFC", str(raw.get("text") or ""))
        if not text.strip():
            continue
        span_ids = raw.get("span_ids")
        explicit_box = raw.get("box")

        inherited_style: dict[str, Any] = {}
        if span_ids:
            missing = [sid for sid in span_ids if sid not in spans_by_id]
            if missing:
                errors.append(f"ERROR: page {page_no} item {item_id} (INVALID_SPAN_ID): unknown span_ids {missing}")
                continue
            ref_spans = [spans_by_id[sid] for sid in span_ids]
            claimed_span_ids.update(span_ids)
            base_box = (
                min(s["box"][0] for s in ref_spans),
                min(s["box"][1] for s in ref_spans),
                max(s["box"][2] for s in ref_spans),
                max(s["box"][3] for s in ref_spans),
            )
            # Inherit representative style from longest span
            rep = max(ref_spans, key=lambda s: len(s.get("text", "")))
            inherited_style = dict(rep.get("style") or {})
        elif explicit_box and len(explicit_box) == 4:
            base_box = tuple(int(round(v)) for v in explicit_box)  # type: ignore[assignment]
        else:
            errors.append(f"ERROR: page {page_no} item {item_id} (MISSING_BOX): provide span_ids or box")
            continue

        x1, y1, x2, y2 = base_box
        if x2 <= x1 or y2 <= y1 or x1 < 0 or y1 < 0 or x2 > w_img or y2 > h_img:
            warnings.append(f"WARNING: page {page_no} item {item_id} (OUT_OF_BOUNDS): clamped {base_box}")
            x1, y1 = max(0, min(w_img - 1, x1)), max(0, min(h_img - 1, y1))
            x2, y2 = max(x1 + 1, min(w_img, x2)), max(y1 + 1, min(h_img, y2))
            base_box = (x1, y1, x2, y2)

        resolved_items.append({
            "id": item_id,
            "span_ids": span_ids or [],
            "base_box": base_box,
            "text": text,
            "bold": raw["bold"] if raw.get("bold") is not None else bool(inherited_style.get("bold", False)),
            "color_str": raw.get("color") if raw.get("color") is not None else inherited_style.get("color", "auto"),
            "bg_mode": str(raw.get("bg_mode") or "auto"),
            "align": str(raw.get("align") or "left"),
            "valign": str(raw.get("valign") or "middle"),
            "multiline": raw.get("multiline", "auto"),
            "size": raw.get("size") if raw.get("size") is not None else inherited_style.get("size_px"),
            "min_size": int(raw.get("min_size") or 16),
            "explicit_min_size": raw.get("min_size") is not None,
            "rotate": int(raw.get("rotate") if raw.get("rotate") is not None else inherited_style.get("rotate", 0)) % 360,
            "expand": raw.get("expand", "auto"),
        })

    # Ignore tiny 1-2 char pure-punctuation OCR artifacts (e.g. stray ')' in table headers) when checking cell barriers
    untouched_boxes = [
        tuple(sp["box"])
        for sid, sp in spans_by_id.items()
        if sid not in claimed_span_ids
        and (any(ch.isalnum() for ch in (sp.get("text") or "")) or len((sp.get("text") or "").strip()) >= 3)
    ]

    # Step 2: Expand boxes safely + sample colors on the CLEAN original array BEFORE erasing
    # (prevents one erased item from polluting ring samples of an adjacent item!)
    prepared_draw: list[dict[str, Any]] = []
    all_base_boxes = [it["base_box"] for it in resolved_items]
    for idx, it in enumerate(resolved_items):
        base_box = it["base_box"]
        fg_override = _parse_hex_color(it["color_str"])
        det_mode, bg_rgb, bot_rgb, fg_rgb = _sample_ring_and_mode(arr, base_box, fg_override)
        bg_lum = sum(bg_rgb) / 3.0

        other_boxes = untouched_boxes + [b for j, b in enumerate(all_base_boxes) if j != idx]
        if it["expand"] is False:
            final_box = base_box
        else:
            # 1. If the item sits alone inside a closed vector table cell, snap cleanly to the inner cell rect
            #    (gives exact symmetric padding, prevents border hits, and clears stray edge OCR misses like ')').
            cell = detect_table_cells_around(base_box, h_lines, v_lines)
            snapped_cell: tuple[int, int, int, int] | None = None
            if all(cell[k] is not None for k in ("left", "right", "top", "bottom")):
                cx1 = int(round(cell["left"])) + 3
                cy1 = int(round(cell["top"])) + 3
                cx2 = int(round(cell["right"])) - 3
                cy2 = int(round(cell["bottom"])) - 3
                cell_w, cell_h = cx2 - cx1, cy2 - cy1
                base_w, base_h = max(1, base_box[2] - base_box[0]), max(1, base_box[3] - base_box[1])
                # Only snap when the cell is reasonably close to the item (not a giant whole-page outer frame)
                if 20 <= cell_w <= max(460, int(base_w * 2.6)) and 14 <= cell_h <= max(140, int(base_h * 3.0)):
                    has_diag = cell_has_diagonal_divider((cx1, cy1, cx2, cy2), diag_lines)
                    has_foreign = any(
                        min(cx2, ox2) - max(cx1, ox1) > 4 and min(cy2, oy2) - max(cy1, oy1) > 4
                        for ox1, oy1, ox2, oy2 in other_boxes
                    )
                    if not has_diag and not has_foreign and cx2 > cx1 + 8 and cy2 > cy1 + 8:
                        snapped_cell = (cx1, cy1, cx2, cy2)

            if snapped_cell is not None:
                final_box = snapped_cell
            else:
                is_vert = it["rotate"] in (90, 270)
                max_main = 18 if it["align"] != "left" else 24
                expanded = safe_expand_box(
                    base_box,
                    other_boxes,
                    h_lines,
                    v_lines,
                    (w_img, h_img),
                    img_gray=img_gray,
                    bg_lum=bg_lum,
                    max_pad_x=4 if is_vert else max_main,
                    max_pad_y=max_main if is_vert else 6,
                    border_margin=3,
                    neighbor_margin=4,
                )
                if is_vert:
                    final_box = expanded
                else:
                    # Keep left/right paragraph margin anchored while trusting barrier-safe vertical bounds
                    ey1, ey2 = expanded[1], expanded[3]
                    if it["align"] == "left":
                        final_box = (max(expanded[0], base_box[0] - 2), ey1, expanded[2], ey2)
                    elif it["align"] == "right":
                        final_box = (expanded[0], ey1, min(expanded[2], base_box[2] + 2), ey2)
                    else:
                        final_box = (expanded[0], ey1, expanded[2], ey2)

        eff_mode = det_mode if it["bg_mode"] == "auto" else it["bg_mode"]
        prepared_draw.append({
            **it,
            "box": final_box,
            "eff_mode": eff_mode,
            "bg_rgb": bg_rgb,
            "bot_rgb": bot_rgb,
            "fg_rgb": fg_rgb,
        })

    # Check box collisions among expanded items
    for i in range(len(prepared_draw)):
        for j in range(i + 1, len(prepared_draw)):
            iou = _box_iou(prepared_draw[i]["box"], prepared_draw[j]["box"])
            if iou >= 0.08:
                warnings.append(
                    f"WARNING: page {page_no} item {prepared_draw[i]['id']} & {prepared_draw[j]['id']} "
                    f"(BOX_COLLISION): expanded boxes overlap (IoU={iou:.2f})"
                )

    # Step 3: Erase all original text boxes on working pixel array
    for it in prepared_draw:
        _erase_box(arr, it["box"], it["eff_mode"], it["bg_rgb"], it["bot_rgb"], it["fg_rgb"])

    # Step 4: Draw Vietnamese typography cleanly on Pillow canvas
    canvas = Image.fromarray(arr)
    draw = ImageDraw.Draw(canvas)
    layout_records: list[dict[str, Any]] = []

    for it in prepared_draw:
        x1, y1, x2, y2 = it["box"]
        bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        rot = it["rotate"]
        # Target text drawing area dimensions before rotation
        tw, th = (bh, bw) if rot in (90, 270) else (bw, bh)

        # Infer multiline: single-line short badges stay 1 line unless text has \n or box is tall enough for >=2 lines
        if it["multiline"] == "auto":
            is_multiline = ("\n" in it["text"]) or (th >= 42 and (len(it["span_ids"]) > 1 or th > 1.7 * (it["size"] or 22)))
        else:
            is_multiline = bool(it["multiline"])

        # Estimate comfortable max font size from original span size (capped sensibly for multi-line boxes)
        if it["size"] is not None:
            max_sz = int(it["size"])
        else:
            max_sz = max(14, int(round(th * (0.42 if is_multiline else 0.85))))
        if not is_multiline:
            max_sz = min(max_sz, max(12, int(round(th * (0.82 if rot in (90, 270) else 0.92)))))

        min_sz = it["min_size"] if it.get("explicit_min_size") else min(it["min_size"], max_sz)
        hard_floor = 11

        fam, chosen_sz, lines, overflowed, ov_px = _layout_fit(
            it["text"],
            fonts,
            it["bold"],
            tw,
            th,
            max_size=max_sz,
            min_size=min_sz,
            hard_floor=hard_floor,
            multiline=is_multiline,
        )

        # For rotated text painted into a clipped off-screen buffer, ensure stacked Vietnamese
        # diacritics and descenders fit vertically inside `th` without clipping.
        rot_draw_y_override: float | None = None
        if rot != 0 and len(lines) == 1 and lines[0]:
            while chosen_sz > hard_floor:
                bb = fonts.get(fam, it["bold"], chosen_sz).getbbox(lines[0])
                if (bb[3] - bb[1]) <= th:
                    break
                chosen_sz -= 1
            bb = fonts.get(fam, it["bold"], chosen_sz).getbbox(lines[0])
            rot_draw_y_override = (th - (bb[3] - bb[1])) / 2.0 - bb[1]

        if overflowed:
            warnings.append(
                f"WARNING: page {page_no} item {it['id']} (OVERFLOW): exceeds box by {ov_px:.0f}px "
                f"at floor {hard_floor}px — shorten text: {it['text']!r}"
            )
        elif chosen_sz < min_sz:
            warnings.append(
                f"WARNING: page {page_no} item {it['id']} (TINY_FONT): shrunk to {chosen_sz}px (< {min_sz}px, "
                f"fam={fam}) — consider shortening: {it['text']!r}"
            )

        line_h = chosen_sz * 1.18
        tot_h = (len(lines) - 1) * line_h + chosen_sz * 1.05
        if it["valign"] == "top":
            start_y = 0.0
        elif it["valign"] == "bottom":
            start_y = max(0.0, th - tot_h)
        else:
            start_y = max(0.0, (th - tot_h) / 2.0)

        if rot == 0:
            for li, ln in enumerate(lines):
                lw = fonts.measure_line(ln, fam, it["bold"], chosen_sz)
                if it["align"] == "center":
                    lx = x1 + max(0.0, (bw - lw) / 2.0)
                elif it["align"] == "right":
                    lx = x1 + max(0.0, bw - lw)
                else:
                    lx = float(x1)
                fonts.draw_line(draw, (lx, y1 + start_y + li * line_h), ln, fam, it["bold"], chosen_sz, it["fg_rgb"])
        else:
            tmp = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            tdraw = ImageDraw.Draw(tmp)
            rgba = (*it["fg_rgb"], 255)
            for li, ln in enumerate(lines):
                lw = fonts.measure_line(ln, fam, it["bold"], chosen_sz)
                if it["align"] == "center":
                    lx = max(0.0, (tw - lw) / 2.0)
                elif it["align"] == "right":
                    lx = max(0.0, tw - lw)
                else:
                    lx = 0.0
                draw_y = rot_draw_y_override if (rot_draw_y_override is not None and len(lines) == 1) else (start_y + li * line_h)
                fonts.draw_line(tdraw, (lx, draw_y), ln, fam, it["bold"], chosen_sz, rgba)
            rot_img = tmp.rotate(rot, expand=True)
            canvas.paste(rot_img, (x1, y1), rot_img)

        layout_records.append({
            "id": it["id"],
            "box": list(it["box"]),
            "text": it["text"],
            "font_family": fam,
            "size_px": chosen_sz,
            "rotate": rot,
            "bg_mode_used": it["eff_mode"],
            "fg_rgb": list(it["fg_rgb"]),
            "bg_rgb": list(it["bg_rgb"]),
        })

    # Record untouched original spans as well so pdf_builder can embed searchable text for codes/numbers too
    untouched_records = [
        {"id": sid, "box": sp["box"], "text": sp["text"], "rotate": (sp.get("style") or {}).get("rotate", 0)}
        for sid, sp in spans_by_id.items()
        if sid not in claimed_span_ids
    ]

    out_png = rendered_dir / f"{tag}.png"
    canvas.save(str(out_png))

    out_prev = prev_dir / f"{tag}.jpg"
    if max(w_img, h_img) > preview_max_px:
        ratio = preview_max_px / float(max(w_img, h_img))
        prev_img = canvas.resize((int(w_img * ratio), int(h_img * ratio)), Image.Resampling.LANCZOS)
    else:
        prev_img = canvas
    prev_img.save(str(out_prev), format="JPEG", quality=90)

    layout_path = rendered_dir / f"{tag}_layout.json"
    layout_path.write_text(
        json.dumps(
            {
                "page": page_no,
                "width_px": w_img,
                "height_px": h_img,
                "translated": layout_records,
                "untouched": untouched_records,
                "warnings": warnings,
                "errors": errors,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "page": page_no,
        "rendered_items": len(layout_records),
        "warnings": warnings,
        "errors": errors,
        "out_png": str(out_png),
        "out_preview": str(out_prev),
    }
