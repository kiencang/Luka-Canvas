"""Recover vertical labels (chart axes, side captions, CAD dimension text) on scanned pages.

Page-level Tesseract only reads horizontal lines, and old OCR layers of scans read vertical labels as
garbage ("v Z", "CcE4"). A full extra OCR pass on the turned page reads them well but costs as much as the
page OCR itself, so it runs only where vertical text is likely:

1. A numpy detector marks ink that sits in long vertical, short horizontal smeared runs (vertical lines of
   glyphs), rejecting stacked horizontal text (table columns leave blank rows between lines).
2. The candidate areas, turned upright, are pasted into one mosaic per direction and OCRed once (cheap).
3. Only directions where that mosaic yields a confident real word get the full page pass (accurate).

Text running bottom-to-top is rotate 90, top-to-bottom rotate 270. Only confident, word-bearing lines that
are horizontal in the upright frame (vertical on the page) are kept; page-horizontal text that Tesseract
turns back by itself is dropped word by word.
"""

from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ocr_parser import group_words_into_spans, run_tesseract_tsv
from ocr_style import measure_page_spans

# (text rotation on the page, PIL rotate() degrees that brings such text upright)
_PASSES = ((90, -90), (270, 90))
# psm 12 (sparse text + orientation handling) reads labels on stippled/hatched fills that psm 11 loses.
_PSM = 12
MIN_CONF = 80.0
_REAL_WORD = re.compile(r"[A-Za-z]{4,}")
_VOWEL = re.compile(r"[AEIOUYaeiouy]")
# A plain word: "Load", "mass", "WEAR" (not OCR mash such as "CcE4" or "qTG").
_GOOD_WORD = re.compile(r"^(?:[A-Z]?[a-z]{2,}|[A-Z]{3,})$")


def _has_real_word(text: str) -> bool:
    return any(_VOWEL.search(w) for w in _REAL_WORD.findall(text))


def _to_page(box: list[int], angle: int, up_w: int, up_h: int) -> list[int]:
    """Map a box from the upright (rotated) image back into the page frame."""
    x1, y1, x2, y2 = box
    if angle == 90:  # page was turned clockwise: upright (x, y) -> page (y, up_w - x)
        return [y1, up_w - x2, y2, up_w - x1]
    return [up_h - y2, x1, up_h - y1, x2]  # turned counter-clockwise: upright (x, y) -> page (up_h - y, x)


def _merge_line_pieces(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join pieces of one upright line split at a wide gap (an unread "x" in "rpm x BEARING")."""
    out: list[dict[str, Any]] = []
    for sp in sorted(spans, key=lambda s: s["box"][0]):
        for prev in out:
            ph = prev["box"][3] - prev["box"][1]
            sh = sp["box"][3] - sp["box"][1]
            cy_p = 0.5 * (prev["box"][1] + prev["box"][3])
            cy_s = 0.5 * (sp["box"][1] + sp["box"][3])
            gap = sp["box"][0] - prev["box"][2]
            if (abs(cy_p - cy_s) <= 0.4 * min(ph, sh) and max(ph, sh) <= 1.5 * min(ph, sh)
                    and -0.2 * min(ph, sh) <= gap <= 2.5 * min(ph, sh)):
                n_p, n_s = len(prev["words"]), len(sp["words"])
                prev["conf"] = round((prev["conf"] * n_p + sp["conf"] * n_s) / (n_p + n_s), 1)
                prev["text"] = f"{prev['text']} {sp['text']}"
                prev["words"] = prev["words"] + sp["words"]
                prev["box"] = [min(prev["box"][0], sp["box"][0]), min(prev["box"][1], sp["box"][1]),
                               max(prev["box"][2], sp["box"][2]), max(prev["box"][3], sp["box"][3])]
                break
        else:
            out.append(dict(sp))
    return out


def _run_lengths(mask: np.ndarray, axis: int) -> np.ndarray:
    """Length of the True run each pixel belongs to, along `axis` (0 = down columns, 1 = along rows)."""
    m = mask if axis == 1 else mask.T
    h, w = m.shape
    padded = np.zeros((h, w + 2), dtype=np.int8)
    padded[:, 1:-1] = m
    d = np.diff(padded, axis=1)
    rs, cs = np.nonzero(d == 1)
    re_, ce = np.nonzero(d == -1)
    lengths = (ce - cs).astype(np.int32)
    marks = np.zeros((h, w + 1), dtype=np.int32)
    np.add.at(marks, (rs, cs), lengths)
    np.add.at(marks, (re_, ce), -lengths)
    out = np.cumsum(marks, axis=1)[:, :w]
    return out if axis == 1 else out.T


def _smear(mask: np.ndarray, gap: int, axis: int) -> np.ndarray:
    """Fill background gaps no longer than `gap` pixels along `axis`."""
    inv = ~mask
    return mask | (inv & (_run_lengths(inv, axis) <= gap))


def _blob_boxes(mask: np.ndarray) -> list[list[int]]:
    """Bounding boxes of 4-connected blobs (union-find over column runs)."""
    h, w = mask.shape
    parent: list[int] = []

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    runs: list[tuple[int, int, int, int]] = []
    prev: list[tuple[int, int, int]] = []
    cols = np.nonzero(mask.any(axis=0))[0]
    last_x = -2
    for x in cols.tolist():
        if x != last_x + 1:
            prev = []
        last_x = x
        p = np.zeros(h + 2, dtype=np.int8)
        p[1:-1] = mask[:, x]
        d = np.diff(p)
        cur: list[tuple[int, int, int]] = []
        j = 0
        for y0, y1 in zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist(), strict=True):
            rid = len(parent)
            parent.append(rid)
            while j < len(prev) and prev[j][1] <= y0:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < y1:
                ra, rb = find(rid), find(prev[k][2])
                if ra != rb:
                    parent[ra] = rb
                k += 1
            cur.append((y0, y1, rid))
            runs.append((x, y0, y1, rid))
        prev = cur
    boxes: dict[int, list[int]] = {}
    for x, y0, y1, rid in runs:
        b = boxes.setdefault(find(rid), [x, y0, x + 1, y1])
        b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y0), max(b[2], x + 1), max(b[3], y1)
    return list(boxes.values())


def detect_vertical_text(gray: np.ndarray, scale: float = 0.5) -> list[list[int]]:
    """Page-frame boxes of likely vertical text lines in a grayscale page image (cheap, numpy only)."""
    h0, w0 = gray.shape
    small = Image.fromarray(gray).resize((max(1, int(w0 * scale)), max(1, int(h0 * scale))), Image.Resampling.BOX)
    g = np.asarray(small, dtype=np.int16)
    bg = int(np.percentile(g, 90))
    ink = g < min(170, bg - 60)
    if not ink.any():
        return []
    v = _smear(ink, 10, axis=0)  # join the glyphs of one vertical line (italic serif spacing included)
    vrun = _run_lengths(v, 0)
    hrun = _run_lengths(_smear(ink, 7, axis=1), 1)
    cand = ink & v & (vrun >= 30) & (vrun >= 2.5 * hrun) & (hrun <= 30)
    cand = _smear(_smear(cand, 10, 0), 4, 1)
    out: list[list[int]] = []
    for x0, y0, x1, y1 in _blob_boxes(cand):
        bw, bh = x1 - x0, y1 - y0
        if bh < 40 or not 5 <= bw <= 40 or bh < 2.5 * bw:
            continue
        sub = ink[y0:y1, x0:x1]
        empty_rows = 1.0 - float(sub.any(axis=1).mean())  # stacked horizontal lines leave blank rows between
        if 0.08 <= float(sub.mean()) <= 0.65 and empty_rows <= 0.30:
            out.append([int(x0 / scale), int(y0 / scale), int(x1 / scale), int(y1 / scale)])
    return out


def _tiles(boxes: list[list[int]], width: int, height: int) -> list[list[int]]:
    """Crop areas around candidate lines: padded along the line, merged when they share a column."""
    tiles = []
    for x0, y0, x1, y1 in boxes:
        t = x1 - x0
        tiles.append([max(0, x0 - t // 2), max(0, y0 - 2 * t), min(width, x1 + t // 2), min(height, y1 + 2 * t)])
    merged = True
    while merged:
        merged = False
        out: list[list[int]] = []
        for e in sorted(tiles):
            for o in out:
                xo = min(e[2], o[2]) - max(e[0], o[0])
                if xo >= 0.5 * min(e[2] - e[0], o[2] - o[0]) and e[1] < o[3] and o[1] < e[3]:
                    o[:] = [min(e[0], o[0]), min(e[1], o[1]), max(e[2], o[2]), max(e[3], o[3])]
                    merged = True
                    break
            else:
                out.append(list(e))
        tiles = out
    return tiles


def _vertical_lines(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Confident word-bearing lines among upright-frame words, keeping only words lying flat there."""
    # psm 12 also turns page-horizontal text back and reports it as tall words; bare symbols ("##") only
    # drag the line confidence down.
    words = [w for w in words if w["w"] > w["h"] and any(ch.isalnum() for ch in w["text"]) and w["conf"] >= 30]
    spans = _merge_line_pieces(group_words_into_spans(words))
    return [s for s in spans if s["conf"] >= MIN_CONF and _has_real_word(s["text"])]


def ocr_rotated_labels(
    png_path: Path,
    tess_exe: Path,
    tess_data: Path,
    *,
    timeout_seconds: int = 45,
    omp_threads: int | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Vertical label spans of one page image, each paired with its typography measured upright.

    Spans carry `box` (page frame), `text`, `conf`, `rotate` (90 or 270) and `source`="ocr"; style is
    applied later from the measurement so the page-wide bold baseline is shared.
    """
    with Image.open(png_path) as im:
        page_rgb = im.convert("RGB")
    tiles = _tiles(detect_vertical_text(np.asarray(page_rgb.convert("L"))), *page_rgb.size)
    if not tiles:
        return []
    found: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def run(img: Image.Image, path: Path) -> list[dict[str, Any]]:
        img.save(path)
        return run_tesseract_tsv(path, tess_exe, tess_data, psm=_PSM, timeout_seconds=timeout_seconds,
                                 omp_threads=omp_threads)

    with tempfile.TemporaryDirectory(prefix="luka_rot_") as tmp:
        for angle, pil_deg in _PASSES:
            # Cheap gate: all candidate areas of the page, turned upright, OCRed as one mosaic.
            strips = [page_rgb.crop(tuple(t)).rotate(pil_deg, expand=True) for t in tiles]
            gap = 40
            canvas = Image.new("RGB", (max(s.width for s in strips) + 2 * gap,
                                       sum(s.height + gap for s in strips) + gap), "white")
            tops: list[int] = []
            y = gap
            for s in strips:
                canvas.paste(s, (gap, y))
                tops.append(y)
                y += s.height + gap
            gate = _vertical_lines(run(canvas, Path(tmp) / f"mosaic_{angle}.png"))
            if not gate:
                continue
            gate_meas = measure_page_spans(np.array(canvas), gate)
            # Accurate pass on the whole turned page (reads lines the crops cut, labels on stippled fills).
            upright = page_rgb.rotate(pil_deg, expand=True)
            full = _vertical_lines(run(upright, Path(tmp) / f"rot_{angle}.png"))
            for sp, m in zip(full, measure_page_spans(np.array(upright), full) if full else [], strict=True):
                found.append((_label(_to_page(sp["box"], angle, *upright.size), sp, angle), m))
            for sp, m in zip(gate, gate_meas, strict=True):
                cy = 0.5 * (sp["box"][1] + sp["box"][3])
                k = max(i for i, top in enumerate(tops) if top <= cy + 1)
                s = strips[k]
                local = [sp["box"][0] - gap, sp["box"][1] - tops[k], sp["box"][2] - gap, sp["box"][3] - tops[k]]
                pb = _to_page(local, angle, s.width, s.height)
                tx, ty = tiles[k][0], tiles[k][1]
                found.append((_label([pb[0] + tx, pb[1] + ty, pb[2] + tx, pb[3] + ty], sp, angle), m))
    # The same label read twice (full pass and mosaic, or from both sides): keep the best reading.
    found.sort(key=lambda p: -p[0]["conf"] * len(p[0]["text"]))
    kept: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for sp, m in found:
        if not any(_overlap(sp["box"], k["box"]) >= 0.3 or _overlap(k["box"], sp["box"]) >= 0.3 for k, _ in kept):
            kept.append((sp, m))
    return kept


def _label(box: list[int], sp: dict[str, Any], angle: int) -> dict[str, Any]:
    return {"box": box, "text": sp["text"], "conf": sp["conf"], "rotate": angle, "source": "ocr"}


def _overlap(a: list[int], b: list[int]) -> float:
    """Share of box `a` lying inside box `b`."""
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return ix * iy / max(1, (a[2] - a[0]) * (a[3] - a[1]))


def _is_good_text(sp: dict[str, Any]) -> bool:
    """A span that already reads as real words (native text, or confident OCR)."""
    if sp.get("source") == "ocr" and float(sp.get("conf", 0.0)) < 70.0:
        return False
    tokens = (t.strip(".,;:()[]") for t in str(sp.get("text") or "").split())
    return any(_GOOD_WORD.match(t) and _VOWEL.search(t) for t in tokens)


def merge_rotated_labels(spans: list[dict[str, Any]], labels: list[dict[str, Any]], pad: int = 6) -> list[dict[str, Any]]:
    """Add vertical `labels` to a page's `spans`, replacing the garbage readings they cover.

    A label already read correctly (inside a good span, or holding a good span of the same rotation) is
    skipped; spans covered by an added label that do not read as words ("v Z", "=~") are dropped.
    """
    good = [s for s in spans if _is_good_text(s)]
    added: list[dict[str, Any]] = []
    for lab in labels:
        rot = int((lab.get("style") or {}).get("rotate") or 0)
        if any(_overlap(lab["box"], s["box"]) >= 0.5 for s in good):
            continue
        if any(int((s.get("style") or {}).get("rotate") or 0) == rot and _overlap(s["box"], lab["box"]) >= 0.5
               for s in good):
            continue
        added.append(lab)
    if not added:
        return list(spans)
    covers = [_rbox_cover(lab, pad) if lab.get("rbox") else _box_cover(lab["box"], pad) for lab in added]
    # Added labels never overlap each other, so their shares of a span add up (one garbage reading may
    # straddle two adjacent label columns).
    kept = [s for s in spans if _is_good_text(s) or sum(c(s["box"]) for c in covers) < 0.5]
    return kept + added


def _box_cover(box: list[int], pad: int) -> Any:
    x1, y1, x2, y2 = box
    padded = [x1 - pad, y1 - pad, x2 + pad, y2 + pad]
    return lambda b: _overlap(b, padded)


def _rbox_cover(lab: dict[str, Any], pad: int) -> Any:
    """Share of a box inside a slanted label's rotated rectangle (its axis bounds hold chart ticks and curves)."""
    cx, cy, length, thick = lab["rbox"]
    rad = math.radians(float((lab.get("style") or {}).get("rotate", lab.get("rotate", 0))))
    ux, uy = math.cos(rad), -math.sin(rad)
    half_l, half_t = length / 2 + pad, thick / 2 + pad

    def share(b: list[int]) -> float:
        xs = np.linspace(b[0], b[2], 5)
        ys = np.linspace(b[1], b[3], 5)
        gx, gy = np.meshgrid(xs - cx, ys - cy)
        along = gx * ux + gy * uy
        across = -gx * uy + gy * ux
        inside = float(((np.abs(along) <= half_l) & (np.abs(across) <= half_t)).mean())
        # the band crosses an upright garbage box corner to corner: 35% of it inside already is the label
        return min(1.0, inside / 0.7)

    return share
