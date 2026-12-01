"""Page-consistent typography estimation (em-size, boldness, color) for OCR spans of scanned pages.

Each OCR span is measured per word on the page pixels, then normalized against the whole page:

* **Size**: true ink height of each word (blank rows and table rules trimmed off the loose OCR box)
  divided by its glyph-class height ratio; the span takes the char-weighted median of its words and
  is finally snapped onto page-level size clusters, so one typographic level renders at one size.
* **Bold**: mean stroke width measured as ``2 * ink area / ink perimeter`` on anti-aliased coverage
  (independent of word shape, unlike a dark-pixel ratio), normalized by em-size and compared to the
  page's regular-weight baseline.
* **Color**: median of stroke-core pixels only, so thin anti-aliased edges do not wash dark text grey.
"""

from __future__ import annotations

from typing import Any

import numpy as np

# Ink height / em-size ratios of Arial/Helvetica/NotoSans-like glyph classes.
_ASC_CHARS = set("bdfhiklt!?%&#@/\\$")
_DESC_CHARS = set("gjpqy")
_TALL_CHARS = set("()[]{}|")  # span ascender..descender like 'g' + 'H'

# Measured stroke width carries a roughly constant blur/ink-spread bias (pixels at 250 DPI) that would
# otherwise make small text look heavier than large text of the same weight.
STROKE_BIAS_PX = 0.5
DEFAULT_REGULAR_RATIO = 0.076
REGULAR_RATIO_MIN = 0.055
REGULAR_RATIO_MAX = 0.088
BOLD_FACTOR = 1.2
SIZE_CLUSTER_TOL = 0.10


def glyph_height_ratio(text: str) -> float:
    """Return the expected ink-height / em-size ratio for a word's glyph classes."""
    t = text.strip()
    if not t:
        return 0.96
    has_tall = any(ch in _TALL_CHARS for ch in t)
    has_asc = has_tall or any(ch.isupper() or ch.isdigit() or ch in _ASC_CHARS for ch in t)
    has_desc = has_tall or any(ch in _DESC_CHARS for ch in t)
    if has_asc and has_desc:
        return 0.95
    if has_asc:
        return 0.74
    if has_desc:
        return 0.76
    return 0.56


def _bg_fg_levels(gray: np.ndarray, box: tuple[int, int, int, int]) -> tuple[float, float] | None:
    """Return (background, foreground) luminance around/inside `box`, or None for blank/low-contrast boxes."""
    h_img, w_img = gray.shape
    x1, y1, x2, y2 = box
    rx1, ry1, rx2, ry2 = max(0, x1 - 4), max(0, y1 - 4), min(w_img, x2 + 4), min(h_img, y2 + 4)
    ring_parts = []
    if y1 > ry1:
        ring_parts.append(gray[ry1:y1, rx1:rx2].ravel())
    if ry2 > y2:
        ring_parts.append(gray[y2:ry2, rx1:rx2].ravel())
    if x1 > rx1:
        ring_parts.append(gray[y1:y2, rx1:x1].ravel())
    if rx2 > x2:
        ring_parts.append(gray[y1:y2, x2:rx2].ravel())
    bg = float(np.median(np.concatenate(ring_parts))) if ring_parts else 255.0
    patch = gray[y1:y2, x1:x2]
    if patch.size == 0:
        return None
    fg = float(np.percentile(patch, 3 if bg >= 128.0 else 97))
    if abs(bg - fg) < 40.0:
        return None
    return bg, fg


def _coverage(gray_patch: np.ndarray, bg: float, fg: float) -> np.ndarray:
    return np.clip((bg - gray_patch) / (bg - fg), 0.0, 1.0)


def _main_ink_band(
    row_ink: np.ndarray, box_rows: tuple[int, int], max_gap: int, min_ink: float = 0.5
) -> tuple[int, int] | None:
    """Return (first, last) row of the heaviest ink band touching the OCR box rows.

    Bands are runs of inked rows; runs separated by at most `max_gap` blank rows (i-dots, accents)
    are merged, while farther runs (neighboring text lines, leader lines) stay separate.
    """
    rows = np.nonzero(row_ink > min_ink)[0]
    if rows.size == 0:
        return None
    bands: list[list[int]] = [[int(rows[0]), int(rows[0])]]
    for r in rows[1:]:
        if r - bands[-1][1] - 1 <= max_gap:
            bands[-1][1] = int(r)
        else:
            bands.append([int(r), int(r)])
    lo, hi = box_rows
    best: tuple[int, int] | None = None
    best_mass = -1.0
    for b0, b1 in bands:
        if b1 < lo or b0 >= hi:
            continue
        mass = float(row_ink[b0 : b1 + 1].sum())
        if mass > best_mass:
            best_mass = mass
            best = (b0, b1)
    return best


def measure_word(gray: np.ndarray, box: list[int] | tuple[int, ...], text: str) -> dict[str, float] | None:
    """Measure one OCR word: em-size from trimmed ink height, and mean stroke width in pixels."""
    h_img, w_img = gray.shape
    x1 = max(0, min(w_img - 1, int(box[0])))
    y1 = max(0, min(h_img - 1, int(box[1])))
    x2 = max(x1 + 1, min(w_img, int(box[2])))
    y2 = max(y1 + 1, min(h_img, int(box[3])))
    levels = _bg_fg_levels(gray, (x1, y1, x2, y2))
    if levels is None:
        return None
    bg, fg = levels

    # Tesseract often trims i-dots and accents off word boxes and sometimes stretches a box over a
    # neighboring line, so look in a padded window and keep only the main ink band of the word.
    bh = y2 - y1
    pad = max(2, int(round(0.3 * bh)))
    py1, py2 = max(0, y1 - pad), min(h_img, y2 + pad)
    if x2 - x1 < 3 or py2 - py1 < 3:
        return None
    cov = _coverage(gray[py1:py2, x1:x2], bg, fg)
    # Drop table rules / underlines: rows inked across the word AND past both of its ends (dense bold
    # glyph rows stay inside the tight word box). Faint anti-aliased hairlines count too, hence a
    # coverage > 0.2 test rather than summed ink.
    ex1, ex2 = max(0, x1 - 3), min(w_img, x2 + 3)
    inked_ext = _coverage(gray[py1:py2, ex1:ex2], bg, fg) > 0.2
    rule_rows = inked_ext.mean(axis=1) > 0.9
    # ...and vertical table rules / leader lines crossing the whole padded window (taller than any glyph)
    rule_cols = (cov > 0.2).mean(axis=0) > 0.85
    if rule_rows.any() or rule_cols.any():
        cov = cov.copy()
        cov[rule_rows] = 0.0
        cov[:, rule_cols] = 0.0
        if rule_rows.any():
            # include anti-aliased neighbors of the rule rows
            rws = np.nonzero(rule_rows)[0]
            cov[np.clip(np.concatenate([rws - 1, rws + 1]), 0, cov.shape[0] - 1)] = 0.0
        if rule_cols.any():
            # include anti-aliased neighbors of the rule columns
            cols = np.nonzero(rule_cols)[0]
            cov[:, np.clip(np.concatenate([cols - 1, cols + 1]), 0, cov.shape[1] - 1)] = 0.0
    row_ink = cov.sum(axis=1)
    band = _main_ink_band(
        row_ink,
        box_rows=(y1 - py1, y2 - py1),
        max_gap=max(2, int(round(0.13 * bh))),
        min_ink=max(0.5, 0.015 * (x2 - x1)),
    )
    if band is None:
        return None
    b0, b1 = band
    ink_h = float(b1 - b0 + 1)
    cov = cov[b0 : b1 + 1]

    area = float(cov.sum())
    if area < 4.0 or cov.shape[0] < 3:
        return None
    gy, gx = np.gradient(cov)
    perimeter = float(np.hypot(gx, gy).sum())
    if perimeter < 1.0:
        return None
    stroke = 2.0 * area / perimeter
    em = ink_h / glyph_height_ratio(text)
    return {"em": em, "stroke": stroke, "weight": float(max(1, len(text.strip())))}


def _weighted_median(values: list[float], weights: list[float]) -> float:
    order = np.argsort(values)
    v = np.asarray(values, dtype=float)[order]
    w = np.asarray(weights, dtype=float)[order]
    cum = np.cumsum(w)
    return float(v[int(np.searchsorted(cum, 0.5 * cum[-1]))])


def _density_mode(values: list[float], weights: list[float], rel_tol: float) -> float:
    """Weighted median of the densest neighborhood (values within `rel_tol` of each other)."""
    v = np.asarray(values, dtype=float)
    w = np.asarray(weights, dtype=float)
    dens = [float(w[np.abs(v - x) <= rel_tol * max(x, 1e-6)].sum()) for x in v]
    peak = v[int(np.argmax(dens))]
    near = np.abs(v - peak) <= rel_tol * max(peak, 1e-6)
    return _weighted_median(v[near].tolist(), w[near].tolist())


def _span_color(img_rgb: np.ndarray, gray: np.ndarray, box: list[int]) -> str:
    """Median color of stroke-core pixels (coverage >= 0.75), snapping near-black/near-white."""
    h_img, w_img = gray.shape
    x1 = max(0, min(w_img - 1, int(box[0])))
    y1 = max(0, min(h_img - 1, int(box[1])))
    x2 = max(x1 + 1, min(w_img, int(box[2])))
    y2 = max(y1 + 1, min(h_img, int(box[3])))
    levels = _bg_fg_levels(gray, (x1, y1, x2, y2))
    if levels is None:
        bg = float(np.median(gray[y1:y2, x1:x2]))
        return "#111111" if bg >= 128.0 else "#FFFFFF"
    bg, fg = levels
    cov = _coverage(gray[y1:y2, x1:x2], bg, fg)
    core = img_rgb[y1:y2, x1:x2][cov >= 0.75]
    if core.size == 0:
        return "#111111" if bg >= 128.0 else "#FFFFFF"
    r, g, b = (int(round(v)) for v in np.median(core.reshape(-1, 3), axis=0))
    if bg >= 128.0 and max(r, g, b) < 70 and max(r, g, b) - min(r, g, b) < 24:
        r, g, b = 17, 17, 17
    elif bg < 128.0 and min(r, g, b) > 205:
        r, g, b = 255, 255, 255
    return f"#{r:02X}{g:02X}{b:02X}"


def _cluster_sizes(sizes: list[float], weights: list[float], tol: float = SIZE_CLUSTER_TOL) -> list[float]:
    """Snap each size onto the center of the densest typographic level within `tol` (greedy mode seeking).

    The heaviest level (usually body text) claims its members first, so a level boundary never falls
    in the middle of the body-text spread the way consecutive chaining from the smallest size would.
    """
    n = len(sizes)
    if n == 0:
        return []
    logs = np.log(np.asarray(sizes, dtype=float))
    w = np.asarray(weights, dtype=float)
    span_tol = float(np.log1p(tol))
    out = [float(s) for s in sizes]
    unassigned = np.ones(n, dtype=bool)
    while unassigned.any():
        idx = np.nonzero(unassigned)[0]
        density = [float(w[idx][np.abs(logs[idx] - logs[i]) <= span_tol].sum()) for i in idx]
        seed = idx[int(np.argmax(density))]
        near = idx[np.abs(logs[idx] - logs[seed]) <= span_tol]
        center = _weighted_median([sizes[j] for j in near], [weights[j] for j in near])
        members = idx[np.abs(logs[idx] - np.log(center)) <= np.log1p(tol * 1.25)]
        if members.size == 0:
            members = np.array([seed])
        center = _weighted_median([sizes[j] for j in members], [weights[j] for j in members])
        for j in members:
            out[int(j)] = center
            unassigned[int(j)] = False
    return out


def measure_page_spans(img_rgb: np.ndarray, spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Measure every OCR span of one page (em-size, stroke ratio, color) without deciding styles yet.

    Spans may carry `words` ([x1, y1, x2, y2, text] per OCR word); otherwise the span box is measured
    as a single word. Returns one measurement dict per span (``em`` is None when unmeasurable).
    """
    gray = img_rgb.astype(np.float32).mean(axis=2)
    out: list[dict[str, Any]] = []
    for sp in spans:
        words = sp.get("words") or [[*sp["box"], sp.get("text", "")]]
        ems: list[float] = []
        strokes: list[float] = []
        wts: list[float] = []
        for wd in words:
            m = measure_word(gray, wd[:4], str(wd[4]))
            if m is None:
                continue
            ems.append(m["em"])
            strokes.append(m["stroke"])
            wts.append(m["weight"])
        meas: dict[str, Any] = {
            "em": None,
            "ratio": None,
            "weight": float(sum(wts)) if wts else 1.0,
            "alpha": sum(ch.isalpha() for ch in sp.get("text", "")),
            "color": _span_color(img_rgb, gray, sp["box"]),
        }
        if ems:
            em = _weighted_median(ems, wts)
            meas["em"] = em
            meas["ratio"] = max(0.0, _weighted_median(strokes, wts) - STROKE_BIAS_PX) / max(1.0, em)
        out.append(meas)
    return out


def regular_stroke_ratio(measurements: list[list[dict[str, Any]]]) -> float:
    """Regular-weight stroke ratio for a set of pages: densest mode of letter-bearing spans.

    Pooled across pages because single pages can be dominated by bold table headers; clamped to the
    plausible regular-weight range so a mostly-bold sample cannot redefine 'regular'.
    """
    vals: list[float] = []
    wts: list[float] = []
    for page in measurements:
        for m in page:
            if m["ratio"] is not None and m["alpha"] >= 3:
                vals.append(float(m["ratio"]))
                wts.append(float(m["weight"]))
    if len(vals) < 5:
        return DEFAULT_REGULAR_RATIO
    mode = _density_mode(vals, wts, rel_tol=0.12)
    return float(np.clip(mode, REGULAR_RATIO_MIN, REGULAR_RATIO_MAX))


def apply_page_styles(spans: list[dict[str, Any]], measurements: list[dict[str, Any]], regular_ratio: float) -> None:
    """Attach page-consistent `style` ({bold, size_px, color, rotate}) to `spans` in place."""
    measured = [i for i, m in enumerate(measurements) if m["em"] is not None]
    snapped = _cluster_sizes(
        [measurements[i]["em"] for i in measured],
        [measurements[i]["weight"] for i in measured],
    )
    snapped_by_idx = dict(zip(measured, snapped, strict=True))
    for i, sp in enumerate(spans):
        m = measurements[i]
        if m["em"] is None:
            bh = max(1, sp["box"][3] - sp["box"][1])
            sp["style"] = {"bold": False, "size_px": max(12, int(round(bh * 0.96))), "color": m["color"], "rotate": 0}
            continue
        sp["style"] = {
            "bold": bool(m["ratio"] >= regular_ratio * BOLD_FACTOR),
            "size_px": max(12, int(round(snapped_by_idx[i]))),
            "color": m["color"],
            "rotate": 0,
        }


def estimate_page_styles(img_rgb: np.ndarray, spans: list[dict[str, Any]], regular_ratio: float | None = None) -> None:
    """Measure and style one page's OCR spans in place (baseline from this page unless given)."""
    if not spans:
        return
    meas = measure_page_spans(img_rgb, spans)
    if regular_ratio is None:
        regular_ratio = regular_stroke_ratio([meas])
    apply_page_styles(spans, meas, regular_ratio)
