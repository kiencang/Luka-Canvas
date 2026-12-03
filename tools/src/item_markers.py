"""Cut circled item numbers off the OCR labels they are glued to.

Tesseract's English model has no circled digits: "①Model", "②Bore size" come back as "®Model", "@Bore size".
Left in the span, the marker reaches the translation as a stray symbol and the renderer paints the original
number over. Cut at the blank column after the marker, the label translates cleanly and the marker becomes a
code span the renderer keeps (`keep_ink`), so the printed number stays on the page.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np

from repeat_rules import _gaps, _ink_runs

# One or two look-alikes before a capitalised word; "©" only glued to it ("© Festo" is a real copyright sign).
MARKER_PREFIX = re.compile(r"^(?:[®©@€]{1,2}|[®@€]{1,2} )(?=[A-Z][a-z])")


def split_item_markers(spans: list[dict[str, Any]], gray: np.ndarray) -> list[dict[str, Any]]:
    """Return `spans` with each OCR label that starts with a misread item number cut in two."""
    out: list[dict[str, Any]] = []
    for sp in spans:
        m = MARKER_PREFIX.match(sp.get("text") or "") if sp.get("source") == "ocr" else None
        parts = _cut(sp, m.group(0), gray) if m else None
        out.extend(parts or [sp])
    return out


def _cut(sp: dict[str, Any], prefix: str, gray: np.ndarray) -> list[dict[str, Any]] | None:
    marker = prefix.strip()
    if (sp.get("style") or {}).get("rotate", 0):
        return None
    x1, y1, x2, y2 = sp["box"]
    runs = _ink_runs(gray, sp["box"])
    if runs is None:
        return None
    ink, ix1, _ix2 = runs
    gaps = [g for g in _gaps(ink, x1) if g[0] > ix1]
    if not gaps:
        return None
    # Always one ring, even where the OCR returned two symbols for it ("@®Magnet" is "④Magnet"): the ring is
    # one connected glyph, so the first blank run ends it. A ring is as wide as it is tall; a letter misread as
    # the symbol ("S" of "Stroke") is much narrower.
    gap = gaps[0]
    sub = gray[max(0, y1):y2, max(0, x1):x2]
    dark = np.abs(sub - np.median(sub)) > 40
    rows = np.nonzero(dark[:, ix1 - x1:gap[0] - x1].any(axis=1) & (dark.mean(axis=1) < 0.6))[0]
    if rows.size == 0:
        return None
    ring_w, ring_h = gap[0] - ix1, rows[-1] - rows[0] + 1
    if not 0.8 * ring_h <= ring_w <= 1.25 * ring_h:
        return None
    h = y2 - y1
    label = sp["text"][len(prefix):]
    if x2 - gap[1] < 0.3 * h * len(label):
        return None
    mark = {**sp, "box": [x1, y1, gap[0], y2], "text": marker, "likely_keep": True, "keep_ink": True}
    rest = {**sp, "box": [gap[1], y1, x2, y2], "text": label}
    return [mark, rest]
