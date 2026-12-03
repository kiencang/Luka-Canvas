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
        Image.fromarray(masked).save(img_path)
        words = run_tesseract_tsv(img_path, tess_exe, tess_data, psm=11, timeout_seconds=timeout_seconds,
                                  omp_threads=omp_threads)
    words = [wd for wd in words if wd["conf"] >= MIN_WORD_CONF and any(ch.isalnum() for ch in wd["text"])]
    pieces = group_words_into_spans(words, v_lines=v_lines)
    spans = [s for s in pieces if s["conf"] >= MIN_LINE_CONF and _has_word(s["text"])]
    others = [s for s in pieces if not any(s is a for a in spans)]
    for sp in spans:
        while _absorb_neighbours(sp, others):
            pass
    if not spans:
        return []
    meas = measure_page_spans(page_rgb, spans)
    out = []
    for sp, m in zip(spans, meas, strict=True):
        sp.pop("words", None)
        sp["source"] = "ocr"
        out.append((sp, m))
    return out
