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
) -> bool:
    """Paint out the letters inside `box` in place, refilling each from a clean neighbouring patch.

    Letters are ink blobs of the text colour bigger than a speck lying mostly inside the item's source spans (the box
    when none are given); a blob longer than ~1.6 glyph sizes that runs well out of them is a chart stroke and stays.
    Returns False (nothing changed) when no letter blob is found, so the caller can fall back to a fill.
    """
    h, w = orig.shape[:2]
    x1, y1, x2, y2 = box
    pad = max(8, 2 * glyph_px)
    cx1, cy1, cx2, cy2 = max(0, x1 - pad), max(0, y1 - pad), min(w, x2 + pad), min(h, y2 + pad)
    region = orig[cy1:cy2, cx1:cx2]
    gray = region.astype(np.float32).mean(axis=2)
    bg, fg = float(np.mean(bg_rgb)), float(np.mean(fg_rgb))
    # scanned strokes are blurred: half the contrast cuts thin parts of a letter off into speck-sized bits that
    # would stay behind as grey fragments; 40 % of the way to the ink keeps each letter whole
    ink = gray < bg - 0.4 * (bg - fg)
    inside = np.zeros(gray.shape, dtype=bool)
    for bx1, by1, bx2, by2 in src_boxes or [list(box)]:
        inside[max(0, by1 - 2 - cy1):max(0, by2 + 2 - cy1), max(0, bx1 - 2 - cx1):max(0, bx2 + 2 - cx1)] = True
    ink_lab, n = _components(ink)
    if n <= 1:
        return False
    labels = ink_lab
    sizes = _sizes(labels)
    strokes = ink & (sizes[labels] > SPECK_MAX_PX)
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
    dot_ids[[lab for lab, e in exts.items() if e < 0.25 * glyph_px and sizes[lab] > SPECK_MAX_PX]] = True
    dots = ink & dot_ids[labels]
    small = ink & (sizes[labels] <= SPECK_MAX_PX) | dots  # everything a stipple field or dot screen is made of
    for cy, cx, lab in comps:
        if sizes[lab] <= SPECK_MAX_PX:
            # a speck of the background, unless a bit of a thin symbol (x, comma, dot) of the text on plain paper
            r = max(4, glyph_px // 2)
            ny1, ny2, nx1, nx2 = max(0, cy.min() - r), cy.max() + r + 1, max(0, cx.min() - r), cx.max() + r + 1
            if (sizes[lab] < 4 or inside[cy, cx].mean() < 0.9
                    or small[ny1:ny2, nx1:nx2].sum() - len(cy) > 0.01 * (ny2 - ny1) * (nx2 - nx1)):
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
        share = inside[cy, cx].mean()
        if share < 0.5:
            continue  # a neighbour poking into the box
        if ext > limit and share < 0.9:
            continue  # a chart curve, rule or hatching running out of the text: stays (scanned letters fused
            # into one long word blob lie wholly inside the spans and go)
        erase[cy, cx] = True
    if not erase.any():
        return False
    in_ink = strokes & inside
    if (in_ink & ~erase).sum() > MAX_MISSED * in_ink.sum():
        return False  # the letters were not found apart from the drawing: a fill at least removes them
    # the letters' anti-aliased / scanned rims are lighter than the ink threshold: take every darker-than-paper
    # pixel close to a letter too, or grey outlines of the old words stay behind
    # (only rims connected to the letter: halftone dots or a dotted rule beside it stay)
    rim = (gray < bg - 0.12 * (bg - fg)) & _grow(erase, 4) | erase
    rl, _ = _components(rim)
    hole = _grow(erase, 1) | np.isin(rl, np.unique(rl[erase]))
    hole = _grow(hole, 1)
    own = np.zeros_like(hole)  # never touch the page beyond the label's own box
    own[max(0, y1 - 3 - cy1):y2 + 3 - cy1, max(0, x1 - 3 - cx1):x2 + 3 - cx1] = True
    hole &= own
    blocked = hole | strokes  # never copy letters or strokes in
    blocked = _grow(blocked, 1)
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
        around = ~(hole | strokes)[wy1:wy2, wx1:wx2]
        tone = float(gray[wy1:wy2, wx1:wx2][around].mean()) if around.sum() >= 30 else bg
        tol = max(6.0, 0.06 * (bg - fg))
        done = False
        for s in steps:
            for dx, dy in dirs:
                sy, sx = py + dy * s, px + dx * s
                if sy.min() < 0 or sx.min() < 0 or sy.max() >= hh or sx.max() >= ww:
                    continue
                if blocked[sy, sx].any() or abs(float(gray[sy, sx].mean()) - tone) > tol:
                    continue
                out[py, px] = region[sy, sx]
                done = True
                break
            if done:
                break
        if not done:  # no clean patch nearby: scan paper sampled close by
            r = 3 * tile
            wy1, wy2 = max(0, py.min() - r), min(hh, py.max() + r + 1)
            wx1, wx2 = max(0, px.min() - r), min(ww, px.max() + r + 1)
            near = region[wy1:wy2, wx1:wx2][light[wy1:wy2, wx1:wx2] & ~blocked[wy1:wy2, wx1:wx2]]
            out[py, px] = near[rng.integers(0, len(near), len(py))] if len(near) >= 50 else bg_rgb
    return True
