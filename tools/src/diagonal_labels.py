"""Find and read text set at a slant on scanned pages: curve labels on charts ("FAVORABLE LUBRICATION" at -40°).

The page OCR reads only upright text and the vertical-label pass only 90°/270°, so a slanted label leaves at most a
few garbage spans. Glyph-sized ink blobs that line up along one non-axis direction (a chain of at least six, all
about the same size, lying on a straight line) mark such a label. Each chain's area is turned upright and read as
one text line; only confident lines carrying a real word become spans. Hatching, dimension arrows and stipple do
not form straight chains of similar blobs, and anything they do form fails the word check.

A label span carries `rbox` = [cx, cy, length, thickness] (its rotated rectangle in page pixels) and
`rotate` = the baseline angle in degrees counter-clockwise; `box` is the rectangle's axis-aligned bounds.
"""

from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ocr_parser import run_tesseract_tsv
from ocr_style import measure_page_spans
from rotated_labels import _blob_boxes, _run_lengths

SCALE = 0.5  # detection runs on a half-size page
MIN_CHAIN = 6
MIN_ANGLE, MAX_ANGLE = 12.0, 78.0  # closer to an axis it is upright or vertical text, read by the other passes
MAX_STRAIGHTNESS = 0.35  # spread across the line, in glyph sizes
MIN_WORD_CONF = 60.0
MIN_LINE_CONF = 80.0
SLANT_STROKE_BIAS_PX = 0.4
DASH_ACROSS, DASH_ALONG = 0.35, 0.7  # a chart dash inside a label's rectangle, in cap heights: kept, not erased
_WORD = re.compile(r"[A-Za-z]{3,}")
_VOWEL = re.compile(r"[AEIOUYaeiouy]")


def _has_word(text: str) -> bool:
    return any(_VOWEL.search(w) and len(set(w.lower())) > 1 for w in _WORD.findall(text))


def find_slanted_chains(gray: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    """(cx, cy, length, thickness, angle CCW) of glyph chains lying at a slant, in page pixels."""
    h0, w0 = gray.shape
    small = np.asarray(Image.fromarray(gray).resize((max(1, int(w0 * SCALE)), max(1, int(h0 * SCALE))),
                                                    Image.Resampling.BOX), dtype=np.int16)
    bg = int(np.percentile(small, 90))
    ink = small < min(170, bg - 60)
    if not ink.any():
        return []
    glyphs = []
    for x0, y0, x1, y1 in _blob_boxes(ink):
        w, h = x1 - x0, y1 - y0
        if 3 <= w <= 30 and 3 <= h <= 30 and max(w, h) >= 6:
            glyphs.append((0.5 * (x0 + x1), 0.5 * (y0 + y1), float(max(w, h))))
    if len(glyphs) < MIN_CHAIN:
        return []
    pts = np.array([(g[0], g[1]) for g in glyphs])
    sz = np.array([g[2] for g in glyphs])
    parent = list(range(len(glyphs)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    # neighbours: close (a letter or a word space apart) and of about the same size
    order = np.argsort(pts[:, 0]).tolist()
    for ii, i in enumerate(order):
        for j in order[ii + 1:]:
            big = max(sz[i], sz[j])
            if pts[j, 0] - pts[i, 0] > 2.0 * big:
                break
            if math.hypot(*(pts[j] - pts[i])) <= 1.6 * big and big <= 1.8 * min(sz[i], sz[j]):
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(len(glyphs)):
        groups.setdefault(find(i), []).append(i)

    def fit(idx: list[int]) -> dict[str, Any] | None:
        p = pts[idx]
        c = p.mean(axis=0)
        _, _, vt = np.linalg.svd(p - c, full_matrices=False)
        d = vt[0]
        ang = (math.degrees(math.atan2(-d[1], d[0])) + 90.0) % 180.0 - 90.0  # baseline, read left to right
        msz = float(np.median(sz[idx]))
        if not MIN_ANGLE <= abs(ang) <= MAX_ANGLE or float(np.std((p - c) @ vt[1])) / msz > MAX_STRAIGHTNESS:
            return None
        along = (p - c) @ d
        return {"idx": idx, "c": c, "d": d, "n": vt[1], "ang": ang, "msz": msz,
                "lo": float(along.min()), "hi": float(along.max())}

    # pieces of one line: a grid line or curve crossing the label swallows the glyphs it touches and splits
    # the chain; collinear pieces a few glyphs apart are joined again before the length test
    def lines_of(idx: list[int]) -> list[list[int]]:
        # two or three lines of one label link into a single group: split it into bands across its direction
        if len(idx) < 2 * MIN_CHAIN:
            return [idx]
        p = pts[idx]
        c = p.mean(axis=0)
        _, _, vt = np.linalg.svd(p - c, full_matrices=False)
        perp = (p - c) @ vt[1]
        order = np.argsort(perp)
        gap = 0.6 * float(np.median(sz[idx]))
        bands: list[list[int]] = [[idx[order[0]]]]
        for a, b in zip(order[:-1], order[1:], strict=True):
            if perp[b] - perp[a] > gap:
                bands.append([])
            bands[-1].append(idx[b])
        return bands if len(bands) > 1 else [idx]

    segs = [f for f in (fit(band) for idx in groups.values() if len(idx) >= 3 for band in lines_of(idx)
                        if len(band) >= 3) if f is not None]
    merged = True
    while merged:
        merged = False
        for a in range(len(segs)):
            for b in range(a + 1, len(segs)):
                fa, fb = segs[a], segs[b]
                if abs((fa["ang"] - fb["ang"] + 90.0) % 180.0 - 90.0) > 5.0:
                    continue
                big, small_sz = max(fa["msz"], fb["msz"]), min(fa["msz"], fb["msz"])
                if big > 1.5 * small_sz or abs(float((fb["c"] - fa["c"]) @ fa["n"])) > 0.6 * big:
                    continue
                off = float((fb["c"] - fa["c"]) @ fa["d"])
                b_lo, b_hi = off + (fb["lo"] if fa["d"] @ fb["d"] > 0 else -fb["hi"]),                     off + (fb["hi"] if fa["d"] @ fb["d"] > 0 else -fb["lo"])
                if max(b_lo - fa["hi"], fa["lo"] - b_hi) > 4.0 * big:
                    continue
                joined = fit(fa["idx"] + fb["idx"])
                if joined is None:
                    continue
                segs[a] = joined
                del segs[b]
                merged = True
                break
            if merged:
                break
    out = []
    for f in segs:
        if len(f["idx"]) < MIN_CHAIN:
            continue
        mid = 0.5 * (f["lo"] + f["hi"])  # centre of the chain, not of its glyph mass
        cx, cy = f["c"] + mid * f["d"]
        out.append((cx / SCALE, cy / SCALE, (f["hi"] - f["lo"] + 1.3 * f["msz"]) / SCALE, 2.0 * f["msz"] / SCALE,
                    f["ang"]))
    return out


def rbox_polygon(rbox: list[float], angle: float) -> list[tuple[float, float]]:
    """Corners of a rotated rectangle [cx, cy, length, thickness] whose length runs at `angle` (CCW, y down)."""
    cx, cy, length, thick = rbox
    rad = math.radians(angle)
    ux, uy = math.cos(rad), -math.sin(rad)
    vx, vy = -uy, ux
    return [(cx + a * length / 2 * ux + b * thick / 2 * vx, cy + a * length / 2 * uy + b * thick / 2 * vy)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def ocr_slanted_labels(
    png_path: Path,
    tess_exe: Path,
    tess_data: Path,
    *,
    timeout_seconds: int = 45,
    omp_threads: int | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Slanted label spans of one page image, each paired with its typography measured on the upright crop."""
    with Image.open(png_path) as im:
        page_rgb = im.convert("RGB")
    chains = find_slanted_chains(np.asarray(page_rgb.convert("L")))
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []
    if not chains:
        return found
    pad = 30
    page_arr = np.asarray(page_rgb)
    with tempfile.TemporaryDirectory(prefix="luka_slant_") as tmp:
        for k, (cx, cy, length, thick, ang) in enumerate(chains):
            # the page around the label, with the grid lines it crosses taken out first: there they still run
            # straight along the pixel rows/columns, and the letters touching them come free
            r = int(math.hypot(length, thick) / 2) + 4
            ox, oy = int(round(cx)) - r, int(round(cy)) - r
            around = np.full((2 * r, 2 * r, 3), 255, dtype=np.uint8)
            sx0, sy0 = max(0, ox), max(0, oy)
            sx1, sy1 = min(page_arr.shape[1], ox + 2 * r), min(page_arr.shape[0], oy + 2 * r)
            around[sy0 - oy:sy1 - oy, sx0 - ox:sx1 - ox] = page_arr[sy0:sy1, sx0:sx1]
            around[_axis_lines(around, thick)] = 255
            lx, ly = cx - ox, cy - oy
            upright = Image.fromarray(around).rotate(-ang, center=(lx, ly), resample=Image.Resampling.BICUBIC,
                                                     fillcolor=(255, 255, 255))
            crop = upright.crop((int(lx - length / 2), int(ly - thick / 2), int(lx + length / 2), int(ly + thick / 2)))
            canvas = Image.new("RGB", (crop.width + 2 * pad, crop.height + 2 * pad), "white")
            canvas.paste(crop, (pad, pad))
            # chart strokes in the strip (a curve running alongside the label, a grid line crossing it) are not
            # glyphs: paint them out before reading and measuring, they cost words and inflate the size
            clean = np.array(canvas)
            g = np.asarray(canvas.convert("L"), dtype=np.int16)
            dark = g < min(170, int(np.percentile(g, 90)) - 60)
            strokes = _stroke_mask(dark, crop.height, (pad, pad + crop.height - 1))
            dark &= ~strokes
            strays = _off_line_specks(dark)
            dark &= ~strays
            clean[_grow(strokes, 1) | strays] = 255
            canvas = Image.fromarray(clean)
            path = Path(tmp) / f"slant_{k}.png"
            canvas.save(path)
            words = [w for w in run_tesseract_tsv(path, tess_exe, tess_data, psm=7, timeout_seconds=timeout_seconds,
                                                  omp_threads=omp_threads)
                     if w["conf"] >= MIN_WORD_CONF and any(ch.isalnum() for ch in w["text"])]
            if not words:
                continue
            # a dash of a dashed curve just past the last letter reads as a trailing comma or quote
            text = " ".join(w["text"] for w in sorted(words, key=lambda w: w["x1"])).rstrip(",'`/")
            conf = sum(w["conf"] for w in words) / len(words)
            if conf < MIN_LINE_CONF or not _has_word(text):
                continue
            # typography from the upright crop, where the label reads like any horizontal line
            # (psm 7 word boxes span the whole strip: take the glyph ink itself)
            # main band of the line: chart strokes crossing the strip ends add only a little ink to the edge rows
            per_row = dark.sum(axis=1)
            rows = np.nonzero(per_row >= 0.15 * per_row.max())[0] if per_row.max() else np.array([], dtype=int)
            if rows.size == 0:
                continue
            cols = np.nonzero(dark[rows[0]:rows[-1] + 1].any(axis=0))[0]
            ink_box = [int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1]
            # measured without faint marks away from the letters (the ghost of a removed line); the paper grain
            # stays, the stroke measurement reads the ink against it
            meas_img = clean.copy()
            meas_img[(g < int(np.percentile(g, 90)) - 25) & ~_grow(dark, 3)] = 255
            meas = measure_page_spans(meas_img, [{"box": ink_box, "text": text,
                                                          "words": [[*ink_box, text]]}])[0]
            if meas["ratio"] is not None and meas["em"]:
                # a line read at a slant measures ~0.4 px heavier than the same face set upright on the page
                # (the scanner's anti-aliasing runs across the strokes): keep regular labels regular
                meas["ratio"] = max(0.0, meas["ratio"] - SLANT_STROKE_BIAS_PX / meas["em"])
            rbox = [round(float(cx), 1), round(float(cy), 1), round(float(length), 1), round(float(thick), 1)]
            poly = rbox_polygon(rbox, ang)
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            box = [max(0, int(min(xs))), max(0, int(min(ys))), min(page_rgb.width, int(math.ceil(max(xs)))),
                   min(page_rgb.height, int(math.ceil(max(ys))))]
            span = {"box": box, "text": text, "conf": round(float(conf), 1), "rotate": int(round(ang)) % 360,
                    "rbox": rbox, "source": "ocr"}
            found.append((span, meas))
    return found


def _axis_lines(rgb: np.ndarray, min_run: float) -> np.ndarray:
    """Pixels of straight horizontal/vertical ink runs at least `min_run` long (grid lines, axes, frames)."""
    lum = rgb.astype(np.float32).mean(axis=2)
    ink = lum < min(170.0, float(np.percentile(lum, 90)) - 60.0)
    out = np.zeros_like(ink)
    for axis in (1, 0):
        line = _run_lengths(ink, axis) >= min_run
        rest = ink & ~line
        # a glyph stroke crossing the line (ink on both sides of it) keeps its pixels, so an O cut by a grid
        # line stays an O
        before = np.zeros_like(ink)
        after = np.zeros_like(ink)
        for d in range(1, 6):
            if axis == 1:
                before[d:] |= rest[:-d]
                after[:-d] |= rest[d:]
            else:
                before[:, d:] |= rest[:, :-d]
                after[:, :-d] |= rest[:, d:]
        out |= line & ~(before & after)
    return out


def _stroke_mask(dark: np.ndarray, strip_h: int, band: tuple[int, int] | None = None) -> np.ndarray:
    """Ink components of an upright label strip that are not glyphs of its line.

    A chart stroke either runs along the strip far longer than any glyph while staying thin, or crosses the
    whole strip height (cut by the crop); glyphs, even several touching ones, are about one line tall. With
    `band` (first and last row of the strip), ink cut by its top or bottom edge is the next line of a
    multi-line label and goes too.
    """
    labels, n = _components(dark)
    out = np.zeros_like(dark)
    if n <= 1:
        return out
    ys, xs = np.nonzero(labels)
    ids = labels[ys, xs]
    order = np.argsort(ids, kind="stable")
    ids, ys, xs = ids[order], ys[order], xs[order]
    bounds = np.flatnonzero(np.diff(ids)) + 1
    for cy, cx in zip(np.split(ys, bounds), np.split(xs, bounds), strict=True):
        h = int(cy.max() - cy.min()) + 1
        w = int(cx.max() - cx.min()) + 1
        cut = band is not None and (int(cy.min()) <= band[0] or int(cy.max()) >= band[1])
        if (w > 1.5 * strip_h and h < 0.35 * strip_h) or h >= 0.9 * strip_h or cut:
            out[cy, cx] = True
    return out


def _off_line_specks(dark: np.ndarray) -> np.ndarray:
    """Ink components of a strip that are not letters of its text line (dashes of a dashed curve, scan dirt).

    They either miss the middle of the line or hang far past its top or bottom (a descender or a `Q` tail
    reaches under half the line height).
    """
    per_row = dark.sum(axis=1)
    out = np.zeros_like(dark)
    if not per_row.any():
        return out
    rows = np.nonzero(per_row >= 0.15 * per_row.max())[0]
    q = 0.25 * (rows[-1] - rows[0])
    mid0, mid1 = rows[0] + q, rows[-1] - q
    labels, n = _components(dark)
    if n <= 1:
        return out
    ys, xs = np.nonzero(labels)
    ids = labels[ys, xs]
    order = np.argsort(ids, kind="stable")
    ids, ys, xs = ids[order], ys[order], xs[order]
    bounds = np.flatnonzero(np.diff(ids)) + 1
    for cy, cx in zip(np.split(ys, bounds), np.split(xs, bounds), strict=True):
        over = max(rows[0] - int(cy.min()), int(cy.max()) - rows[-1])
        if cy.max() < mid0 or cy.min() > mid1 or over > 0.45 * (rows[-1] - rows[0] + 1):
            out[cy, cx] = True
    return out


def _components(mask: np.ndarray, diagonal: bool = False) -> tuple[np.ndarray, int]:
    """4-connected (8-connected with `diagonal`) component labels of a boolean mask (0 = background), via union-find
    over row runs."""
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    parent = [0]

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    prev: list[tuple[int, int, int]] = []
    for y in range(h):
        row = np.zeros(w + 2, dtype=np.int8)
        row[1:-1] = mask[y]
        d = np.diff(row)
        cur = []
        j = 0
        for x0, x1 in zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist(), strict=True):
            lab = len(parent)
            parent.append(lab)
            while j < len(prev) and prev[j][1] + diagonal <= x0:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < x1 + diagonal:
                ra, rb = find(lab), find(prev[k][2])
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
                k += 1
            labels[y, x0:x1] = lab
            cur.append((x0, x1, lab))
        prev = cur
    roots = np.array([find(i) for i in range(len(parent))], dtype=np.int32)
    return roots[labels], len(parent)


def _polygon_mask(poly: list[tuple[float, float]], x0: int, y0: int, w: int, h: int) -> np.ndarray:
    from PIL import ImageDraw

    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).polygon([(px - x0, py - y0) for px, py in poly], fill=1)
    return np.asarray(im, dtype=bool)


def _grow(mask: np.ndarray, steps: int) -> np.ndarray:
    """Mask dilated by `steps` pixels (4-neighbourhood)."""
    out = mask.copy()
    for _ in range(steps):
        g = out.copy()
        g[1:] |= out[:-1]
        g[:-1] |= out[1:]
        g[:, 1:] |= out[:, :-1]
        g[:, :-1] |= out[:, 1:]
        out = g
    return out


def slant_colors(orig: np.ndarray, rbox: list[float], angle: float) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """(background, text) colours inside a slanted label's rotated rectangle."""
    poly = rbox_polygon(rbox, angle)
    h, w = orig.shape[:2]
    x0, y0 = max(0, int(min(p[0] for p in poly))), max(0, int(min(p[1] for p in poly)))
    x1, y1 = min(w, int(math.ceil(max(p[0] for p in poly)))), min(h, int(math.ceil(max(p[1] for p in poly))))
    region = orig[y0:y1, x0:x1]
    inside = _polygon_mask(poly, x0, y0, x1 - x0, y1 - y0)
    if not inside.any():
        inside = np.ones(region.shape[:2], dtype=bool)
    lum = region.astype(np.float32).mean(axis=2)
    # paper: pixels away from any ink (glyphs, chart strokes and their anti-aliased rims), at its median tone,
    # so the painted-out glyphs match the grain around them instead of showing as light patches
    ink = lum < float(np.percentile(lum[inside], 80)) - 40.0
    paper = inside & ~_grow(ink, 3)
    px = region[inside]
    bg = region[paper] if paper.sum() >= 20 else px[lum[inside] >= np.percentile(lum[inside], 50)]
    fg = px[lum[inside] <= np.percentile(lum[inside], 5)]
    to_rgb = lambda a: tuple(int(v) for v in np.median(a, axis=0))  # noqa: E731
    return to_rgb(bg), to_rgb(fg if len(fg) else px)


def erase_slanted_glyphs(
    arr: np.ndarray, orig: np.ndarray, rbox: list[float], angle: float, bg_rgb: tuple[int, int, int]
) -> None:
    """Paint out the glyphs of a slanted label in place, keeping chart strokes that run through its rectangle.

    Only glyph-sized ink blobs lying mostly inside the rotated rectangle are erased (grown 2 px for their
    anti-aliased rims); a curve, grid line or axis passing the label is one long blob and stays.
    """
    poly = rbox_polygon(rbox, angle)
    h, w = orig.shape[:2]
    x0, y0 = max(0, int(min(p[0] for p in poly)) - 2), max(0, int(min(p[1] for p in poly)) - 2)
    x1, y1 = min(w, int(math.ceil(max(p[0] for p in poly))) + 2), min(h, int(math.ceil(max(p[1] for p in poly))) + 2)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return
    gray = orig[y0:y1, x0:x1].astype(np.float32).mean(axis=2)
    ink = gray < float(np.mean(bg_rgb)) - 40.0
    inside = _polygon_mask(poly, x0, y0, x1 - x0, y1 - y0)
    labels, n = _components(ink)
    if n <= 1:
        return
    limit = 0.9 * rbox[3]  # rbox thickness is two glyph sizes
    erase = np.zeros_like(ink)
    ys, xs = np.nonzero(labels)
    ids = labels[ys, xs]
    order = np.argsort(ids, kind="stable")
    ids, ys, xs = ids[order], ys[order], xs[order]
    bounds = np.flatnonzero(np.diff(ids)) + 1
    axis_lines = (_run_lengths(ink, 1) >= limit) | (_run_lengths(ink, 0) >= limit)
    keep_lines = _grow(axis_lines, 1)
    cands: list[tuple[np.ndarray, np.ndarray]] = []
    for cy, cx in zip(np.split(ys, bounds), np.split(xs, bounds), strict=True):
        if max(cy.max() - cy.min(), cx.max() - cx.min()) + 1 > limit:
            # a stroke of the chart. A grid line the label crosses also holds the letters that touch it:
            # when the blob is all straight horizontal/vertical runs outside the label, those letters are
            # the rest of it inside the rectangle and go, the line itself stays
            outside = ~inside[cy, cx]
            if outside.any() and keep_lines[cy, cx][outside].mean() >= 0.9:
                rest = inside[cy, cx] & ~keep_lines[cy, cx]
                erase[cy[rest], cx[rest]] = True
            continue
        if inside[cy, cx].mean() < 0.5:
            continue  # ink of a neighbour poking into the rectangle
        cands.append((cy, cx))
    if cands:
        # a dash of a dashed chart curve running along the label is glyph-sized too, but flat: long along the
        # slant and thin across it, where every letter spans about the cap height (a hyphen is short)
        ux, uy = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
        ext = [(float(np.ptp(cx * ux + cy * uy)) + 1, float(np.ptp(cy * ux - cx * uy)) + 1) for cy, cx in cands]
        cap = float(np.median([e[1] for e in ext]))
        for (cy, cx), (along, across) in zip(cands, ext, strict=True):
            if across <= DASH_ACROSS * cap and along >= DASH_ALONG * cap:
                continue
            erase[cy, cx] = True
    grown = _grow(erase, 2)
    grown &= (inside | erase) & ~(axis_lines & ~erase)
    # refill with the scan's own paper grain (pixels of the rectangle away from any ink) rather than one flat
    # tone, which reads as a smooth light smear on a grainy scan
    near_ink = _grow(ink, 3)
    paper = orig[y0:y1, x0:x1][inside & ~near_ink]
    n_fill = int(grown.sum())
    if len(paper) >= 50:
        rng = np.random.default_rng(n_fill)
        arr[y0:y1, x0:x1][grown] = paper[rng.integers(0, len(paper), n_fill)]
    else:
        arr[y0:y1, x0:x1][grown] = bg_rgb
