"""Background erasure (solid, vertical gradient, stroke_mask), NFC Vietnamese typography, and Auto-QA."""

from __future__ import annotations

import json
import math
import os
import re
import struct
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from diagonal_labels import erase_slanted_glyphs, rbox_polygon, slant_colors
from layout_barriers import cell_has_diagonal_divider, detect_table_cells_around, safe_expand_box
from repeat_rules import expand_repeat_rules, merge_rules, split_embedded_labels
from span_quality import is_noise_span, searchable_untouched, untranslated_hints
from texture_erase import erase_glyphs_textured, textured_background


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
        self._cap_cache: dict[tuple[str, bool, int], tuple[int, int, int]] = {}

    def get(self, family: str, bold: bool, size: int) -> ImageFont.FreeTypeFont:
        key = (family, bold, max(6, int(size)))
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(str(self.paths[(family, bold)]), key[2])
        return self._cache[key]

    def cap_metrics(self, family: str, bold: bool, size: int) -> tuple[int, int, int]:
        """Return `(cap_top, cap_bot, cap_h)` of capital 'H' in pixels for optical NotoSans alignment."""
        key = (family, bold, max(6, int(size)))
        if key not in self._cap_cache:
            bb = self.get(family, bold, key[2]).getbbox("H")
            self._cap_cache[key] = (int(bb[1]), int(bb[3]), max(1, int(bb[3] - bb[1])))
        return self._cap_cache[key]

    def line_ink_vbounds(self, text: str, family: str, bold: bool, size: int) -> tuple[int, int]:
        """Return actual vertical inked `(ink_top, ink_bot)` of `text` relative to draw y=0."""
        if not text.strip():
            ct, cb, _ = self.cap_metrics(family, bold, size)
            return ct, cb
        bb = self.get(family, bold, size).getbbox(text)
        return int(bb[1]), int(bb[3])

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


def _strip_inlier_stats(strip: np.ndarray) -> tuple[np.ndarray, float, tuple[int, int, int]] | None:
    """Return `(inlier_pixels, channel_std, median_rgb)` for one ring strip, or None if too small."""
    if len(strip) < 4:
        return None
    slum = strip.mean(axis=1)
    smed = float(np.median(slum))
    sinl = strip[np.abs(slum - smed) <= 25.0]
    use = sinl if len(sinl) >= max(4, int(0.5 * len(strip))) else strip
    sstd = float(np.std(use.astype(np.float32), axis=0).mean())
    srgb = tuple(int(round(v)) for v in np.median(use, axis=0))
    return use, sstd, srgb


def _rgb_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return float(np.linalg.norm(np.array(a, dtype=np.float32) - np.array(b, dtype=np.float32)))


def _sample_ring_and_mode(
    arr: np.ndarray,
    box: tuple[int, int, int, int],
    fg_rgb: tuple[int, int, int] | None,
    *,
    clip_bounds: tuple[int, int, int, int] | None = None,
) -> tuple[str, tuple[int, int, int], tuple[int, int, int] | None, tuple[int, int, int]]:
    """Inspect a thin ring around `box` (clamped inside `clip_bounds`) and decide erasure mode + RGBs.

    Returns `(detected_mode, bg_rgb, aux_rgb_if_gradient, fg_rgb)`.
    Supports `solid`, `gradient_v` (top->bottom), `gradient_h` (left->right), and `stroke_mask`.
    Cross-axis corroboration prevents table grid lines on one edge from triggering false gradients.
    """
    h_img, w_img = arr.shape[:2]
    x1, y1, x2, y2 = box
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w_img, max(x1 + 1, x2)), min(h_img, max(y1 + 1, y2))

    # Clamp ring inside enclosing cell/page bounds so sampling never steps onto vector table grid lines
    min_x, min_y, max_x, max_y = (0, 0, w_img, h_img)
    if clip_bounds is not None:
        min_x = max(0, min(x1, clip_bounds[0]))
        min_y = max(0, min(y1, clip_bounds[1]))
        max_x = min(w_img, max(x2, clip_bounds[2]))
        max_y = min(h_img, max(y2, clip_bounds[3]))

    pad = 3
    rx1, ry1 = max(min_x, x1 - pad), max(min_y, y1 - pad)
    rx2, ry2 = min(max_x, x2 + pad), min(max_y, y2 + pad)

    top_2d = arr[ry1:y1, rx1:rx2] if y1 > ry1 else np.empty((0, 0, 3), dtype=np.uint8)
    bot_2d = arr[y2:ry2, rx1:rx2] if ry2 > y2 else np.empty((0, 0, 3), dtype=np.uint8)
    left_2d = arr[y1:y2, rx1:x1] if x1 > rx1 else np.empty((0, 0, 3), dtype=np.uint8)
    right_2d = arr[y1:y2, x2:rx2] if rx2 > x2 else np.empty((0, 0, 3), dtype=np.uint8)

    top_strip = top_2d.reshape(-1, 3)
    bot_strip = bot_2d.reshape(-1, 3)
    left_strip = left_2d.reshape(-1, 3)
    right_strip = right_2d.reshape(-1, 3)

    ring_parts = [p for p in (top_strip, bot_strip, left_strip, right_strip) if len(p) > 0]
    patch = arr[y1:y2, x1:x2].reshape(-1, 3)

    named_stats: dict[str, tuple[np.ndarray, float, tuple[int, int, int]]] = {}
    for name, strip in (("top", top_strip), ("bot", bot_strip), ("left", left_strip), ("right", right_strip)):
        st = _strip_inlier_stats(strip)
        if st is not None:
            named_stats[name] = st

    clean_items = [(n, st) for n, st in named_stats.items() if st[1] <= 14.0]
    if len(clean_items) >= 2:
        # Consensus cluster: if 3 clean sides agree while 1 outlier side hit a border/graphic, use the cluster
        best_cluster = [clean_items[0]]
        for _, cand in clean_items:
            cl = [it for it in clean_items if _rgb_dist(it[1][2], cand[2]) <= 22.0]
            if len(cl) > len(best_cluster):
                best_cluster = cl
        use_items = best_cluster if len(best_cluster) >= 2 else clean_items
        clean_pixels = np.concatenate([st[0] for _, st in use_items], axis=0)
        bg_rgb = tuple(int(round(v)) for v in np.median(clean_pixels, axis=0))
        ring_std = float(np.mean([st[1] for _, st in use_items]))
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
            # the stroke cores: the darkest eighth of the box also holds the strokes' anti-aliased rims
            lo = float(np.percentile(lum, 1))
            cut = max(float(np.percentile(lum, 4)), lo + 0.2 * (bg_lum - lo))
            sel = patch[lum <= min(float(np.percentile(lum, 12)), cut)]
            fg_rgb = tuple(int(round(v)) for v in np.median(sel, axis=0)) if len(sel) else (17, 17, 17)
            if max(fg_rgb) < 55 and max(fg_rgb) - min(fg_rgb) < 20:
                fg_rgb = (17, 17, 17)
        else:
            sel = patch[lum >= float(np.percentile(lum, 88))]
            fg_rgb = tuple(int(round(v)) for v in np.median(sel, axis=0)) if len(sel) else (255, 255, 255)
            if min(fg_rgb) > 215:
                fg_rgb = (255, 255, 255)

    # Check smooth vertical gradient (top -> bottom) WITH cross-axis corroboration against table borders
    if "top" in named_stats and "bot" in named_stats and len(top_strip) >= 10 and len(bot_strip) >= 10:
        _, t_std, top_rgb = named_stats["top"]
        _, b_std, bot_rgb = named_stats["bot"]
        delta_v = float(np.max(np.abs(np.array(top_rgb) - np.array(bot_rgb))))
        if t_std <= 14.0 and b_std <= 14.0 and 4.0 <= delta_v <= 95.0:
            mid_v = tuple(int(round(0.5 * (top_rgb[k] + bot_rgb[k]))) for k in range(3))
            rgb_span = max(12.0, _rgb_dist(top_rgb, bot_rgb))
            # Reject when left/right sides are uniform flat color matching only ONE edge (border artifact!)
            corroborated = True
            for side_name in ("left", "right"):
                if side_name in named_stats:
                    _, s_std, s_rgb = named_stats[side_name]
                    if s_std <= 14.0:
                        d_mid = _rgb_dist(s_rgb, mid_v)
                        d_top = _rgb_dist(s_rgb, top_rgb)
                        d_bot = _rgb_dist(s_rgb, bot_rgb)
                        if d_mid > max(16.0, 0.42 * rgb_span) and min(d_top, d_bot) < 6.0 and max(d_top, d_bot) > 16.0:
                            corroborated = False
                            break
            if corroborated:
                return "gradient_v", top_rgb, bot_rgb, fg_rgb

    # Check smooth horizontal gradient (left -> right, e.g. shaded catalog/slide header banners)
    if "left" in named_stats and "right" in named_stats and len(left_strip) >= 8 and len(right_strip) >= 8:
        _, l_std, left_rgb = named_stats["left"]
        _, r_std, right_rgb = named_stats["right"]
        delta_h = float(np.max(np.abs(np.array(left_rgb) - np.array(right_rgb))))
        if l_std <= 14.0 and r_std <= 14.0 and 4.0 <= delta_h <= 95.0:
            mid_h = tuple(int(round(0.5 * (left_rgb[k] + right_rgb[k]))) for k in range(3))
            rgb_span = max(12.0, _rgb_dist(left_rgb, right_rgb))
            corroborated = True
            for strip_2d, side_name in ((top_2d, "top"), (bot_2d, "bot")):
                if strip_2d.size >= 24 and strip_2d.shape[1] >= 12:
                    q = max(3, strip_2d.shape[1] // 4)
                    q_left = tuple(int(round(v)) for v in np.median(strip_2d[:, :q, :].reshape(-1, 3), axis=0))
                    q_right = tuple(int(round(v)) for v in np.median(strip_2d[:, -q:, :].reshape(-1, 3), axis=0))
                    # On a true horizontal gradient, top/bot left quarter matches left_rgb & right quarter matches right_rgb
                    if _rgb_dist(q_left, left_rgb) > max(18.0, 0.45 * rgb_span) or _rgb_dist(q_right, right_rgb) > max(18.0, 0.45 * rgb_span):
                        if side_name in named_stats and named_stats[side_name][1] <= 14.0:
                            s_rgb = named_stats[side_name][2]
                            if _rgb_dist(s_rgb, mid_h) > max(16.0, 0.42 * rgb_span):
                                corroborated = False
                                break
            if corroborated:
                return "gradient_h", left_rgb, right_rgb, fg_rgb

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


def _slant_angle(rotate: int) -> float:
    """Baseline angle in (-90, 90] of a slanted label stored as a CCW rotation in [0, 360)."""
    return (rotate + 90) % 180 - 90


def _erase_box(
    arr: np.ndarray,
    box: tuple[int, int, int, int],
    mode: str,
    bg_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int] | None,
    fg_rgb: tuple[int, int, int],
    *,
    orig_arr: np.ndarray | None = None,
    clip_bounds: tuple[int, int, int, int] | None = None,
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

    if mode == "gradient_h" and bot_rgb is not None and bw >= 2:
        # When pristine top/bottom strips around `box` agree per column, reconstruct even non-linear
        # multi-stop horizontal banners (e.g. corporate header bars) with 0 RGB discontinuity.
        src = orig_arr if orig_arr is not None else arr
        h_img, w_img = src.shape[:2]
        min_y = clip_bounds[1] if clip_bounds is not None else 0
        max_y = clip_bounds[3] if clip_bounds is not None else h_img
        ry1, ry2 = max(min_y, y1 - 3), min(max_y, y2 + 3)
        used_per_col = False
        if y1 > ry1 and ry2 > y2 and bw >= 8:
            t_col = np.median(src[ry1:y1, x1:x2, :], axis=0).astype(np.float32)
            b_col = np.median(src[y2:ry2, x1:x2, :], axis=0).astype(np.float32)
            col_diff = np.linalg.norm(t_col - b_col, axis=1)
            if float(np.median(col_diff)) <= 12.0 and float(np.percentile(col_diff, 90)) <= 24.0:
                col_rgb = 0.5 * (t_col + b_col)
                # Replace any localized outlier columns via linear fallback between endpoints
                bad = col_diff > 18.0
                if np.any(bad) and not np.all(bad):
                    good_idx = np.where(~bad)[0]
                    for ch in range(3):
                        col_rgb[bad, ch] = np.interp(np.where(bad)[0], good_idx, col_rgb[good_idx, ch])
                arr[y1:y2, x1:x2, :] = np.clip(np.round(col_rgb), 0, 255).astype(np.uint8)[None, :, :]
                used_per_col = True
        if not used_per_col:
            left_v = np.array(bg_rgb, dtype=np.float32)
            right_v = np.array(bot_rgb, dtype=np.float32)
            t = np.linspace(0.0, 1.0, bw, dtype=np.float32)[:, None]
            grad = np.clip(np.round(left_v * (1.0 - t) + right_v * t), 0, 255).astype(np.uint8)
            arr[y1:y2, x1:x2, :] = grad[None, :, :]
        return

    if mode == "stroke_mask":
        patch = arr[y1:y2, x1:x2, :].astype(np.float32)
        fg_v = np.array(fg_rgb, dtype=np.float32)
        bg_v = np.array(bg_rgb, dtype=np.float32)
        dist_fg = np.linalg.norm(patch - fg_v, axis=2)
        dist_bg = np.linalg.norm(patch - bg_v, axis=2)
        # Pixels genuinely close to text ink color (preserves colored CAD lines like blue/red on white)
        ink_mask = (dist_fg <= 120.0) & (dist_fg < dist_bg * 0.78) & (dist_bg > 24.0)
        ink_mask = _dilate_mask_3x3(ink_mask, iterations=1)
        bg_pixels = arr[y1:y2, x1:x2, :][~ink_mask]
        fill_rgb = tuple(int(round(v)) for v in np.median(bg_pixels, axis=0)) if len(bg_pixels) >= 12 else bg_rgb
        arr[y1:y2, x1:x2, :][ink_mask] = np.array(fill_rgb, dtype=np.uint8)
        return

    arr[y1:y2, x1:x2, :] = np.array(bg_rgb, dtype=np.uint8)


def _greedy_wrap(words: list[str], measure: Any, max_width: float) -> list[str]:
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}" if cur else w
        if measure(cand) <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _wrap_paragraph(words: list[str], measure: Any, max_width: float, mode: str) -> list[str]:
    """Wrap one paragraph greedily; `flow`/`justify` additionally rescue a one-word last line (a widow).

    The rescue narrows the wrap width (at most 15%) while the line count stays the same, which moves words
    down so the final line carries at least two. Full-width lines stay full-width for natural prose.
    """
    lines = _greedy_wrap(words, measure, max_width)
    if mode == "greedy" or len(lines) < 2 or len(words) < 3:
        return lines
    if len(lines[-1].split(" ")) > 1 or len(lines[-2].split(" ")) < 3:
        return lines
    n = len(lines)
    # Scan downward from the full width: the widest width that keeps `n` lines but gives a two-word last line wins.
    for step in range(1, 31):
        trial = _greedy_wrap(words, measure, max_width * (1.0 - 0.005 * step))
        if len(trial) == n and len(trial[-1].split(" ")) >= 2:
            return trial
    return lines


def _wrap_text_ex(
    text: str,
    fonts: FontRegistry,
    family: str,
    bold: bool,
    size: int,
    max_width: float,
    multiline: bool,
    mode: str = "greedy",
) -> tuple[list[str], list[bool]]:
    """Word-wrap paragraphs respecting explicit newlines; also flag each paragraph's final line."""
    paragraphs = text.split("\n")
    if not multiline:
        return paragraphs, [True] * len(paragraphs)

    def measure(t: str) -> float:
        return fonts.measure_line(t, family, bold, size)

    out_lines: list[str] = []
    ends: list[bool] = []
    for para in paragraphs:
        words = para.split(" ")
        wrapped = _wrap_paragraph(words, measure, max_width, mode) if para else [""]
        out_lines.extend(wrapped)
        ends.extend([False] * (len(wrapped) - 1) + [True])
    return out_lines, ends


def _wrap_text(
    text: str,
    fonts: FontRegistry,
    family: str,
    bold: bool,
    size: int,
    max_width: float,
    multiline: bool,
    mode: str = "greedy",
) -> list[str]:
    """Word-wrap paragraphs respecting explicit newlines."""
    return _wrap_text_ex(text, fonts, family, bold, size, max_width, multiline, mode)[0]


_SINGLE_NEWLINE = re.compile(r"[ \t]*(?<!\n)\n(?!\n)[ \t]*")


def _reflow_text(text: str) -> str:
    """Join hard-wrapped lines into one paragraph; a blank line (two newlines) still separates paragraphs."""
    return _SINGLE_NEWLINE.sub(" ", text)


def _calc_line_h(size: int, orig_pitch: float | None, in_cell: bool) -> float:
    """Compute line pitch matching original paragraph spacing while guarding Vietnamese diacritics."""
    min_h = size * (1.14 if in_cell else 1.20)
    if orig_pitch is not None and not in_cell:
        return max(min_h, min(float(orig_pitch), size * 1.48))
    return min_h


def _estimate_orig_line_pitch(ref_spans: list[dict[str, Any]]) -> float | None:
    """Estimate vertical line-to-line pitch from multi-line source spans (None for single-line)."""
    if len(ref_spans) < 2:
        return None
    ordered = sorted(ref_spans, key=lambda s: 0.5 * (s["box"][1] + s["box"][3]))
    line_cys: list[list[float]] = []
    line_hs: list[float] = []
    for sp in ordered:
        cy = 0.5 * (sp["box"][1] + sp["box"][3])
        h = max(8.0, float(sp["box"][3] - sp["box"][1]))
        if line_cys and abs(cy - (sum(line_cys[-1]) / len(line_cys[-1]))) <= 0.55 * max(h, line_hs[-1]):
            line_cys[-1].append(cy)
            line_hs[-1] = max(line_hs[-1], h)
        else:
            line_cys.append([cy])
            line_hs.append(h)
    if len(line_cys) < 2:
        return None
    centers = [sum(g) / len(g) for g in line_cys]
    diffs = [centers[i + 1] - centers[i] for i in range(len(centers) - 1) if centers[i + 1] > centers[i] + 6.0]
    if not diffs:
        return None
    return float(np.median(diffs))


def _measure_block_ink_h(
    lines: list[str],
    fonts: FontRegistry,
    family: str,
    bold: bool,
    size: int,
    line_h: float,
) -> float:
    """Measure true FreeType vertical inked span of `lines` (avoids NotoSans's 35% empty head-air bias)."""
    if not lines:
        return 0.0
    first_t, first_b = fonts.line_ink_vbounds(lines[0], family, bold, size)
    if len(lines) == 1:
        return float(max(1, first_b - first_t))
    _, last_b = fonts.line_ink_vbounds(lines[-1], family, bold, size)
    return float((len(lines) - 1) * line_h + max(1, last_b - first_t))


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
    orig_pitch: float | None = None,
    in_cell: bool = False,
    force_family: str | None = None,
    wrap_mode: str = "greedy",
) -> tuple[str, int, list[str], bool, float]:
    """Choose best `(family, size, lines, overflowed, overflow_px)` fitting `text` in `(box_w, box_h)`.

    Measures actual FreeType inked height (`_measure_block_ink_h`) so NotoSans's 35% head-air
    does not artificially shrink single-line labels, and switches early to NotoSans-Condensed
    (-18% width, 100% cap-height) before shrinking font height in tight cells.
    """

    def _try_family(family: str) -> tuple[int, list[str], bool, float]:
        lo, hi = hard_floor, max(hard_floor, max_size)
        best: tuple[int, list[str]] | None = None
        h_slack = 2.0 if not multiline else 3.0
        while lo <= hi:
            mid = (lo + hi) // 2
            lines = _wrap_text(text, fonts, family, bold, mid, max(4.0, box_w - 2.0), multiline, wrap_mode)
            max_lw = max((fonts.measure_line(ln, family, bold, mid) for ln in lines), default=0.0)
            lh = _calc_line_h(mid, orig_pitch, in_cell)
            vis_h = _measure_block_ink_h(lines, fonts, family, bold, mid, lh)
            if max_lw <= box_w and vis_h <= box_h + h_slack:
                best = (mid, lines)
                lo = mid + 1
            else:
                hi = mid - 1
        if best is not None:
            return best[0], best[1], False, 0.0
        lines = _wrap_text(text, fonts, family, bold, hard_floor, max(4.0, box_w - 2.0), multiline, wrap_mode)
        max_lw = max((fonts.measure_line(ln, family, bold, hard_floor) for ln in lines), default=0.0)
        lh = _calc_line_h(hard_floor, orig_pitch, in_cell)
        vis_h = _measure_block_ink_h(lines, fonts, family, bold, hard_floor, lh)
        ov_px = max(max_lw - box_w, vis_h - (box_h + h_slack), 0.0)
        return hard_floor, lines, True, ov_px

    if force_family in ("normal", "condensed"):
        sz, lns, ov, ovpx = _try_family(force_family)
        return force_family, sz, lns, ov, ovpx

    n_size, n_lines, n_ov, n_ovpx = _try_family("normal")
    explicit_lines = text.count("\n") + 1 if wrap_mode == "greedy" else 10**6
    n_extra_wraps = len(n_lines) > explicit_lines
    # Try NotoSans-Condensed early whenever normal had to shrink >= 2px, overflowed, or broke short lines
    if n_ov or n_extra_wraps or n_size <= max_size - 2 or n_size < min_size:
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


def _draw_squeezed(
    canvas: Image.Image,
    fonts: FontRegistry,
    xy: tuple[float, float],
    text: str,
    family: str,
    bold: bool,
    size: int,
    fg_rgb: tuple[int, int, int],
    hscale: float,
) -> None:
    """Draw one line at `xy` compressed horizontally to `hscale` of its natural width."""
    pad = size
    lw = fonts.measure_line(text, family, bold, size)
    tmp = Image.new("RGBA", (int(lw) + 2 * pad, 3 * size + 2 * pad), (0, 0, 0, 0))
    fonts.draw_line(ImageDraw.Draw(tmp), (float(pad), float(pad)), text, family, bold, size, (*fg_rgb, 255))
    new_w = max(1, int(round(tmp.width * hscale)))
    sq = tmp.resize((new_w, tmp.height), Image.Resampling.LANCZOS)
    x, y = xy
    canvas.paste(sq, (int(round(x - pad * hscale)), int(round(y - pad))), sq)


def _single_source_row(boxes: list[list[int]] | list[tuple[int, int, int, int]]) -> bool:
    """True when all source span boxes share one text row (each overlaps the others by half the smaller height)."""
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            ov = min(a[3], b[3]) - max(a[1], b[1])
            if ov < 0.5 * min(a[3] - a[1], b[3] - b[1]):
                return False
    return True


def _squeeze_fit(
    text: str, fonts: FontRegistry, bold: bool, box_w: int, box_h: int, *, max_size: int, floor: int
) -> tuple[int, float] | None:
    """Largest condensed size whose single line fits `box_w` when squeezed to no less than `_MIN_HSCALE`."""
    avail = max(4.0, box_w - 2.0)
    for size in range(max_size, floor - 1, -1):
        top, bot = fonts.line_ink_vbounds(text, "condensed", bold, size)
        if bot - top > box_h + 2:
            continue
        lw = fonts.measure_line(text, "condensed", bold, size)
        if lw <= 0:
            return None
        hs = min(1.0, avail / lw)
        if hs >= _MIN_HSCALE:
            return size, hs
    return None


def _optical_start_y(
    lines: list[str],
    fonts: FontRegistry,
    family: str,
    bold: bool,
    size: int,
    line_h: float,
    th: int,
    valign: str,
    *,
    clipped_buffer: bool = False,
) -> float:
    """Compute optical draw y offset compensating for NotoSans's 35% cap_top head bearing."""
    cap_top, cap_bot, cap_h = fonts.cap_metrics(family, bold, size)
    if not lines:
        return 0.0
    first_t, first_b = fonts.line_ink_vbounds(lines[0], family, bold, size)
    _, last_b = fonts.line_ink_vbounds(lines[-1], family, bold, size)
    n = len(lines)
    ink_bot_rel = (n - 1) * line_h + last_b
    ink_h = max(1.0, ink_bot_rel - first_t)
    cap_block_h = (n - 1) * line_h + cap_h

    if valign == "top":
        y0 = -float(cap_top)
        if clipped_buffer and (y0 + first_t) < 0.0:
            y0 = -float(first_t)
        return y0
    if valign == "bottom":
        y0 = float(th) - (n - 1) * line_h - float(cap_bot)
        if clipped_buffer and (y0 + ink_bot_rel) > float(th):
            y0 = float(th) - ink_bot_rel
        return y0

    # Optical middle: center capital height in box, gently nudging only if Vietnamese accents/descenders clip
    y0 = (float(th) - cap_block_h) / 2.0 - float(cap_top)
    pad = 0.0 if clipped_buffer else 1.0
    if ink_h > float(th) - 2.0 * pad:
        return (float(th) - ink_h) / 2.0 - float(first_t)
    if y0 + first_t < pad:
        y0 = pad - float(first_t)
    if y0 + ink_bot_rel > float(th) - pad:
        y0 = float(th) - pad - ink_bot_rel
    return y0


def _merged_rbox(spans: list[dict[str, Any]]) -> list[float] | None:
    """One rotated rectangle for slanted label spans at a common angle (the lines of a multi-line label).

    None unless every span is a slanted label (prepare's `rbox`) within 3 degrees of the first.
    """
    if not spans or not all(s.get("rbox") for s in spans):
        return None
    rots = [int((s.get("style") or {}).get("rotate") or 0) for s in spans]
    if any(abs((r - rots[0] + 180) % 360 - 180) > 3 for r in rots):
        return None
    if len(spans) == 1:
        return [float(v) for v in spans[0]["rbox"]]
    rad = math.radians(_slant_angle(rots[0]))
    ux, uy = math.cos(rad), -math.sin(rad)
    vx, vy = -uy, ux
    along: list[float] = []
    across: list[float] = []
    for sp, rot in zip(spans, rots, strict=True):
        for px, py in rbox_polygon([float(v) for v in sp["rbox"]], _slant_angle(rot)):
            along.append(px * ux + py * uy)
            across.append(px * vx + py * vy)
    a_mid, c_mid = 0.5 * (min(along) + max(along)), 0.5 * (min(across) + max(across))
    return [a_mid * ux + c_mid * vx, a_mid * uy + c_mid * vy, max(along) - min(along), max(across) - min(across)]


def _same_slant(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two slanted labels at about the same angle (OCR deskew angles differ by a degree or two)."""
    if a.get("rbox") is None or b.get("rbox") is None:
        return False
    return abs((a["rotate"] - b["rotate"] + 180) % 360 - 180) <= 3


def _harmonize_sibling_groups(
    fitted: list[dict[str, Any]],
    fonts: FontRegistry,
) -> None:
    """Pass 2: Lock uniform `(family, size)` across sibling items of the same visual class on the page.

    Prevents erratic font-size and normal/condensed oscillation across bullet lists, repeated table
    columns (e.g. Acting type / Push side), and sibling pill headings without per-document rules.
    """
    n = len(fitted)
    if n < 2:
        return

    parent = list(range(n))

    def _find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        a = fitted[i]
        if a["overflowed"] or a["wrap_mode"] != "greedy" or a["hscale"] < 1.0:
            continue
        ax1, ay1, ax2, ay2 = a["box"]
        abw, abh = max(1, ax2 - ax1), max(1, ay2 - ay1)
        for j in range(i + 1, n):
            b = fitted[j]
            if b["overflowed"] or b["wrap_mode"] != "greedy" or b["hscale"] < 1.0:
                continue
            if (
                a["bold"] != b["bold"]
                or a["align"] != b["align"]
                or (a["rotate"] != b["rotate"] and not _same_slant(a, b))
                or a["in_cell"] != b["in_cell"]
            ):
                continue
            # A size written in the translation JSON is a cap; siblings only merge when they share a similar cap.
            if a["explicit_size"] != b["explicit_size"]:
                continue
            if (not a["in_cell"] or a["explicit_size"]) and abs(a["max_sz"] - b["max_sz"]) > 3:
                continue
            if a["in_cell"] and abs(a["chosen_sz"] - b["chosen_sz"]) > 5:
                continue
            bx1, by1, bx2, by2 = b["box"]
            bbw, bbh = max(1, bx2 - bx1), max(1, by2 - by1)

            same_group = False
            if a.get("rbox") is not None or b.get("rbox") is not None:
                # Slanted chart labels at one angle (curve labels of the same chart) share one size
                same_group = (
                    a.get("rbox") is not None and b.get("rbox") is not None and abs(a["max_sz"] - b["max_sz"]) <= 3
                )
            elif a["in_cell"]:
                # Repeated table cells of matching column width & row height
                if abs(abw - bbw) <= max(16, int(0.18 * max(abw, bbw))) and abs(abh - bbh) <= max(10, int(0.28 * max(abh, bbh))):
                    same_group = True
            elif a["align"] == "left" and (a["is_multiline"] or b["is_multiline"]):
                # Same-column prose / numbered list bullets
                if abs(ax1 - bx1) <= 40 and abs(abw - bbw) <= max(180, int(0.35 * max(abw, bbw))):
                    same_group = True
            elif a["bold"] and a["align"] == "center" and not a["is_multiline"] and not b["is_multiline"]:
                # Sibling centered bold pill/callout headings of similar height
                if abs(abh - bbh) <= 12:
                    same_group = True
            elif (
                a["align"] in ("left", "right")
                and not a["is_multiline"]
                and not b["is_multiline"]
                and abs(a["max_sz"] - b["max_sz"]) <= 3
            ):
                # Single-line labels stacked in one column (bullet-less lists, spec rows, legends): same edge, same size
                edge_a, edge_b = (ax1, bx1) if a["align"] == "left" else (ax2, bx2)
                if abs(edge_a - edge_b) <= 40 and abs(abh - bbh) <= max(10, int(0.5 * max(abh, bbh))):
                    same_group = True
            if same_group:
                _union(i, j)

    clusters: dict[int, list[dict[str, Any]]] = {}
    for i, item in enumerate(fitted):
        if item["overflowed"] or item["wrap_mode"] != "greedy":
            continue
        clusters.setdefault(_find(i), []).append(item)

    for grp in clusters.values():
        if len(grp) < 2:
            continue
        sizes = [g["chosen_sz"] for g in grp]
        fams = {g["fam"] for g in grp}
        if len(set(sizes)) == 1 and len(fams) == 1:
            continue
        spread = max(sizes) - min(sizes)
        if spread > 5:
            continue

        # Prefer uniform normal if every item fits within 1px of target_sz; else uniform condensed if mixed
        target_sz = min(sizes)
        # Never trade a readable member for uniformity: skip when the common size would breach a member's minimum.
        if target_sz < max(g["min_sz"] for g in grp):
            continue
        cond_votes = sum(1 for g in grp if g["fam"] == "condensed")
        target_fam = "condensed" if cond_votes >= max(1, len(grp) // 3) else "normal"

        # Verify every member fits cleanly with `(target_fam, target_sz)` without overflow
        trial: list[tuple[str, int, list[str], bool, float]] = []
        ok = True
        for g in grp:
            res = _layout_fit(
                g["text"],
                fonts,
                g["bold"],
                g["tw"],
                g["th"],
                max_size=target_sz,
                min_size=g["min_sz"],
                hard_floor=g["hard_floor"],
                multiline=g["is_multiline"],
                orig_pitch=g["orig_pitch"],
                in_cell=g["in_cell"],
                force_family=target_fam,
            )
            if res[3] or res[1] < target_sz - 1:
                ok = False
                break
            trial.append(res)

        if not ok and target_fam == "normal":
            # Retry with uniform condensed across the entire group
            target_fam = "condensed"
            trial = []
            ok = True
            for g in grp:
                res = _layout_fit(
                    g["text"],
                    fonts,
                    g["bold"],
                    g["tw"],
                    g["th"],
                    max_size=target_sz,
                    min_size=g["min_sz"],
                    hard_floor=g["hard_floor"],
                    multiline=g["is_multiline"],
                    orig_pitch=g["orig_pitch"],
                    in_cell=g["in_cell"],
                    force_family="condensed",
                )
                if res[3]:
                    ok = False
                    break
                trial.append(res)

        if ok:
            for g, (fam, sz, lns, ov, ovpx) in zip(grp, trial, strict=True):
                g["fam"] = fam
                g["chosen_sz"] = sz
                g["lines"] = lns
                g["overflowed"] = ov
                g["ov_px"] = ovpx


def _inherit_group_style(ref_spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Representative style of the spans one translation item replaces, weighted by character count.

    Bold and color follow the character majority and size the character-weighted median, so a single
    short mis-measured fragment cannot restyle a whole sentence.
    """
    styled = [(s.get("style") or {}, max(1, len((s.get("text") or "").strip()))) for s in ref_spans]
    if not styled:
        return {}
    rep = max(styled, key=lambda sw: sw[1])[0]
    out = dict(rep)
    total = sum(w for _, w in styled)
    out["bold"] = sum(w for st, w in styled if st.get("bold")) * 2 > total
    color_w: dict[str, int] = {}
    for st, w in styled:
        if st.get("color"):
            color_w[str(st["color"])] = color_w.get(str(st["color"]), 0) + w
    if color_w:
        out["color"] = max(color_w.items(), key=lambda kv: kv[1])[0]
    sized = sorted((int(st["size_px"]), w) for st, w in styled if st.get("size_px"))
    if sized:
        half, acc = 0.5 * sum(w for _, w in sized), 0
        for sz, w in sized:
            acc += w
            if acc >= half:
                out["size_px"] = sz
                break
    return out


# A span group whose bounding box is more than this many times larger than the sum of its span areas is
# almost certainly labels from unrelated places (e.g. the same label in three separate figures).
_MAX_GROUP_SPREAD_RATIO = 6.0
# ... or when two spans on one row are further apart than this many line heights (and at least this many px).
_MAX_GROUP_ROW_GAP = 8.0
_MIN_ROW_GAP_PX = 150.0
# A manual `box` claims every source span it covers by at least this fraction of the span's own area.
_BOX_CLAIM_COVERAGE = 0.5
# Share of ink-like pixels (outside the item's own spans) above which a flat fill would damage a picture.
_FOREIGN_INK_RATIO = 0.03
# Below that, a little foreign ink (a leader or dimension line crossing a label) is still cut by a flat fill:
# erase such labels letter by letter, keeping the fill only as the fallback (not paragraphs: body text has no
# leaders, and a letter-wise pass over a whole column is slow).
_LINE_INK_RATIO = 0.002
# Two drawn texts collide when their ink rectangles overlap by this share of the smaller one.
_INK_COLLISION_SHARE = 0.2
# Furthest a label may grow sideways (px at 250 DPI) when its translation would otherwise have to shrink.
_WIDE_PAD_X = 700
# Short labels (up to this many characters) whose source is one text row are never wrapped automatically.
_ONE_ROW_LABEL_MAX_CHARS = 32
# A one-line label that still has to drop below its minimum size may instead squeeze the condensed face horizontally
# down to this share of its natural width (like the narrow fonts CAD dimension text is set in).
_MIN_HSCALE = 0.8
# Justified lines must already fill this share of the box, and may stretch each gap by at most this many spaces.
_JUSTIFY_MIN_FILL = 0.72
_JUSTIFY_MAX_GAP = 2.2


def _foreign_ink_ratio(
    orig_arr: np.ndarray,
    box: tuple[int, int, int, int],
    owned_boxes: list[list[int]],
    bg_rgb: tuple[int, int, int],
    pad: int = 3,
) -> float:
    """Share of non-background pixels inside `box` that lie outside `owned_boxes` (grown by `pad`)."""
    x1, y1, x2, y2 = box
    h_img, w_img = orig_arr.shape[:2]
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w_img, x2), min(h_img, y2)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    owned = np.zeros((y2 - y1, x2 - x1), dtype=bool)
    for bx1, by1, bx2, by2 in owned_boxes:
        owned[max(0, by1 - pad - y1) : max(0, by2 + pad - y1), max(0, bx1 - pad - x1) : max(0, bx2 + pad - x1)] = True
    outside = ~owned
    area = int(outside.sum())
    if area < 300:
        return 0.0
    patch = orig_arr[y1:y2, x1:x2, :].astype(np.int16)
    dist = np.abs(patch - np.array(bg_rgb, dtype=np.int16)).sum(axis=2)
    return float(((dist > 90) & outside).sum()) / float(area)


def _group_row_gap(boxes: list[list[int]] | list[tuple[int, int, int, int]]) -> float:
    """Largest horizontal gap between row-mates of a group, in median line heights (0 when nothing is far apart).

    Catches labels strung along one row across separate figures, whose thin bounding box hides the spread
    from the area ratio.
    """
    if len(boxes) < 2:
        return 0.0
    heights = sorted(max(1, b[3] - b[1]) for b in boxes)
    med_h = float(heights[len(heights) // 2])
    worst = 0.0
    for i, a in enumerate(boxes):
        nearest = None  # gap to the next row-mate on the right; spans sitting in between fill the gap
        for j, b in enumerate(boxes):
            if i == j or min(a[3], b[3]) - max(a[1], b[1]) < 0.5 * med_h:
                continue  # not on the same row
            if b[0] < a[0] or (b[0] == a[0] and j < i):
                continue
            gap = b[0] - a[2]
            if nearest is None or gap < nearest:
                nearest = gap
        if nearest is not None and nearest > worst:
            worst = float(nearest)
    return worst / med_h if worst >= _MIN_ROW_GAP_PX else 0.0


def _group_spread_ratio(boxes: list[list[int]] | list[tuple[int, int, int, int]]) -> float:
    """Ratio of the group's bounding-box area to the summed span areas (1.0 for a tight paragraph)."""
    if len(boxes) < 2:
        return 1.0
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    total = sum(max(1, (b[2] - b[0]) * (b[3] - b[1])) for b in boxes)
    return max(1, (x1 - x0) * (y1 - y0)) / float(total)


def _box_coverage(span_box: list[int] | tuple[int, int, int, int], cover: tuple[int, int, int, int]) -> float:
    """Fraction of `span_box` area that lies inside `cover`."""
    ix0, iy0 = max(span_box[0], cover[0]), max(span_box[1], cover[1])
    ix1, iy1 = min(span_box[2], cover[2]), min(span_box[3], cover[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    area = max(1, (span_box[2] - span_box[0]) * (span_box[3] - span_box[1]))
    return ((ix1 - ix0) * (iy1 - iy0)) / float(area)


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

    # Stamp the rendered layout with the source PDF fingerprint so build-pdf never mixes documents
    source_sha256: str | None = None
    manifest_path = work_dir / "manifest.json"
    if manifest_path.is_file():
        source_sha256 = json.loads(manifest_path.read_text(encoding="utf-8-sig")).get("source_sha256")

    spans_by_id = {sp["id"]: sp for sp in spans_data.get("spans", [])}
    h_lines = barriers_data.get("h_lines", [])
    v_lines = barriers_data.get("v_lines", [])
    diag_lines = barriers_data.get("diag_lines", [])

    orig_img = Image.open(pages_dir / f"{tag}.png").convert("RGB")
    arr = np.array(orig_img)
    orig_arr = arr.copy()
    h_img, w_img = arr.shape[:2]
    img_gray = arr.mean(axis=2)

    items_raw = list(trans_data.get("items", []))
    warnings: list[str] = []
    errors: list[str] = []

    # Repeat rules (page `repeat` + shared work/repeat.json): translate recurring labels once. They only touch
    # spans that no explicit item claims, so explicit items always win.
    shared_rules: Any = None
    shared_path = work_dir / "repeat.json"
    if shared_path.is_file():
        try:
            shared_rules = json.loads(shared_path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            errors.append(f"ERROR: repeat.json (INVALID_REPEAT): not valid JSON ({exc})")
    rules = merge_rules(shared_rules, trans_data.get("repeat"), errors, page_no)
    if rules:
        explicit_claims: set[str] = set()
        for raw in items_raw:
            explicit_claims.update(raw.get("span_ids") or [])
            box = raw.get("box")
            if box and len(box) == 4:
                cover = tuple(int(round(v)) for v in box)
                explicit_claims.update(
                    sid for sid, sp in spans_by_id.items() if _box_coverage(sp["box"], cover) >= _BOX_CLAIM_COVERAGE  # type: ignore[arg-type]
                )
        rp_items = expand_repeat_rules(rules, list(spans_by_id.values()), explicit_claims)
        rp_claims = explicit_claims | {sid for it in rp_items for sid in it["span_ids"]}
        # A label inside a longer span ("M4x0.7 Thru.hole:Φ3.4"): replace that span by prefix / label / suffix
        # sub-spans so only the label is erased and the codes around it keep their pixels and searchable text.
        splits, embedded = split_embedded_labels(
            rules, list(spans_by_id.values()), rp_claims, img_gray, first_index=len(rp_items) + 1
        )
        if splits:
            spans_by_id = {
                k.get("id"): k for sid, sp in spans_by_id.items() for k in splits.get(sid, [sp])
            }
        items_raw += rp_items + embedded

    # Step 1: Resolve all item base boxes and identify untouched spans as neighbor barriers
    claimed_span_ids: set[str] = set()
    resolved_items: list[dict[str, Any]] = []
    for i, raw in enumerate(items_raw, start=1):
        item_id = str(raw.get("id") or f"T{i}")
        text = unicodedata.normalize("NFC", str(raw.get("text") or ""))
        if not text.strip():
            continue
        span_ids = raw.get("span_ids")
        ocr_tight = False
        explicit_box = raw.get("box")

        inherited_style: dict[str, Any] = {}
        orig_pitch: float | None = None
        rbox: list[float] | None = None
        ref_spans: list[dict[str, Any]] = []
        if span_ids:
            missing = [sid for sid in span_ids if sid not in spans_by_id]
            if missing:
                errors.append(f"ERROR: page {page_no} item {item_id} (INVALID_SPAN_ID): unknown span_ids {missing}")
                continue
            ref_spans = [spans_by_id[sid] for sid in span_ids]
            group_boxes = [s["box"] for s in ref_spans]
            spread = _group_spread_ratio(group_boxes)
            row_gap = _group_row_gap(group_boxes)
            if (spread > _MAX_GROUP_SPREAD_RATIO or row_gap > _MAX_GROUP_ROW_GAP) and not raw.get("allow_spread"):
                why = (
                    f"bounding box is {spread:.0f}x the area of the spans"
                    if spread > _MAX_GROUP_SPREAD_RATIO
                    else f"spans on one row are {row_gap:.0f} line-heights apart"
                )
                errors.append(
                    f"ERROR: page {page_no} item {item_id} (GROUP_SPREAD): span_ids {list(span_ids)} are scattered "
                    f"({why}); erasing it would wipe the drawing in between. "
                    "Split the item per label (or set \"allow_spread\": true to force)."
                )
                continue
            claimed_span_ids.update(span_ids)
            base_box = (
                min(s["box"][0] for s in ref_spans),
                min(s["box"][1] for s in ref_spans),
                max(s["box"][2] for s in ref_spans),
                max(s["box"][3] for s in ref_spans),
            )
            orig_pitch = _estimate_orig_line_pitch(ref_spans)
            inherited_style = _inherit_group_style(ref_spans)
            # A slanted chart label (prepare's `rbox`) is drawn in its own rotated rectangle; the lines of a
            # multi-line one share a rectangle spanning them all
            if raw.get("rotate") is None:
                rbox = _merged_rbox(ref_spans)
                if rbox is not None and len(ref_spans) > 1:
                    # line pitch across the slant (the axis-aligned boxes of slanted lines overlap)
                    rad = math.radians(_slant_angle(int(ref_spans[0]["style"]["rotate"])))
                    vx, vy = math.sin(rad), math.cos(rad)
                    offs = sorted(float(s["rbox"][0]) * vx + float(s["rbox"][1]) * vy for s in ref_spans)
                    orig_pitch = float(np.median(np.diff(offs)))
            # OCR boxes hug the glyphs (cap height), unlike native boxes that span the full line height.
            ocr_tight = all(s.get("source") == "ocr" for s in ref_spans)
        elif explicit_box and len(explicit_box) == 4:
            base_box = tuple(int(round(v)) for v in explicit_box)  # type: ignore[assignment]
            # A manual box replaces whatever OCR/native spans it covers: claim them so they are neither treated as
            # untouched barriers nor re-embedded as stale source text in the searchable layer.
            covered = [sp for sp in spans_by_id.values() if _box_coverage(sp["box"], base_box) >= _BOX_CLAIM_COVERAGE]
            claimed_span_ids.update(sp["id"] for sp in covered)
            # (cut to the box: a span OCR ran on into the next cell keeps that cell's text out of the erase)
            ref_spans = [{**sp, "box": [max(sp["box"][0], base_box[0]), max(sp["box"][1], base_box[1]),
                                        min(sp["box"][2], base_box[2]), min(sp["box"][3], base_box[3])]}
                         for sp in covered if not is_noise_span(sp)]
            # the label's own colour, rather than one sampled from the box (grey where thin strokes meet paper)
            inherited_style = {k: v for k, v in _inherit_group_style(ref_spans).items() if k == "color"}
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
            # what the erase works from: the spans the item replaces (a manual box: those it covers, else itself)
            "src_spans": ref_spans or [{"box": list(base_box), "style": {}}],
            "text": text,
            "bold": raw["bold"] if raw.get("bold") is not None else bool(inherited_style.get("bold", False)),
            "color_str": raw.get("color") if raw.get("color") is not None else inherited_style.get("color", "auto"),
            "bg_mode": str(raw.get("bg_mode") or "auto"),
            "align": str(raw.get("align") or "left"),
            "valign": str(raw.get("valign") or "middle"),
            "explicit_valign": raw.get("valign") is not None,
            "multiline": raw.get("multiline", "auto"),
            "size": raw.get("size") if raw.get("size") is not None else inherited_style.get("size_px"),
            "explicit_size": raw.get("size") is not None,
            "min_size": int(raw.get("min_size") or 16),
            "explicit_min_size": raw.get("min_size") is not None,
            "rotate": int(raw.get("rotate") if raw.get("rotate") is not None else inherited_style.get("rotate", 0)) % 360,
            "expand": raw.get("expand", "auto"),
            "ocr_tight": ocr_tight,
            "orig_pitch": orig_pitch,
            "justify": bool(raw.get("justify")),
            "paragraph": bool(raw.get("paragraph")) or bool(raw.get("justify")),
            "rbox": rbox,
        })

    # Ignore tiny 1-2 char pure-punctuation OCR artifacts (e.g. stray ')' in table headers) when checking cell barriers
    untouched_boxes = [
        tuple(sp["box"])
        for sid, sp in spans_by_id.items()
        if sid not in claimed_span_ids
        and (
            any(ch.isalnum() for ch in (sp.get("text") or ""))
            or len((sp.get("text") or "").strip()) >= 3
            or sp.get("split_from")  # code part cut off a label ("③" read as "®@"): never erase it
            or sp.get("keep_ink")  # circled item number prepare cut off the label it was glued to
        )
    ]

    # Step 2: Resolve final boxes (closed & open-side table cells, or RGB barrier-safe expansion)
    # and sample background colors strictly inside cell walls on the pristine original array.
    prepared_draw: list[dict[str, Any]] = []
    all_base_boxes = [it["base_box"] for it in resolved_items]
    for idx, it in enumerate(resolved_items):
        base_box = it["base_box"]
        fg_override = _parse_hex_color(it["color_str"])
        if it["rbox"] is not None:
            # Slanted label: no cell snapping or box growth; colours from inside its rotated rectangle
            s_bg, s_fg = slant_colors(orig_arr, it["rbox"], _slant_angle(it["rotate"]))
            prepared_draw.append({
                **it, "wide_args": None, "box": base_box, "in_cell": False, "clip_bounds": None,
                "eff_mode": "slant", "bg_rgb": s_bg, "bot_rgb": s_bg, "fg_rgb": fg_override or s_fg,
            })
            continue
        other_boxes = untouched_boxes + [b for j, b in enumerate(all_base_boxes) if j != idx]

        cell = detect_table_cells_around(base_box, h_lines, v_lines)
        c_left, c_right, c_top, c_bot = cell["left"], cell["right"], cell["top"], cell["bottom"]
        # Open-side table cell inference (tables without outer left/right vertical borders)
        if c_top is not None and c_bot is not None and (c_left is None) != (c_right is None):
            t_seg, b_seg = cell.get("top_seg"), cell.get("bottom_seg")
            if t_seg is not None and b_seg is not None:
                if c_left is None:
                    inferred_l = max(float(t_seg[0]), float(b_seg[0]))
                    if inferred_l <= base_box[0] + 4:
                        c_left = inferred_l
                elif c_right is None:
                    inferred_r = min(float(t_seg[2]), float(b_seg[2]))
                    if inferred_r >= base_box[2] - 4:
                        c_right = inferred_r

        # Build clip bounds strictly inside any enclosing vector cell rules so ring sampling never hits grid lines
        clip_x1 = int(round(c_left)) + 2 if c_left is not None else 0
        clip_y1 = int(round(c_top)) + 2 if c_top is not None else 0
        clip_x2 = int(round(c_right)) - 2 if c_right is not None else w_img
        clip_y2 = int(round(c_bot)) - 2 if c_bot is not None else h_img
        clip_bounds: tuple[int, int, int, int] | None = (
            (clip_x1, clip_y1, clip_x2, clip_y2) if (clip_x2 > clip_x1 + 4 and clip_y2 > clip_y1 + 4) else None
        )

        snapped_cell: tuple[int, int, int, int] | None = None
        if it["expand"] is not False and all(v is not None for v in (c_left, c_right, c_top, c_bot)):
            cx1 = int(round(c_left)) + 2
            cy1 = int(round(c_top)) + 2
            cx2 = int(round(c_right)) - 2
            cy2 = int(round(c_bot)) - 2
            cell_w, cell_h = cx2 - cx1, cy2 - cy1
            base_w, base_h = max(1, base_box[2] - base_box[0]), max(1, base_box[3] - base_box[1])
            if 20 <= cell_w <= max(460, int(base_w * 2.6)) and 14 <= cell_h <= max(140, int(base_h * 3.0)):
                has_diag = cell_has_diagonal_divider((cx1, cy1, cx2, cy2), diag_lines)
                has_foreign = any(
                    min(cx2, ox2) - max(cx1, ox1) > 4 and min(cy2, oy2) - max(cy1, oy1) > 4
                    for ox1, oy1, ox2, oy2 in other_boxes
                )
                if not has_diag and not has_foreign and cx2 > cx1 + 8 and cy2 > cy1 + 8:
                    snapped_cell = (cx1, cy1, cx2, cy2)

        sample_clip = snapped_cell if snapped_cell is not None else clip_bounds
        sample_box = base_box
        if sample_clip is not None:
            sx1 = max(sample_clip[0], min(sample_clip[2] - 1, base_box[0]))
            sy1 = max(sample_clip[1], min(sample_clip[3] - 1, base_box[1]))
            sx2 = max(sx1 + 1, min(sample_clip[2], base_box[2]))
            sy2 = max(sy1 + 1, min(sample_clip[3], base_box[3]))
            sample_box = (sx1, sy1, sx2, sy2)

        det_mode, bg_rgb, bot_rgb, fg_rgb = _sample_ring_and_mode(
            orig_arr, sample_box, fg_override, clip_bounds=sample_clip
        )
        bg_lum = sum(bg_rgb) / 3.0

        if it["expand"] is False:
            final_box = base_box
        elif snapped_cell is not None:
            final_box = snapped_cell
        else:
            is_vert = it["rotate"] in (90, 270)
            max_main = 18 if it["align"] != "left" else 24
            # A vertical label read by OCR may grow across its line as far as a native line box would span: room
            # for the Vietnamese diacritics above and below the cap height the OCR box hugs. On scans the margin
            # is speckled, so only solid ink (not grain or the label's own anti-aliased edge) stops that growth.
            across = max(4, int(0.3 * (base_box[2] - base_box[0]))) if is_vert and it["ocr_tight"] else 4
            expanded = safe_expand_box(
                base_box,
                other_boxes,
                h_lines,
                v_lines,
                (w_img, h_img),
                img_gray=img_gray,
                bg_lum=bg_lum,
                img_rgb=orig_arr,
                bg_rgb=bg_rgb,
                max_pad_x=across if is_vert else max_main,
                max_pad_y=max_main if is_vert else 6,
                border_margin=3,
                neighbor_margin=4,
                halo_px=across + 3 if across > 4 else 0,
            )
            if is_vert:
                final_box = expanded
            else:
                # Guarantee >=1px clearance around non-barrier OCR ink edges (clears anti-aliased edge slivers)
                ex1, ey1, ex2, ey2 = expanded
                if ey2 == base_box[3] and (c_bot is None or base_box[3] + 2 < c_bot):
                    ey2 = min(h_img, ey2 + 1)
                if ey1 == base_box[1] and (c_top is None or base_box[1] - 2 > c_top):
                    ey1 = max(0, ey1 - 1)
                if ex1 == base_box[0] and (c_left is None or base_box[0] - 2 > c_left):
                    ex1 = max(0, ex1 - 1)
                if ex2 == base_box[2] and (c_right is None or base_box[2] + 2 < c_right):
                    ex2 = min(w_img, ex2 + 1)
                if it["align"] == "left":
                    final_box = (max(ex1, base_box[0] - 2), ey1, ex2, ey2)
                elif it["align"] == "right":
                    final_box = (ex1, ey1, min(ex2, base_box[2] + 2), ey2)
                else:
                    final_box = (ex1, ey1, ex2, ey2)

        eff_mode = det_mode if it["bg_mode"] == "auto" else it["bg_mode"]
        fill_mode = None
        # Never flat-fill over a picture: if the area outside the item's own source spans holds real ink (figure,
        # photo, CAD strokes), erase only text-coloured strokes instead of painting the whole box.
        if it["bg_mode"] == "auto" and eff_mode == "solid":
            owned = [sp["box"] for sp in it["src_spans"]]
            foreign = _foreign_ink_ratio(orig_arr, final_box, owned, bg_rgb)
            if foreign > _FOREIGN_INK_RATIO:
                eff_mode = "stroke_mask"
            elif foreign > _LINE_INK_RATIO and snapped_cell is None and not it["paragraph"]:
                eff_mode, fill_mode = "stroke_mask", "solid"  # letter by letter, else the flat fill as before
        # Re-sample gradient endpoints on final_box when a horizontal/vertical banner expanded wider than base_box
        if eff_mode in ("gradient_h", "gradient_v") and final_box != sample_box:
            _, bg_rgb, bot_rgb, _ = _sample_ring_and_mode(orig_arr, final_box, fg_rgb, clip_bounds=sample_clip)

        # On scan grain or a stipple field a fill over the whole box shows as a flat patch and cuts chart curves:
        # erase only the letters there and refill them from the background beside them.
        fill_mode = fill_mode or eff_mode
        if (it["bg_mode"] == "auto" and eff_mode != "slant"
                and textured_background(orig_arr, final_box, bg_rgb, fg_rgb)):
            eff_mode = "texture"

        # Remember how to widen this box later, but only for free-floating horizontal labels (not table cells).
        wide_args = None
        if it["expand"] is not False and snapped_cell is None and it["rotate"] == 0:
            wide_args = {"other_boxes": other_boxes, "bg_lum": bg_lum, "bg_rgb": bg_rgb}

        prepared_draw.append({
            **it,
            "wide_args": wide_args,
            "box": final_box,
            "in_cell": snapped_cell is not None,
            "clip_bounds": sample_clip,
            "eff_mode": eff_mode,
            "fill_mode": fill_mode,
            "bg_rgb": bg_rgb,
            "bot_rgb": bot_rgb,
            "fg_rgb": fg_rgb,
        })

    # Step 3: Erase all original text boxes on working pixel array
    for it in prepared_draw:
        if it["eff_mode"] == "slant":
            erase_slanted_glyphs(arr, orig_arr, it["rbox"], _slant_angle(it["rotate"]), it["bg_rgb"])
            continue
        # On a drawing (stroke_mask outside table cells), erase letter by letter too: painting every text-coloured
        # pixel of the box cuts the extension, dimension and leader lines running through the label.
        letterwise = it["eff_mode"] == "texture" or (
            it["eff_mode"] == "stroke_mask" and it.get("bg_mode") == "auto" and not it["in_cell"])
        if letterwise:
            src = it["src_spans"]
            sizes = [int((sp.get("style") or {}).get("size_px") or 0) for sp in src]
            bx1, by1, bx2, by2 = it["base_box"]
            lines = it["text"].count("\n") + 1
            glyph_px = (int(np.median([v for v in sizes if v > 0])) if any(sizes)
                        else max(10, min(bx2 - bx1, by2 - by1) // lines))
            if erase_glyphs_textured(arr, orig_arr, it["box"], it["bg_rgb"], it["fg_rgb"], glyph_px,
                                     [sp["box"] for sp in src], colour_ink=it["eff_mode"] == "stroke_mask"):
                continue
            it["eff_mode"] = it["fill_mode"]  # letters not found apart from the drawing: fill as before
        _erase_box(
            arr,
            it["box"],
            it["eff_mode"],
            it["bg_rgb"],
            it["bot_rgb"],
            it["fg_rgb"],
            orig_arr=orig_arr,
            clip_bounds=it["clip_bounds"],
        )

    # Benchmark only (dev/bench.py sets LUKA_BENCH_ERASED): keep the page as erased, before any Vietnamese is drawn,
    # with each item's source span boxes, so English left behind by the erase can be measured.
    if os.environ.get("LUKA_BENCH_ERASED"):
        Image.fromarray(arr).save(str(rendered_dir / f"{tag}_erased.png"))
        (rendered_dir / f"{tag}_erased.json").write_text(json.dumps({"items": [
            {"id": it["id"], "mode": it["eff_mode"], "rbox": it["rbox"], "rotate": it["rotate"],
             "box": list(it["box"]), "bg_rgb": list(it["bg_rgb"]), "fg_rgb": list(it["fg_rgb"]),
             "src_boxes": [sp["box"] for sp in it["src_spans"] if "id" in sp],  # (not a bare manual box: no text known)
             "src_rboxes": [sp.get("rbox") for sp in it["src_spans"] if "id" in sp]}
            for it in prepared_draw]}), encoding="utf-8")

    # Step 4a (Pass 1): Fit typography per item using real FreeType ink bounds & NotoSans metrics
    fitted_items: list[dict[str, Any]] = []
    for it in prepared_draw:
        x1, y1, x2, y2 = it["box"]
        bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        rot = it["rotate"]
        tw, th = (bh, bw) if rot in (90, 270) else (bw, bh)
        if it["rbox"] is not None:
            tw, th = int(it["rbox"][2]), int(it["rbox"][3])

        if it["rbox"] is not None and it["multiline"] == "auto":
            is_multiline = "\n" in it["text"] or len(it["span_ids"]) > 1
        elif it["multiline"] == "auto":
            is_multiline = ("\n" in it["text"]) or (
                th >= 42 and (len(it["span_ids"]) > 1 or th > 1.7 * (it["size"] or 22))
            )
            # A free-floating label whose source sat on one line (CAD dimension text, callouts) stays on one line:
            # it widens, switches to condensed or squeezes instead of wrapping out of its spot.
            if (
                is_multiline
                and "\n" not in it["text"]
                and len(it["text"]) <= _ONE_ROW_LABEL_MAX_CHARS
                and not it["in_cell"]
                and rot == 0
            ):
                src = [sp["box"] for sp in it["src_spans"]]
                one_row = _single_source_row(src) if it["span_ids"] or it["src_spans"][0].get("id") else tw >= 3 * th
                if src and one_row:  # (a manual box with no span in it: a long flat box holds one row)
                    is_multiline = False
        else:
            is_multiline = bool(it["multiline"])
        fit_text, wrap_mode = it["text"], "greedy"
        if it["paragraph"] and rot == 0:
            # Prose paragraph: ignore the translator's hard line breaks and re-wrap to the box width.
            fit_text = _reflow_text(it["text"])
            wrap_mode = "justify" if it["justify"] else "flow"
            is_multiline = True

        # Auto top-align multi-line left-aligned prose outside table cells so first line matches original Y
        eff_valign = it["valign"]
        if not it["explicit_valign"] and not it["in_cell"] and it["align"] == "left" and is_multiline and rot == 0:
            eff_valign = "top"

        if it["size"] is not None:
            max_sz = int(it["size"])
        else:
            max_sz = max(14, int(round(th * (0.45 if is_multiline else 0.92))))
        if not is_multiline:
            # Single-line ink height in NotoSans is ~0.72..0.96*em (cap-height..descender), so cap sensibly
            cap_mult = 0.88 if rot in (90, 270) else 1.24
            max_sz = min(max_sz, max(12, int(round(th * cap_mult))))

        min_sz = it["min_size"] if it.get("explicit_min_size") else min(it["min_size"], max_sz)
        hard_floor = 11

        fam, chosen_sz, lines, overflowed, ov_px = _layout_fit(
            fit_text,
            fonts,
            it["bold"],
            tw,
            th,
            max_size=max_sz,
            min_size=min_sz,
            hard_floor=hard_floor,
            multiline=is_multiline,
            orig_pitch=it["orig_pitch"],
            in_cell=it["in_cell"],
            wrap_mode=wrap_mode,
        )

        # Demand-driven widening: Vietnamese is longer than the English it replaces. When a single-line label had to
        # shrink, switch to the condensed face or overflow, grow its box sideways into genuinely free background
        # (stopping at ink, rules and neighbours) and refit before accepting the smaller text.
        if (
            it["wide_args"] is not None
            and not is_multiline
            and rot == 0
            and not it["in_cell"]
            and (overflowed or chosen_sz < max_sz - 1 or fam == "condensed")
        ):
            wa = it["wide_args"]
            wide = safe_expand_box(
                it["base_box"],
                wa["other_boxes"],
                h_lines,
                v_lines,
                (w_img, h_img),
                img_gray=img_gray,
                bg_lum=wa["bg_lum"],
                img_rgb=orig_arr,
                bg_rgb=wa["bg_rgb"],
                max_pad_x=_WIDE_PAD_X,
                max_pad_y=0,
                border_margin=3,
                neighbor_margin=4,
                halo_px=2,
            )
            bx1, by1, bx2, by2 = it["box"]
            if it["align"] == "right":
                nx1, nx2 = min(bx1, wide[0]), bx2
            elif it["align"] == "center":
                grow = min(bx1 - wide[0], wide[2] - bx2)
                nx1, nx2 = bx1 - max(0, grow), bx2 + max(0, grow)
            else:
                nx1, nx2 = bx1, max(bx2, wide[2])
            if nx2 - nx1 > bw + 6:
                r_fam, r_sz, r_lines, r_ov, r_ovpx = _layout_fit(
                    it["text"], fonts, it["bold"], nx2 - nx1, th,
                    max_size=max_sz, min_size=min_sz, hard_floor=hard_floor, multiline=False,
                    orig_pitch=it["orig_pitch"], in_cell=False,
                )
                better = (overflowed and not r_ov) or (
                    not r_ov and (r_sz > chosen_sz or (r_sz == chosen_sz and fam == "condensed" and r_fam == "normal"))
                )
                if better:
                    fam, chosen_sz, lines, overflowed, ov_px = r_fam, r_sz, r_lines, r_ov, r_ovpx
                    it = {**it, "box": (nx1, by1, nx2, by2)}
                    tw = nx2 - nx1

        # Last resort before a one-line label drops below its minimum size or overflows (dimension text boxed in by
        # extension lines): squeeze the condensed face horizontally, as CAD drawings set it in narrow fonts.
        hscale = 1.0
        if (
            not is_multiline
            and rot == 0
            and len(lines) == 1
            and lines[0].strip()
            and (overflowed or chosen_sz < min_sz)
        ):
            sq = _squeeze_fit(lines[0], fonts, it["bold"], tw, th, max_size=max_sz, floor=hard_floor)
            if sq is not None and (overflowed or sq[0] > chosen_sz):
                fam, chosen_sz, overflowed, ov_px = "condensed", sq[0], False, 0.0
                hscale = sq[1]

        # For rotated text painted into a clipped off-screen buffer, guarantee 0 clipping of Vietnamese diacritics
        if rot != 0 and len(lines) == 1 and lines[0]:
            while chosen_sz > hard_floor:
                t_b, b_b = fonts.line_ink_vbounds(lines[0], fam, it["bold"], chosen_sz)
                if (b_b - t_b) <= th:
                    break
                chosen_sz -= 1

        fitted_items.append({
            **it,
            "tw": tw,
            "th": th,
            "is_multiline": is_multiline,
            "eff_valign": eff_valign,
            "max_sz": max_sz,
            "min_sz": min_sz,
            "hard_floor": hard_floor,
            "fam": fam,
            "fit_text": fit_text,
            "wrap_mode": wrap_mode,
            "chosen_sz": chosen_sz,
            "hscale": hscale,
            "lines": lines,
            "overflowed": overflowed,
            "ov_px": ov_px,
        })

    # Step 4b (Pass 2): Harmonize font size & family across sibling visual groups (lists, table columns, pills)
    _harmonize_sibling_groups(fitted_items, fonts)

    # Step 4c: Draw Vietnamese typography cleanly on Pillow canvas using optical NotoSans positioning
    canvas = Image.fromarray(arr)
    draw = ImageDraw.Draw(canvas)
    layout_records: list[dict[str, Any]] = []
    ink_rects: list[tuple[str, tuple[float, float, float, float]]] = []

    for it in fitted_items:
        x1, y1, x2, y2 = it["box"]
        bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        rot = it["rotate"]
        tw, th = it["tw"], it["th"]
        fam, chosen_sz, lines = it["fam"], it["chosen_sz"], it["lines"]

        if it["overflowed"]:
            warnings.append(
                f"WARNING: page {page_no} item {it['id']} (OVERFLOW): exceeds box by {it['ov_px']:.0f}px "
                f"at floor {it['hard_floor']}px — shorten text: {it['text']!r}"
            )
        elif chosen_sz < it["min_sz"]:
            warnings.append(
                f"WARNING: page {page_no} item {it['id']} (TINY_FONT): shrunk to {chosen_sz}px (< {it['min_sz']}px, "
                f"fam={fam}) — consider shortening: {it['text']!r}"
            )

        line_h = _calc_line_h(chosen_sz, it["orig_pitch"], it["in_cell"])
        # For top-aligned prose, anchor the first line to original `base_box[1]` (not upward-expanded `y1`)
        # so translated bullets stay baseline-aligned with untouched numbering ('2.', '3.', '7.'...) on the left.
        draw_y_origin = float(y1)
        draw_th = th
        if rot == 0 and it["eff_valign"] == "top" and not it["in_cell"]:
            anchor_y = max(y1, it["base_box"][1])
            if y2 - anchor_y >= 10:
                draw_y_origin = float(anchor_y)
                draw_th = y2 - anchor_y
        start_y = _optical_start_y(
            lines,
            fonts,
            fam,
            it["bold"],
            chosen_sz,
            line_h,
            draw_th,
            it["eff_valign"],
            clipped_buffer=(rot != 0),
        )

        if rot == 0:
            ink_x0, ink_x1 = float(x2), float(x1)
            ends = [True] * len(lines)
            if it["wrap_mode"] == "justify":
                w_lines, w_ends = _wrap_text_ex(
                    it["fit_text"], fonts, fam, it["bold"], chosen_sz, max(4.0, tw - 2.0), True, "justify"
                )
                if w_lines == lines:
                    ends = w_ends
            for li, ln in enumerate(lines):
                lw = fonts.measure_line(ln, fam, it["bold"], chosen_sz) * it["hscale"]
                words = ln.split(" ")
                if not ends[li] and len(words) >= 2 and lw >= _JUSTIFY_MIN_FILL * (bw - 1):
                    space_w = fonts.measure_line(" ", fam, it["bold"], chosen_sz)
                    extra = (bw - 1) - lw
                    if 0 < extra <= _JUSTIFY_MAX_GAP * space_w * (len(words) - 1):
                        gap = space_w + extra / (len(words) - 1)
                        wx, wy = float(x1), draw_y_origin + start_y + li * line_h
                        for word in words:
                            fonts.draw_line(draw, (wx, wy), word, fam, it["bold"], chosen_sz, it["fg_rgb"])
                            wx += fonts.measure_line(word, fam, it["bold"], chosen_sz) + gap
                        ink_x0, ink_x1 = min(ink_x0, float(x1)), max(ink_x1, float(x1) + bw - 1)
                        continue
                if it["align"] == "center":
                    lx = x1 + max(0.0, (bw - lw) / 2.0)
                elif it["align"] == "right":
                    lx = x1 + max(0.0, bw - lw)
                else:
                    lx = float(x1)
                if ln.strip():
                    ink_x0, ink_x1 = min(ink_x0, lx), max(ink_x1, lx + lw)
                ly = draw_y_origin + start_y + li * line_h
                if it["hscale"] < 1.0:
                    _draw_squeezed(canvas, fonts, (lx, ly), ln, fam, it["bold"], chosen_sz, it["fg_rgb"], it["hscale"])
                else:
                    fonts.draw_line(draw, (lx, ly), ln, fam, it["bold"], chosen_sz, it["fg_rgb"])
            if ink_x1 > ink_x0:
                ink_top = draw_y_origin + start_y
                ink_rects.append((it["id"], (ink_x0, ink_top, ink_x1, ink_top + len(lines) * line_h)))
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
                fonts.draw_line(tdraw, (lx, start_y + li * line_h), ln, fam, it["bold"], chosen_sz, rgba)
            if it["rbox"] is not None:
                rot_img = tmp.rotate(rot, expand=True, resample=Image.Resampling.BICUBIC)
                cx, cy = it["rbox"][0], it["rbox"][1]
                canvas.paste(rot_img, (int(round(cx - rot_img.width / 2)), int(round(cy - rot_img.height / 2))), rot_img)
            else:
                rot_img = tmp.rotate(rot, expand=True)
                canvas.paste(rot_img, (x1, y1), rot_img)

        layout_records.append({
            "id": it["id"],
            "box": list(it["box"]),
            "text": it["text"],
            "font_family": fam,
            "size_px": chosen_sz,
            "bold": bool(it["bold"]),
            "lines": len([ln for ln in lines if ln.strip()]),
            **({"hscale": round(it["hscale"], 3)} if it["hscale"] < 1.0 else {}),
            "rotate": rot,
            **({"rbox": it["rbox"]} if it["rbox"] is not None else {}),
            "bg_mode_used": it["eff_mode"],
            "fg_rgb": list(it["fg_rgb"]),
            "bg_rgb": list(it["bg_rgb"]),
        })

    # Judge collisions on the text actually drawn (not on the expanded erase boxes, which legitimately touch).
    for i in range(len(ink_rects)):
        for j in range(i + 1, len(ink_rects)):
            id_a, a = ink_rects[i]
            id_b, b = ink_rects[j]
            ix = min(a[2], b[2]) - max(a[0], b[0])
            iy = min(a[3], b[3]) - max(a[1], b[1])
            if ix <= 0 or iy <= 0:
                continue
            smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
            share = (ix * iy) / max(1.0, smaller)
            if share >= _INK_COLLISION_SHARE:
                warnings.append(
                    f"WARNING: page {page_no} item {id_a} & {id_b} (BOX_COLLISION): "
                    f"translated texts overlap ({share:.0%} of the smaller one)"
                )

    # Source spans left untouched: embed the clean ones as searchable text (no OCR speckle / stacked duplicates)
    # and flag those that still carry English words, so forgotten labels do not slip through.
    untouched_spans = [sp for sid, sp in spans_by_id.items() if sid not in claimed_span_ids]
    clean_untouched = searchable_untouched(untouched_spans)
    untouched_records = [
        {"id": sp["id"], "box": sp["box"], "text": sp["text"], "rotate": (sp.get("style") or {}).get("rotate", 0)}
        for sp in clean_untouched
    ]
    hint_pairs, hint_total = untranslated_hints(untouched_spans)
    if hint_total:
        shown = " | ".join(f"{sid} {txt[:40]!r}" for sid, txt in hint_pairs)
        more = f" (+{hint_total - len(hint_pairs)} more)" if hint_total > len(hint_pairs) else ""
        warnings.append(
            f"WARNING: page {page_no} (UNTRANSLATED_HINT): {hint_total} source span(s) still hold English words: {shown}{more}"
        )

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
                "source_sha256": source_sha256,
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
