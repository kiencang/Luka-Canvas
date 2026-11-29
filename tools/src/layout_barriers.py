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


def extract_vector_barriers(page: pymupdf.Page, scale: float) -> tuple[list[list[float]], list[list[float]]]:
    """Extract horizontal and vertical straight rules/borders from PDF drawings in pixel coordinates.

    Returns `(h_lines, v_lines)` where each entry is `[x0, y0, x1, y1]` in pixel space.
    Captures both stroked lines (`l`), thin filled rectangles (table grid lines drawn as thin rects),
    and rectangle borders (`re`).
    """
    h_lines: list[list[float]] = []
    v_lines: list[list[float]] = []
    min_len_px = 18.0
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

    for dr in page.get_drawings():
        r = dr.get("rect")
        if r is None:
            continue
        rw, rh = r.width * scale, r.height * scale
        dtype = dr.get("type") or ""
        # Thin filled or stroked rule rectangle
        if "f" in dtype and rw >= min_len_px and rh <= max_rule_thick_px:
            ym = 0.5 * (r.y0 + r.y1) * scale
            h_lines.append([round(r.x0 * scale, 1), round(ym, 1), round(r.x1 * scale, 1), round(ym, 1)])
            continue
        if "f" in dtype and rh >= min_len_px and rw <= max_rule_thick_px:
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
                _add_seg(p1.x * scale, p1.y * scale, p2.x * scale, p2.y * scale)
            elif op == "re":
                rr = item[1]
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

    return _dedup_lines(h_lines, horizontal=True), _dedup_lines(v_lines, horizontal=False)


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


def _pixel_barrier_limit(
    img_gray: np.ndarray,
    box: tuple[int, int, int, int],
    side: str,
    max_probe: int,
    bg_lum: float,
) -> int:
    """Probe outward on `side` ('left'|'right'|'top'|'bottom') for a sharp edge/border or foreign dark ink."""
    h_img, w_img = img_gray.shape
    x1, y1, x2, y2 = box
    bh, bw = max(1, y2 - y1), max(1, x2 - x1)
    # Trim 15% from perpendicular ends to avoid hitting corner artifacts while still catching cell walls
    my = max(1, int(bh * 0.12))
    mx = max(1, int(bw * 0.12))
    ya, yb = min(y2 - 1, y1 + my), max(y1 + 1, y2 - my)
    xa, xb = min(x2 - 1, x1 + mx), max(x1 + 1, x2 - mx)
    diff_thresh = 28.0

    for step in range(1, max_probe + 1):
        if side == "left":
            x = x1 - step
            if x < 0:
                return step - 1
            strip = img_gray[ya:yb, x]
        elif side == "right":
            x = x2 + step - 1
            if x >= w_img:
                return step - 1
            strip = img_gray[ya:yb, x]
        elif side == "top":
            y = y1 - step
            if y < 0:
                return step - 1
            strip = img_gray[y, xa:xb]
        else:
            y = y2 + step - 1
            if y >= h_img:
                return step - 1
            strip = img_gray[y, xa:xb]

        if strip.size == 0:
            return step - 1
        # Hit a border/edge or color transition (e.g. badge edge or table grid line)
        changed = np.abs(strip.astype(np.float32) - bg_lum) > diff_thresh
        if float(np.mean(changed)) >= 0.35 or int(np.sum(changed)) >= 6:
            return max(0, step - 1)
    return max_probe


def safe_expand_box(
    box: list[int] | tuple[int, int, int, int],
    other_boxes: list[tuple[int, int, int, int]],
    h_lines: list[list[float]],
    v_lines: list[list[float]],
    page_wh: tuple[int, int],
    img_gray: np.ndarray | None = None,
    bg_lum: float | None = None,
    *,
    max_pad_x: int = 18,
    max_pad_y: int = 8,
    border_margin: int = 3,
    neighbor_margin: int = 5,
) -> tuple[int, int, int, int]:
    """Expand a text box safely into adjacent empty background without touching table borders or neighbors."""
    w_img, h_img = page_wh
    x1, y1, x2, y2 = int(box[0]), int(box[1]), int(box[2]), int(box[3])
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

    # 4. Pixel-based border/badge/ink check (catches rounded badge edges, scanned borders, icons)
    if img_gray is not None and bg_lum is not None:
        if lim_left > 0:
            lim_left = min(lim_left, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "left", lim_left + border_margin, bg_lum) - border_margin))
        if lim_right > 0:
            lim_right = min(lim_right, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "right", lim_right + border_margin, bg_lum) - border_margin))
        if lim_top > 0:
            lim_top = min(lim_top, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "top", lim_top + border_margin, bg_lum) - border_margin))
        if lim_bottom > 0:
            lim_bottom = min(lim_bottom, max(0, _pixel_barrier_limit(img_gray, (x1, y1, x2, y2), "bottom", lim_bottom + border_margin, bg_lum) - border_margin))

    return (x1 - lim_left, y1 - lim_top, x2 + lim_right, y2 + lim_bottom)


def detect_table_cells_around(
    box: tuple[int, int, int, int],
    h_lines: list[list[float]],
    v_lines: list[list[float]],
) -> dict[str, Any]:
    """Return nearest enclosing vector barriers around `box` (tolerant to 4 px OCR border bleed)."""
    x1, y1, x2, y2 = box
    cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    bh, bw = max(1, y2 - y1), max(1, x2 - x1)
    tol = 4.0
    left = max(
        (vx for vx, vy0, _, vy1 in v_lines if vx <= min(cx - 2.0, x1 + tol) and min(y2, vy1) - max(y1, vy0) >= 0.35 * bh),
        default=None,
    )
    right = min(
        (vx for vx, vy0, _, vy1 in v_lines if vx >= max(cx + 2.0, x2 - tol) and min(y2, vy1) - max(y1, vy0) >= 0.35 * bh),
        default=None,
    )
    top = max(
        (hy for hx0, hy, hx1, _ in h_lines if hy <= min(cy - 2.0, y1 + tol) and min(x2, hx1) - max(x1, hx0) >= 0.35 * bw),
        default=None,
    )
    bottom = min(
        (hy for hx0, hy, hx1, _ in h_lines if hy >= max(cy + 2.0, y2 - tol) and min(x2, hx1) - max(x1, hx0) >= 0.35 * bw),
        default=None,
    )
    return {"left": left, "right": right, "top": top, "bottom": bottom}
