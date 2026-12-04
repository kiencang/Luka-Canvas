"""Erase text on a textured background (scan grain, stipple, fine dot screens) without flattening it.

A solid or gradient fill over a whole label box is right on clean digital paper, but on a scanned page it leaves a
smooth patch that stands out from the grain, on a stipple field it wipes out every dot of the box, and any chart
curve crossing the box is cut. Here only the letters go: glyph-sized ink blobs of the text colour, each refilled
with a clean patch of the background shifted from right beside it, so dots and grain continue through.
"""

from __future__ import annotations

import numpy as np

from diagonal_labels import _components, _grow

RING = 14  # px of background sampled around the box to judge its texture
MIN_GRAIN = 3.0  # 75th percentile of |pixel - local 5x5 median| on paper: scan grain, not clean digital paper
SPECK_MAX_PX = 16
CLEAN_PAPER = 250  # paper this white is a digital page or a cleaned scan: no grain to keep
MAX_MISSED = 0.35  # more of the ink inside the spans than this left unclaimed as letters: give up, fill instead  # a speck (stipple dot, scan dirt) is at most this many pixels; a glyph stroke is larger


def _median5(gray: np.ndarray) -> np.ndarray:
    p = np.pad(gray, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(p, (5, 5))
    return np.median(win.reshape(*gray.shape, 25), axis=2)


def _sizes(labels: np.ndarray) -> np.ndarray:
    return np.bincount(labels.ravel())


def _long_runs(mask: np.ndarray, length: int) -> np.ndarray:
    """Pixels of `mask` in a horizontal or vertical run of at least `length`: straight drawing lines (extension and
    dimension lines, axes, frame rules), longer than any letter stroke."""
    out = np.zeros_like(mask)
    for m, o in ((mask, out), (mask.T, out.T)):  # out.T is a view: writing it marks the vertical runs
        for r in np.flatnonzero(m.sum(axis=1) >= length):
            d = np.diff(np.r_[0, m[r].astype(np.int8), 0])
            for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True):
                if b - a >= length:
                    o[r, a:b] = True
    return out


def _off_straight_line(cy: np.ndarray, cx: np.ndarray, inn: np.ndarray, near: np.ndarray) -> np.ndarray | None:
    """For a blob running out of the label (pixel rows `cy`, columns `cx`, `inn` = inside the spans): the pixels
    inside the spans that are not on the straight line its outside part draws just outside the spans (`near`), or
    None when that part is not one straight line (a curve, hatching) or nothing lies off it."""
    oy, ox = cy[~inn & near].astype(np.float32), cx[~inn & near].astype(np.float32)
    if len(oy) < 12 or inn.sum() < 12:
        return None
    my, mx = oy.mean(), ox.mean()
    cov = np.cov(np.stack([ox - mx, oy - my]))
    vals, vecs = np.linalg.eigh(cov)
    nx, ny = vecs[:, 0]  # normal of the line: the direction of least spread
    if vals[1] < 25 * max(vals[0], 0.25):
        return None  # not elongated: a blob, not a line
    d_out = np.abs((ox - mx) * nx + (oy - my) * ny)
    half = float(np.percentile(d_out, 90))
    if half > 3.5:
        return None  # a thick or bent stroke: no clean line to keep
    d_in = np.abs((cx[inn] - mx) * nx + (cy[inn] - my) * ny)
    sel = np.flatnonzero(inn)[d_in > half + 1.5]
    return sel if len(sel) >= 4 else None


def textured_background(
    orig: np.ndarray, box: tuple[int, int, int, int], bg_rgb: tuple[int, int, int], fg_rgb: tuple[int, int, int]
) -> bool:
    """True when the paper around `box` carries scan grain (a stipple field on a scan counts too) that a flat fill
    would erase; clean digital paper (rendered vector pages) has none."""
    h, w = orig.shape[:2]
    x1, y1, x2, y2 = box
    rx1, ry1, rx2, ry2 = max(0, x1 - RING), max(0, y1 - RING), min(w, x2 + RING), min(h, y2 + RING)
    if rx2 - rx1 < 8 or ry2 - ry1 < 8:
        return False
    gray = orig[ry1:ry2, rx1:rx2].astype(np.float32).mean(axis=2)
    ring = np.ones(gray.shape, dtype=bool)
    ring[y1 - ry1:y2 - ry1, x1 - rx1:x2 - rx1] = False
    bg, fg = float(np.mean(bg_rgb)), float(np.mean(fg_rgb))
    if bg - fg < 40 or ring.sum() < 200:
        return False  # light text on dark, or no contrast: leave it to the fill modes
    if bg >= CLEAN_PAPER:
        return False  # white paper: a digital page (compression ringing is no grain)
    ink = gray < (bg + fg) / 2
    paper = ring & ~_grow(ink, 2)
    if paper.sum() < 150:
        return False
    hf = np.abs(gray - _median5(gray))
    return float(np.percentile(hf[paper], 75)) >= MIN_GRAIN


def erase_glyphs_textured(
    arr: np.ndarray,
    orig: np.ndarray,
    box: tuple[int, int, int, int],
    bg_rgb: tuple[int, int, int],
    fg_rgb: tuple[int, int, int],
    glyph_px: int,
    src_boxes: list[list[int]] | None = None,
    colour_ink: bool = False,
) -> bool:
    """Paint out the letters inside `box` in place, refilling each from a clean neighbouring patch.

    Letters are ink blobs of the text colour bigger than a speck lying mostly inside the item's source spans (the box
    when none are given); a blob longer than ~1.6 glyph sizes that runs well out of them is a chart stroke and stays.
    `colour_ink` is for a drawing on clean paper: only pixels on the text-colour-to-paper axis are ink (coloured CAD
    lines stay), and straight drawing lines running through the label (longer than any letter) are set apart first
    and stay, so letters touching them are still found. Returns False (nothing changed) when no letter blob is found, or most of the ink inside
    the spans is not, so the caller can fall back to a fill. With `colour_ink` every blob lying wholly inside the box
    goes too (a letter the OCR span missed, a tall bracket), as a fill would: only lines running on out of it stay.
    """
    h, w = orig.shape[:2]
    x1, y1, x2, y2 = box
    pad = max(8, 2 * glyph_px)
    cx1, cy1, cx2, cy2 = max(0, x1 - pad), max(0, y1 - pad), min(w, x2 + pad), min(h, y2 + pad)
    region = orig[cy1:cy2, cx1:cx2]
    gray = region.astype(np.float32).mean(axis=2)
    bg, fg = float(np.mean(bg_rgb)), float(np.mean(fg_rgb))
    if bg - fg < 40:
        return False  # light text on a dark ground (or no contrast): left to the fill modes
    # scanned strokes are blurred: half the contrast cuts thin parts of a letter off into speck-sized bits that
    # would stay behind as grey fragments; 40 % of the way to the ink keeps each letter whole
    # on clean drawing paper there is no grain to confuse: a lower threshold keeps small, thin type in one piece
    ink = gray < bg - (0.25 if colour_ink else 0.4) * (bg - fg)
    if colour_ink:  # off the text-colour-to-paper axis: a coloured drawing line, not ink of the text
        f, b = np.array(fg_rgb, dtype=np.float32), np.array(bg_rgb, dtype=np.float32)
        axis = (b - f) / max(1.0, float(np.linalg.norm(b - f)))
        rel = region.astype(np.float32) - f
        on_axis = np.linalg.norm(rel - (rel @ axis)[..., None] * axis, axis=2) <= 40.0
        ink &= on_axis
    else:
        on_axis = np.ones_like(ink)
    inside = np.zeros(gray.shape, dtype=bool)
    boxes = src_boxes or [list(box)]
    for bx1, by1, bx2, by2 in boxes:
        inside[max(0, by1 - 2 - cy1):max(0, by2 + 2 - cy1), max(0, bx1 - 2 - cx1):max(0, bx2 + 2 - cx1)] = True
    # OCR splits a line at a drawing line crossing it, and the letter under the line falls in the gap: close gaps
    # under a glyph wide between spans of one line
    for a in boxes:
        for b in boxes:
            gap = b[0] - a[2]
            oy1, oy2 = max(a[1], b[1]), min(a[3], b[3])
            if 0 < gap <= glyph_px and oy2 - oy1 > 0.5 * min(a[3] - a[1], b[3] - b[1]):
                inside[max(0, oy1 - cy1):max(0, oy2 - cy1), max(0, a[2] - cx1):max(0, b[0] - cx1)] = True
    # straight drawing lines (on a drawing only): long runs that also reach out of the text. On a scan, bold
    # letters fused along a baseline or into a fraction bar make such runs too, and curves there are kept anyway
    lines = _long_runs(ink, max(16, int(1.3 * glyph_px))) if colour_ink else np.zeros_like(ink)
    if lines.any():
        ll, nl = _components(lines)
        reach = np.unique(ll[lines & ~_grow(inside, 2)])
        lines = np.isin(ll, reach[reach > 0])
    labels, n = _components(ink & ~lines)
    if n <= 1:
        return False
    sizes = _sizes(labels)
    strokes = ink & (sizes[labels] > SPECK_MAX_PX) | lines
    limit = 1.6 * max(8, glyph_px)
    erase = np.zeros_like(ink)
    ys, xs = np.nonzero(labels)
    ids = labels[ys, xs]
    order = np.argsort(ids, kind="stable")
    ids, ys, xs = ids[order], ys[order], xs[order]
    bounds = np.flatnonzero(np.diff(ids)) + 1
    comps = list(zip(np.split(ys, bounds), np.split(xs, bounds), ids[np.r_[0, bounds]], strict=True))
    exts = {lab: max(cy.max() - cy.min(), cx.max() - cx.min()) + 1 for cy, cx, lab in comps}
    # dots: blobs bigger than a speck but a fraction of the type size (stipple dots); they tell a stipple field,
    # where a blob somewhat bigger (two dots run together) is a dot too. Lowercase letters and the bits of a broken
    # bracket are bigger, and a fine screen of specks beside a hyphen does not make it a dot
    dot_ids = np.zeros(len(sizes), dtype=bool)
    if not colour_ink:  # clean drawing paper has no stipple: there every bit inside the spans is text
        dot_ids[[lab for lab, e in exts.items() if e < 0.25 * glyph_px and sizes[lab] > SPECK_MAX_PX]] = True
    dots = (labels > 0) & dot_ids[labels]
    small = (labels > 0) & (sizes[labels] <= SPECK_MAX_PX) | dots  # everything a stipple field or dot screen is made of
    # dot density of the surroundings (none on a drawing: small text and hatching nearby are no stipple)
    bg_small = float(small[~inside].mean()) if (~inside).any() and not colour_ink else 0.0
    close = _grow(inside, max(6, glyph_px // 2))  # where a line entering the text is judged
    if colour_ink:
        # blobs lying wholly inside the box go as a fill would take them (a letter the OCR span missed, a tall
        # bracket), judged on 8-connected groups: a thin diagonal leader breaks into 4-connected stair steps, and a
        # group touching a drawing line is the rest of that line (a leader bending off it)
        g8, n8 = _components(ink & ~lines, diagonal=True)
        gy, gx = np.nonzero(g8)
        gid = g8[gy, gx]
        lo_y, hi_y = np.full(n8, h), np.full(n8, -1)
        lo_x, hi_x = np.full(n8, w), np.full(n8, -1)
        np.minimum.at(lo_y, gid, gy + cy1)
        np.maximum.at(hi_y, gid, gy + cy1)
        np.minimum.at(lo_x, gid, gx + cx1)
        np.maximum.at(hi_x, gid, gx + cx1)
        boxed = (lo_y >= y1 - 2) & (hi_y < y2 + 2) & (lo_x >= x1 - 2) & (hi_x < x2 + 2)
        boxed[np.unique(g8[_grow(lines, 1) & (g8 > 0)])] = False
        boxed[0] = False
    for cy, cx, lab in comps:
        if colour_ink and boxed[g8[cy[0], cx[0]]]:
            erase[cy, cx] = True
            continue
        if sizes[lab] <= SPECK_MAX_PX:
            # a speck of the background, unless a bit of a thin symbol (x, comma, dot) of the text on plain paper
            r = max(4, glyph_px // 2)
            ny1, ny2, nx1, nx2 = max(0, cy.min() - r), cy.max() + r + 1, max(0, cx.min() - r), cx.max() + r + 1
            out_w = ~inside[ny1:ny2, nx1:nx2]  # the background beside the text tells a dot field from plain paper
            bgd = (small[ny1:ny2, nx1:nx2][out_w].mean() if out_w.mean() >= 0.4 and not colour_ink else bg_small)
            if (sizes[lab] < 4 and not colour_ink) or inside[cy, cx].mean() < 0.9 or bgd > 0.01:
                continue
            erase[cy, cx] = True
            continue
        ext = exts[lab]
        if ext < 0.4 * glyph_px:
            # small: a stipple dot, unless it sits alone on plain paper (a hyphen, a full stop)
            r = max(4, glyph_px // 2)
            ny1, ny2, nx1, nx2 = max(0, cy.min() - r), cy.max() + r + 1, max(0, cx.min() - r), cx.max() + r + 1
            if dots[ny1:ny2, nx1:nx2].mean() - dots[cy, cx].sum() / ((ny2 - ny1) * (nx2 - nx1)) > 0.03:
                continue
        inn = inside[cy, cx]
        share = inn.mean()
        if ext > limit and share < 0.9:
            # a chart curve, rule, leader or hatching running out of the text stays (scanned letters fused into one
            # long word blob lie wholly inside the spans and go). Letters touching a straight line still go: the
            # line is fitted through the part outside the spans and only the pixels off it inside the spans are
            # taken
            off = _off_straight_line(cy, cx, inn, close[cy, cx])
            if off is not None:
                erase[cy[off], cx[off]] = True
            continue
        if share < 0.5:
            continue  # a neighbour poking into the box
        erase[cy, cx] = True
    if not erase.any():
        return False
    in_ink = strokes & inside & ~lines
    if (in_ink & ~erase).sum() > MAX_MISSED * in_ink.sum():
        return False  # the letters were not found apart from the drawing: a fill at least removes them
    # the letters' anti-aliased / scanned rims are lighter than the ink threshold: take every darker-than-paper
    # pixel close to a letter too, or grey outlines of the old words stay behind
    # (only rims connected to the letter: halftone dots or a dotted rule beside it stay)
    rim = (gray < bg - 0.12 * (bg - fg)) & on_axis & _grow(erase, 4) | erase
    rl, _ = _components(rim)
    hole = _grow(erase, 1) | np.isin(rl, np.unique(rl[erase]))
    hole = _grow(hole, 1)
    own = np.zeros_like(hole)  # never touch the page beyond the label's own box
    own[max(0, y1 - 3 - cy1):y2 + 3 - cy1, max(0, x1 - 3 - cx1):x2 + 3 - cx1] = True
    hole &= own & ~lines
    if colour_ink:  # the growth around the letters must not eat a coloured line touching them
        hole &= on_axis | (gray >= bg - 0.12 * (bg - fg))
    drawn = strokes | (~on_axis & (gray < bg - 0.12 * (bg - fg)))  # letters, strokes, coloured lines
    blocked = _grow(hole | drawn, 1)  # never copied in
    holes, nh = _components(hole)
    out = arr[cy1:cy2, cx1:cx2]
    hh, ww = gray.shape
    steps = list(range(4, 3 * max(8, glyph_px) + 1, 3))
    dirs = [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)]
    hy, hx = np.nonzero(holes)
    # a long label merges into one big hole that no shifted patch clears: refill it in glyph-sized tiles
    tile = max(8, glyph_px)
    key = holes[hy, hx].astype(np.int64) * 1_000_000 + (hy // tile) * 1000 + hx // tile
    order = np.argsort(key, kind="stable")
    key, hy, hx = key[order], hy[order], hx[order]
    hb = np.flatnonzero(np.diff(key)) + 1
    light = ~_grow(gray < bg - 0.12 * (bg - fg), 2)  # clean paper: no ink, rims or halftone tints
    rng = np.random.default_rng(int(hole.sum()))
    for py, px in zip(np.split(hy, hb), np.split(hx, hb), strict=True):
        # the background tone right around this piece (clean paper, a stipple field, a halftone tint): a patch of a
        # different tone copied in would draw the old letter's shape in that tone
        r = tile
        wy1, wy2 = max(0, py.min() - r), min(hh, py.max() + r + 1)
        wx1, wx2 = max(0, px.min() - r), min(ww, px.max() + r + 1)
        free = ~(hole | drawn)[wy1:wy2, wx1:wx2]
        piece = np.zeros_like(free)
        piece[py - wy1, px - wx1] = True
        # judged as close to the piece as there is enough background: a wide window takes in the white paper
        # beyond a tinted table cell
        for rr in (3, 6, 10, r):
            around = free & _grow(piece, rr)
            if around.sum() >= 30:
                break
        pool = region[wy1:wy2, wx1:wx2][around] if around.sum() >= 30 else np.array([bg_rgb])
        tone = float(gray[wy1:wy2, wx1:wx2][around].mean()) if around.sum() >= 30 else bg
        tol = max(6.0, 0.06 * (bg - fg))
        # no more ink in the patch than the background here holds (stipple dots, yes; bits of letters on white, no)
        # (over the wider window: a ring hugging the letter misses the dots of a stipple field)
        max_ink = 1.5 * float(ink[wy1:wy2, wx1:wx2][free].mean()) + 0.01 if free.sum() >= 30 else 0.01
        done = False
        for s in steps:
            for dx, dy in dirs:
                sy, sx = py + dy * s, px + dx * s
                if sy.min() < 0 or sx.min() < 0 or sy.max() >= hh or sx.max() >= ww:
                    continue
                if (blocked[sy, sx].any() or abs(float(gray[sy, sx].mean()) - tone) > tol
                        or ink[sy, sx].mean() > max_ink):
                    continue
                out[py, px] = region[sy, sx]
                done = True
                break
            if done:
                break
        if not done:  # no clean patch nearby: paper of this tone sampled close by (not the white beyond a cell)
            r = 3 * tile
            wy1, wy2 = max(0, py.min() - r), min(hh, py.max() + r + 1)
            wx1, wx2 = max(0, px.min() - r), min(ww, px.max() + r + 1)
            g = gray[wy1:wy2, wx1:wx2]
            ok = light[wy1:wy2, wx1:wx2] & ~blocked[wy1:wy2, wx1:wx2] & (np.abs(g - tone) <= tol)
            near = region[wy1:wy2, wx1:wx2][ok]
            if len(near) >= 50:
                out[py, px] = near[rng.integers(0, len(near), len(py))]
            else:
                out[py, px] = np.median(pool, axis=0).astype(np.uint8)
    return True
