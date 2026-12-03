"""Layout barriers (table borders, vector rules) and safe box expansion without touching borders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pymupdf


@dataclass(frozen=True)
class Segment:
    """Axis-aligned line barrier in pixel coordinates (at target DPI)."""

    x0: float
    y0: float
    x1: float
    y1: float


def extract_vector_barriers(
    page: pymupdf.Page, scale: float
) -> tuple[list[list[float]], list[list[float]], list[list[float]]]:
    """Extract horizontal, vertical, and diagonal divider rules from PDF drawings in pixel coordinates.

    Returns `(h_lines, v_lines, diag_lines)` where each entry is `[x0, y0, x1, y1]` in pixel space.
    `diag_lines` captures diagonal split lines inside table header cells (e.g. `Cylinder model \\ Accessories`)
    so cell snapping never erases the diagonal slash.
    """
    h_lines: list[list[float]] = []
    v_lines: list[list[float]] = []
    diag_lines: list[list[float]] = []
    min_len_px = 18.0
    min_filled_rule_len_px = 24.0
    min_filled_rule_aspect = 8.0
    max_rule_thick_px = 6.0

    def _add_seg(x0: float, y0: float, x1: float, y1: float) -> None:
        xa, xb = (x0, x1) if x0 <= x1 else (x1, x0)
        ya, yb = (y0, y1) if y0 <= y1 else (y1, y0)
        dx, dy = xb - xa, yb - ya
        if dy <= 2.5 and dx >= min_len_px:
            ym = 0.5 * (ya + yb)
            h_lines.append([round(xa, 1), round(ym, 1), round(xb, 1), round(ym, 1)])
        elif dx <= 2.5 and dy >= min_len_px:
            xm = 0.5 * (xa + xb)
            v_lines.append([round(xm, 1), round(ya, 1), round(xm, 1), round(yb, 1)])
        elif dx >= 16.0 and dy >= 14.0 and dx <= 450.0 and dy <= 180.0:
            diag_lines.append([round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)])

    # get_drawings() yields unrotated-page coordinates; map into the displayed (/Rotate-aware) frame.
    rot_matrix = page.rotation_matrix if int(getattr(page, "rotation", 0) or 0) % 360 else None

    for dr in page.get_drawings():
        r = dr.get("rect")
        if r is None:
            continue
        if rot_matrix is not None:
            r = pymupdf.Rect(r) * rot_matrix
        rw, rh = r.width * scale, r.height * scale
        dtype = dr.get("type") or ""
        # Thin filled rule rectangle (aspect + length guard skips outlined text glyphs like '[', ']', 'I', 'l')
        if (
            "f" in dtype
            and rw >= min_filled_rule_len_px
            and 0.2 <= rh <= max_rule_thick_px
            and rw >= rh * min_filled_rule_aspect
        ):
            ym = 0.5 * (r.y0 + r.y1) * scale
            h_lines.append([round(r.x0 * scale, 1), round(ym, 1), round(r.x1 * scale, 1), round(ym, 1)])
            continue
        if (
            "f" in dtype
            and rh >= min_filled_rule_len_px
            and 0.2 <= rw <= max_rule_thick_px
            and rh >= rw * min_filled_rule_aspect
        ):
            xm = 0.5 * (r.x0 + r.x1) * scale
            v_lines.append([round(xm, 1), round(r.y0 * scale, 1), round(xm, 1), round(r.y1 * scale, 1)])
            continue
        # Only inspect stroked paths for explicit line/rect edges (skip thousands of outlined text glyph fills)
        if "s" not in dtype:
            continue
        for item in dr.get("items", ()):
            op = item[0]
            if op == "l":
                p1, p2 = item[1], item[2]
                if rot_matrix is not None:
                    p1, p2 = pymupdf.Point(p1) * rot_matrix, pymupdf.Point(p2) * rot_matrix
                _add_seg(p1.x * scale, p1.y * scale, p2.x * scale, p2.y * scale)
            elif op == "re":
                rr = item[1]
                if rot_matrix is not None:
                    rr = pymupdf.Rect(rr) * rot_matrix
                x0, y0, x1, y1 = rr.x0 * scale, rr.y0 * scale, rr.x1 * scale, rr.y1 * scale
                if (x1 - x0) >= min_len_px and (y1 - y0) >= min_len_px:
                    _add_seg(x0, y0, x1, y0)
                    _add_seg(x0, y1, x1, y1)
                    _add_seg(x0, y0, x0, y1)
                    _add_seg(x1, y0, x1, y1)
                elif (x1 - x0) >= min_len_px and (y1 - y0) <= max_rule_thick_px:
                    _add_seg(x0, 0.5 * (y0 + y1), x1, 0.5 * (y0 + y1))
                elif (y1 - y0) >= min_len_px and (x1 - x0) <= max_rule_thick_px:
                    _add_seg(0.5 * (x0 + x1), y0, 0.5 * (x0 + x1), y1)

    return _dedup_lines(h_lines, horizontal=True), _dedup_lines(v_lines, horizontal=False), diag_lines


def _dedup_lines(lines: list[list[float]], *, horizontal: bool) -> list[list[float]]:
    """Merge collinear touching/overlapping line segments (e.g. split table sub-cell borders)."""
    if not lines:
        return []
    # Bucket by orthogonal coordinate (2 px grid) and merge overlapping/touching intervals along the main axis
    buckets: dict[int, list[tuple[float, float, float]]] = {}
    for seg in lines:
        if horizontal:
            coord, a, b = seg[1], min(seg[0], seg[2]), max(seg[0], seg[2])
        else:
            coord, a, b = seg[0], min(seg[1], seg[3]), max(seg[1], seg[3])
        key = round(coord / 2.0)
        buckets.setdefault(key, []).append((a, b, coord))

    out: list[list[float]] = []
    for segs in buckets.values():
        segs.sort(key=lambda t: t[0])
        cur_a, cur_b, cur_c = segs[0]
        for a, b, c in segs[1:]:
            if a <= cur_b + 3.0:
                cur_b = max(cur_b, b)
                cur_c = 0.5 * (cur_c + c)
            else:
                if horizontal:
                    out.append([round(cur_a, 1), round(cur_c, 1), round(cur_b, 1), round(cur_c, 1)])
                else:
                    out.append([round(cur_c, 1), round(cur_a, 1), round(cur_c, 1), round(cur_b, 1)])
                cur_a, cur_b, cur_c = a, b, c
        if horizontal:
            out.append([round(cur_a, 1), round(cur_c, 1), round(cur_b, 1), round(cur_c, 1)])
        else:
            out.append([round(cur_c, 1), round(cur_a, 1), round(cur_c, 1), round(cur_b, 1)])
    return out


def has_vertical_barrier_between(
    x_left: float,
    x_right: float,
    y0: float,
    y1: float,
    v_lines: list[list[float]],
) -> bool:
    """True when a vertical table/column rule cuts between x_left and x_right over the vertical span [y0, y1]."""
    if x_right <= x_left:
        return False
    h = max(1.0, y1 - y0)
    for vx, vy0, _, vy1 in v_lines:
        if x_left - 1.0 <= vx <= x_right + 1.0:
            ov = min(y1, vy1) - max(y0, vy0)
            if ov >= 0.45 * h:
                return True
    return False


# Within the halo band only ink this far from the background counts (a ~210 grey anti-alias edge on white does not)
_HALO_RGB_THRESH = 90.0
_HALO_GRAY_THRESH = 52.0


def _pixel_barrier_limit(
    img_gray: np.ndarray | None,
    box: tuple[int, int, int, int],
    side: str,
    max_probe: int,
    bg_lum: float | None,
    *,
    img_rgb: np.ndarray | None = None,
    bg_rgb: tuple[int, int, int] | None = None,
    halo_px: int = 0,
) -> int:
    """Probe outward on `side` ('left'|'right'|'top'|'bottom') for a border, color edge, or foreign ink.

    `halo_px`: the first columns/rows next to the box only stop on solid ink, so the faint anti-aliased edge of the
    box's own glyphs (OCR boxes often clip the last stroke by a pixel) does not read as a neighbour.
    """
    use_rgb = img_rgb is not None and bg_rgb is not None
    if not use_rgb and (img_gray is None or bg_lum is None):
        return max_probe
    h_img, w_img = (img_rgb.shape[:2] if use_rgb else img_gray.shape[:2])  # type: ignore[union-attr]
    x1, y1, x2, y2 = box
    bh, bw = max(1, y2 - y1), max(1, x2 - x1)
    # Trim 12% from perpendicular ends to avoid hitting corner artifacts while still catching cell/pill walls
    my = max(1, int(bh * 0.12))
    mx = max(1, int(bw * 0.12))
    ya, yb = min(y2 - 1, y1 + my), max(y1 + 1, y2 - my)
    xa, xb = min(x2 - 1, x1 + mx), max(x1 + 1, x2 - mx)
    # RGB distance catches light-gray borders on tinted badges/pills (e.g. #B5B6B6 on #DFEAF7, dist ~36)
    rgb_thresh = 20.0
    gray_thresh = 24.0
    bg_vec = np.array(bg_rgb, dtype=np.float32) if use_rgb else None

    for step in range(1, max_probe + 1):
        if side == "left":
            x = x1 - step
            if x < 0:
                return step - 1
            strip = img_rgb[ya:yb, x] if use_rgb else img_gray[ya:yb, x]  # type: ignore[index]
        elif side == "right":
            x = x2 + step - 1
            if x >= w_img:
                return step - 1
            strip = img_rgb[ya:yb, x] if use_rgb else img_gray[ya:yb, x]  # type: ignore[index]
        elif side == "top":
            y = y1 - step
            if y < 0:
                return step - 1
            strip = img_rgb[y, xa:xb] if use_rgb else img_gray[y, xa:xb]  # type: ignore[index]
        else:
            y = y2 + step - 1
            if y >= h_img:
                return step - 1
            strip = img_rgb[y, xa:xb] if use_rgb else img_gray[y, xa:xb]  # type: ignore[index]

        if strip.size == 0:
            return step - 1
        halo = step <= halo_px
        if use_rgb:
            dist = np.linalg.norm(strip.astype(np.float32) - bg_vec, axis=1)
            changed = dist > (_HALO_RGB_THRESH if halo else rgb_thresh)
        else:
            diff = np.abs(strip.astype(np.float32) - float(bg_lum))  # type: ignore[arg-type]
            changed = diff > (_HALO_GRAY_THRESH if halo else gray_thresh)
        if float(np.mean(changed)) >= 0.35 or int(np.sum(changed)) >= 6:
            return max(0, step - 1)
    return max_probe


def trim_box_to_edge_barriers(
    box: list[int] | tuple[int, int, int, int],
    h_lines: list[list[float]],
    v_lines: list[list[float]],
    *,
    edge_tol: int = 6,
) -> tuple[int, int, int, int]:
    """Pull back minor OCR bounding-box bleeds that overlap an adjacent vector divider rule."""
    x1, y1, x2, y2 = int(box[0]), int(box[1]), int(box[2]), int(box[3])
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    for hx0, hy, hx1, _ in h_lines:
        if min(x2, hx1) - max(x1, hx0) < 0.5 * bw:
            continue
        if y2 - edge_tol <= hy <= y2 and (hy - y1) >= 0.72 * bh:
            y2 = min(y2, max(y1 + 4, int(round(hy - 1.5))))
        elif y1 <= hy <= y1 + edge_tol and (y2 - hy) >= 0.72 * bh:
            y1 = max(y1, min(y2 - 4, int(round(hy + 2.0))))
    for vx, vy0, _, vy1 in v_lines:
        if min(y2, vy1) - max(y1, vy0) < 0.5 * bh:
            continue
        if x2 - edge_tol <= vx <= x2 and (vx - x1) >= 0.72 * bw:
            x2 = min(x2, max(x1 + 4, int(round(vx - 1.5))))
        elif x1 <= vx <= x1 + edge_tol and (x2 - vx) >= 0.72 * bw:
            x1 = max(x1, min(x2 - 4, int(round(vx + 2.0))))
    return (x1, y1, x2, y2)


def safe_expand_box(
    box: list[int] | tuple[int, int, int, int],
    other_boxes: list[tuple[int, int, int, int]],
    h_lines: list[list[float]],
    v_lines: list[list[float]],
    page_wh: tuple[int, int],
    img_gray: np.ndarray | None = None,
    bg_lum: float | None = None,
    *,
    img_rgb: np.ndarray | None = None,
    bg_rgb: tuple[int, int, int] | None = None,
    max_pad_x: int = 18,
    max_pad_y: int = 8,
    border_margin: int = 3,
    neighbor_margin: int = 5,
    halo_px: int = 0,
) -> tuple[int, int, int, int]:
    """Expand a text box safely into adjacent empty background without touching table borders or neighbors."""
    w_img, h_img = page_wh
    x1, y1, x2, y2 = trim_box_to_edge_barriers(box, h_lines, v_lines)
    bh = max(1, y2 - y1)
    bw = max(1, x2 - x1)

    lim_left = min(max_pad_x, x1)
    lim_right = min(max_pad_x, w_img - x2)
    lim_top = min(max_pad_y, y1)
    lim_bottom = min(max_pad_y, h_img - y2)

    # 1. Vector vertical barriers constrain left/right expansion
    for vx, vy0, _, vy1 in v_lines:
        if min(y2, vy1) - max(y1, vy0) < 0.3 * bh:
            continue
        if vx <= x1:
            lim_left = min(lim_left, max(0, int(x1 - vx - border_margin)))
        elif vx >= x2:
            lim_right = min(lim_right, max(0, int(vx - x2 - border_margin)))

    # 2. Vector horizontal barriers constrain top/bottom expansion
    for hx0, hy, hx1, _ in h_lines:
        if min(x2, hx1) - max(x1, hx0) < 0.3 * bw:
            continue
        if hy <= y1:
            lim_top = min(lim_top, max(0, int(y1 - hy - border_margin)))
        elif hy >= y2:
            lim_bottom = min(lim_bottom, max(0, int(hy - y2 - border_margin)))

    # 3. Neighboring spans / other translated items constrain all 4 sides
    for ox1, oy1, ox2, oy2 in other_boxes:
        # Vertical overlap -> constrains horizontal expansion
        if min(y2, oy2) - max(y1, oy1) > 2:
            if ox2 <= x1:
                lim_left = min(lim_left, max(0, x1 - ox2 - neighbor_margin))
            elif ox1 >= x2:
                lim_right = min(lim_right, max(0, ox1 - x2 - neighbor_margin))
        # Horizontal overlap -> constrains vertical expansion
        if min(x2, ox2) - max(x1, ox1) > 2:
            if oy2 <= y1:
                lim_top = min(lim_top, max(0, y1 - oy2 - neighbor_margin))
            elif oy1 >= y2:
                lim_bottom = min(lim_bottom, max(0, oy1 - y2 - neighbor_margin))

    # 4. Pixel-based border/badge/ink check (RGB catches light borders on tinted pills/cards)
    if (img_rgb is not None and bg_rgb is not None) or (img_gray is not None and bg_lum is not None):
        if lim_left > 0:
            lim_left = min(lim_left, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "left", lim_left + border_margin, bg_lum, img_rgb=img_rgb, bg_rgb=bg_rgb, halo_px=halo_px) - border_margin))
        if lim_right > 0:
            lim_right = min(lim_right, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "right", lim_right + border_margin, bg_lum, img_rgb=img_rgb, bg_rgb=bg_rgb, halo_px=halo_px) - border_margin))
        if lim_top > 0:
            lim_top = min(lim_top, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "top", lim_top + border_margin, bg_lum, img_rgb=img_rgb, bg_rgb=bg_rgb, halo_px=halo_px) - border_margin))
        if lim_bottom > 0:
            lim_bottom = min(lim_bottom, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "bottom", lim_bottom + border_margin, bg_lum, img_rgb=img_rgb, bg_rgb=bg_rgb, halo_px=halo_px) - border_margin))

    return (x1 - lim_left, y1 - lim_top, x2 + lim_right, y2 + lim_bottom)


def cell_has_diagonal_divider(
    cell_box: tuple[int, int, int, int],
    diag_lines: list[list[float]],
) -> bool:
    """True when a diagonal table-header divider line spans across `cell_box`."""
    cx1, cy1, cx2, cy2 = cell_box
    cw, ch = max(1, cx2 - cx1), max(1, cy2 - cy1)
    for x0, y0, x1, y1 in diag_lines:
        lx0, lx1 = min(x0, x1), max(x0, x1)
        ly0, ly1 = min(y0, y1), max(y0, y1)
        ov_x = min(cx2 + 5, lx1) - max(cx1 - 5, lx0)
        ov_y = min(cy2 + 5, ly1) - max(cy1 - 5, ly0)
        if ov_x >= 0.45 * cw and ov_y >= 0.45 * ch:
            return True
    return False


def detect_table_cells_around(
    box: tuple[int, int, int, int],
    h_lines: list[list[float]],
    v_lines: list[list[float]],
) -> dict[str, Any]:
    """Return nearest enclosing vector barriers around `box` (tolerant to minor OCR border bleed).

    Also returns `top_seg` and `bottom_seg` and clamps left/right walls to the horizontal rule span
    so open-edge side-by-side tables never grab a vertical border from an adjacent table across a gutter.
    """
    x1, y1, x2, y2 = trim_box_to_edge_barriers(box, h_lines, v_lines, edge_tol=8)
    cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    bh, bw = max(1, y2 - y1), max(1, x2 - x1)
    tol_x = min(6.0, 0.25 * bw)
    tol_y = min(6.0, 0.25 * bh)
    left = max(
        (vx for vx, vy0, _, vy1 in v_lines if vx <= min(cx - 2.0, x1 + tol_x) and min(y2, vy1) - max(y1, vy0) >= 0.35 * bh),
        default=None,
    )
    right = min(
        (vx for vx, vy0, _, vy1 in v_lines if vx >= max(cx + 2.0, x2 - tol_x) and min(y2, vy1) - max(y1, vy0) >= 0.35 * bh),
        default=None,
    )
    top_candidates = [
        seg for seg in h_lines if seg[1] <= min(cy - 2.0, y1 + tol_y) and min(x2, seg[2]) - max(x1, seg[0]) >= 0.35 * bw
    ]
    bottom_candidates = [
        seg for seg in h_lines if seg[1] >= max(cy + 2.0, y2 - tol_y) and min(x2, seg[2]) - max(x1, seg[0]) >= 0.35 * bw
    ]
    top_seg = max(top_candidates, key=lambda s: s[1], default=None)
    bottom_seg = min(bottom_candidates, key=lambda s: s[1], default=None)

    # Ignore vertical walls that belong to another table outside the shared horizontal span of top/bottom rules
    if top_seg is not None and bottom_seg is not None:
        span_left = max(float(top_seg[0]), float(bottom_seg[0]))
        span_right = min(float(top_seg[2]), float(bottom_seg[2]))
        if left is not None and left < span_left - 3.0:
            left = None
        if right is not None and right > span_right + 3.0:
            right = None

    return {
        "left": left,
        "right": right,
        "top": top_seg[1] if top_seg is not None else None,
        "bottom": bottom_seg[1] if bottom_seg is not None else None,
        "top_seg": top_seg,
        "bottom_seg": bottom_seg,
    }
