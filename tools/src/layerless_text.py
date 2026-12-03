"""Recover text that a digital page draws without a text layer: outlined CAD lettering, text in raster art.

CAD exports often draw labels as vector strokes and catalogs paste text as pictures, so the native text layer
misses them and nothing prompts a translation. The page image with every native span painted out leaves only
that layerless text (plus drawings), and one sparse Tesseract pass over it is cheap (~1 s: there is little
text left to recognize). Only confident lines carrying a real word are kept, so dimension codes, hatching
and curves read as letters never become spans.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ocr_parser import group_words_into_spans, run_tesseract_tsv
from ocr_style import measure_page_spans

MIN_WORD_CONF = 60.0
MIN_LINE_CONF = 80.0
MASK_PAD = 3
_WORD = re.compile(r"[A-Za-z]{3,}")
_VOWEL = re.compile(r"[AEIOUYaeiouy]")


def _has_word(text: str) -> bool:
    # "AAA" is a row of arrowheads or triangles read as letters.
    return any(_VOWEL.search(w) and len(set(w.lower())) > 1 for w in _WORD.findall(text))


def _absorb_neighbours(anchor: dict[str, Any], others: list[dict[str, Any]]) -> bool:
    """Join same-line pieces beside an anchor span ("LOCATION" + "OF", "C" + "BOLT"); True if any joined."""
    joined = False
    for o in list(others):
        a, b = anchor["box"], o["box"]
        ah, bh = a[3] - a[1], b[3] - b[1]
        v_ov = min(a[3], b[3]) - max(a[1], b[1])
        gap = max(b[0] - a[2], a[0] - b[2])
        if v_ov >= 0.5 * min(ah, bh) and gap <= 1.5 * max(ah, bh) and max(ah, bh) <= 1.6 * min(ah, bh):
            left, right = (anchor, o) if a[0] <= b[0] else (o, anchor)
            anchor["text"] = f"{left['text']} {right['text']}"
            anchor["words"] = left["words"] + right["words"]
            anchor["box"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            others.remove(o)
            joined = True
    return joined


_SIGNS = frozenset("+=&/")
REFINE_SCALE = 2


def _keep_word(wd: dict[str, Any]) -> bool:
    if wd["conf"] < MIN_WORD_CONF:
        return False
    return any(ch.isalnum() for ch in wd["text"]) or (wd["text"] in _SIGNS and wd["conf"] >= MIN_LINE_CONF)


def _labels(words: list[dict[str, Any]], v_lines: list[list[float]] | None) -> list[dict[str, Any]]:
    """Confident word-bearing lines, each joined with the short pieces beside it."""
    pieces = group_words_into_spans(words, v_lines=v_lines)
    anchors = [s for s in pieces if s["conf"] >= MIN_LINE_CONF and _has_word(s["text"])]
    pool = list(pieces)
    spans = []
    for sp in anchors:
        if not any(sp is p for p in pool):
            continue  # already joined to an earlier label ("MOUNTING" + "HOLES")
        pool.remove(sp)
        while _absorb_neighbours(sp, pool):
            pass
        spans.append(sp)
    return spans


def _crop_around(box: list[int], w: int, h: int) -> list[int]:
    lh = max(8, box[3] - box[1])
    return [max(0, box[0] - 8 * lh), max(0, box[1] - 2 * lh), min(w, box[2] + 8 * lh), min(h, box[3] + 2 * lh)]


def _merge_boxes(boxes: list[list[int]]) -> list[list[int]]:
    out: list[list[int]] = []
    for b in sorted(boxes):
        b = list(b)
        merged = True
        while merged:
            merged = False
            for o in out:
                if b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3]:
                    out.remove(o)
                    b = [min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3])]
                    merged = True
                    break
        out.append(b)
    return out


def _score(wd: dict[str, Any]) -> float:
    return wd["conf"] * sum(ch.isalnum() for ch in wd["text"])


def _pick_readings(base: list[dict[str, Any]], refined: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge page-scale and double-scale words: where they overlap, keep the more confident, longer reading."""
    out = list(base)
    for wd in refined:
        rivals = [b for b in out if min(b["x2"], wd["x2"]) - max(b["x1"], wd["x1"]) > 0
                  and min(b["y2"], wd["y2"]) - max(b["y1"], wd["y1"]) > 0.3 * min(b["h"], wd["h"])]
        if all(_score(wd) > _score(b) for b in rivals):
            out = [b for b in out if not any(b is r for r in rivals)] + [wd]
    return out


def _ocr_mosaic(masked: np.ndarray, crops: list[list[int]], path: Path, ocr: Any) -> list[dict[str, Any]]:
    """OCR the crops at REFINE_SCALE stacked in one image; words come back in page coordinates."""
    k, gap = REFINE_SCALE, 40
    parts = [Image.fromarray(masked[y1:y2, x1:x2]).resize(((x2 - x1) * k, (y2 - y1) * k), Image.Resampling.LANCZOS)
             for x1, y1, x2, y2 in crops]
    canvas = Image.new("RGB", (max(p.width for p in parts) + 2 * gap, sum(p.height + gap for p in parts) + gap),
                       "white")
    offsets = []
    y = gap
    for p in parts:
        canvas.paste(p, (gap, y))
        offsets.append(y)
        y += p.height + gap
    canvas.save(path, compress_level=1)
    out = []
    for wd in ocr(path):
        cy = 0.5 * (wd["y1"] + wd["y2"])
        for (x1, y1, _x2, _y2), oy, p in zip(crops, offsets, parts, strict=True):
            if oy <= cy < oy + p.height:
                if wd["x1"] <= gap + 2 or wd["x2"] >= gap + p.width - 2 or wd["y1"] <= oy + 2                         or wd["y2"] >= oy + p.height - 2:
                    break  # a word cut by the crop edge: the page-scale reading stays
                bx = [x1 + (wd["x1"] - gap) / k, y1 + (wd["y1"] - oy) / k, x1 + (wd["x2"] - gap) / k,
                      y1 + (wd["y2"] - oy) / k]
                bx = [int(round(v)) for v in bx]
                out.append({**wd, "x1": bx[0], "y1": bx[1], "x2": bx[2], "y2": bx[3],
                            "w": bx[2] - bx[0], "h": bx[3] - bx[1]})
                break
    return out


def ocr_layerless_text(
    png_path: Path,
    native_boxes: list[list[int]],
    tess_exe: Path,
    tess_data: Path,
    *,
    v_lines: list[list[float]] | None = None,
    timeout_seconds: int = 45,
    omp_threads: int | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Spans of text outside the native layer of one page image, each paired with its typography measurement.

    Spans carry `box`, `text`, `conf` and `source`="ocr"; style is applied later from the measurement so the
    page-wide bold baseline is shared with the other OCR spans.
    """
    with Image.open(png_path) as im:
        page_rgb = np.array(im.convert("RGB"))
    masked = page_rgb.copy()
    h, w = masked.shape[:2]
    for x1, y1, x2, y2 in native_boxes:
        masked[max(0, y1 - MASK_PAD):min(h, y2 + MASK_PAD), max(0, x1 - MASK_PAD):min(w, x2 + MASK_PAD)] = 255
    with tempfile.TemporaryDirectory(prefix="luka_layerless_") as tmp:
        img_path = Path(tmp) / "masked.png"
        Image.fromarray(masked).save(img_path, compress_level=1)

        def ocr(path: Path) -> list[dict[str, Any]]:
            # Light-on-dark text sits in native banners (masked out); skipping Tesseract's inverted retry of
            # weak lines saves ~17% with no word lost on the test pages.
            return [wd for wd in run_tesseract_tsv(path, tess_exe, tess_data, psm=11, timeout_seconds=timeout_seconds,
                                                   omp_threads=omp_threads, config=("tessedit_do_invert=0",))
                    if _keep_word(wd)]

        words = ocr(img_path)
        spans = _labels(words, v_lines)
        if spans:
            # Small CAD lettering loses pieces at page scale ("OPTION", "+", the "HOLES" of "R HOLES"):
            # read the surroundings of every label again at double scale, all in one mosaic.
            crops = _merge_boxes([_crop_around(sp["box"], w, h) for sp in spans])
            refined = _ocr_mosaic(masked, crops, Path(tmp) / "mosaic.png", ocr)
            words = _pick_readings(words, refined)
            spans = _labels(words, v_lines)
    if not spans:
        return []
    meas = measure_page_spans(page_rgb, spans)
    out = []
    for sp, m in zip(spans, meas, strict=True):
        sp.pop("words", None)
        sp["source"] = "ocr"
        out.append((sp, m))
    return out
