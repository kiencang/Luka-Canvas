"""Quality filters for source spans: OCR noise / duplicates (searchable layer) and untranslated-English hints."""

from __future__ import annotations

import re
from typing import Any

# OCR confidence below which a span is never worth embedding as searchable text.
_OCR_HARD_FLOOR = 30.0
# Below this confidence only spans that look like real tokens (enough alphanumerics, a digit) survive.
_OCR_SOFT_FLOOR = 60.0
# Confidence needed before an untouched OCR span may be reported as "forgotten English".
_HINT_MIN_OCR_CONF = 70.0

_WORD_RE = re.compile(r"[A-Za-z]+")
_LONG_WORD_RE = re.compile(r"[A-Za-z]{8,}")
_CTRL_RE =re.compile(r"[\x00-\x1f]")
_URL_RE = re.compile(r"(https?://|www\.|@\w+\.\w+)", re.IGNORECASE)
# Short lowercase tokens that are legitimately kept as-is in technical documents.
_KEEP_WORDS = frozenset({"mm", "cm", "kg", "min", "max", "rpm", "bar", "psi", "mpa", "kpa", "dia", "std", "ref", "pcs"})


def _norm(text: str) -> str:
    return " ".join(str(text or "").split())


def is_noise_span(sp: dict[str, Any]) -> bool:
    """True for OCR spans that are almost certainly speckle read as letters (drawing/photo clutter)."""
    if sp.get("source") != "ocr":
        return False
    conf = sp.get("conf")
    if conf is None:
        return False
    text = _norm(sp.get("text", ""))
    if not text or "�" in text:
        return True
    alnum = sum(ch.isalnum() for ch in text)
    digits = sum(ch.isdigit() for ch in text)
    if alnum == 0:
        return True  # bare punctuation / rule fragments ("|", "{", "/ |")
    box = sp.get("box") or (0, 0, 0, 0)
    width, height = max(1, box[2] - box[0]), max(1, box[3] - box[1])
    if digits == 0 and len(text) <= 3:
        # A lone letter or two-three letters is rarely real unless OCR is very sure and the box is sane.
        if conf < 90.0 or width < 0.6 * height or width / len(text) > 60.0:
            return True
    if digits == 0 and conf < 75.0 and all(len(tok) <= 3 for tok in text.split()):
        return True  # fragments such as "of yd", "ANY NY"
    if alnum == 1 and digits == 1 and conf < 70.0:
        return True  # a lone low-confidence digit
    # Light text on a coloured banner OCRs at very low confidence yet is real: a long unbroken letter run
    # ("Applicablelseries") is not speckle, whereas speckle yields short fragments.
    if conf >= 15.0 and _LONG_WORD_RE.search(text):
        return False
    if conf < _OCR_HARD_FLOOR:
        # Genuine multi-digit dimensions occasionally OCR at low confidence; keep those.
        return not (digits >= 2 and conf >= 15.0)
    if conf < _OCR_SOFT_FLOOR:
        if alnum / max(1, len(text)) < 0.6:
            return True
        if digits == 0 and alnum <= 3:
            return True
        if digits == 0 and conf < 45.0:
            return True
    return False


def _iou(a: list[int], b: list[int]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(area_a + area_b - inter)


def searchable_untouched(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Spans worth re-embedding as hidden searchable text: no OCR noise, no stacked duplicates."""
    kept: list[dict[str, Any]] = []
    for sp in spans:
        if is_noise_span(sp):
            continue
        text = _norm(sp.get("text", ""))
        if not text:
            continue
        if any(_norm(k.get("text", "")) == text and _iou(k["box"], sp["box"]) >= 0.6 for k in kept):
            continue
        kept.append(sp)
    return kept


def looks_untranslated_english(sp: dict[str, Any]) -> bool:
    """Heuristic: the span carries a real English word (>=3 letters with lowercase), not a code or number."""
    if sp.get("likely_keep") or is_noise_span(sp):
        return False
    if sp.get("source") == "ocr" and float(sp.get("conf") or 0.0) < _HINT_MIN_OCR_CONF:
        return False
    text = _norm(_CTRL_RE.sub(" ", str(sp.get("text", ""))))
    # Formulas and conditions ("V GS =0 V", "C iss") are symbols, not prose.
    if not text or "=" in text or _URL_RE.search(text):
        return False
    tokens = _WORD_RE.findall(text)
    for idx, tok in enumerate(tokens):
        if tok.lower() in _KEEP_WORDS or not any(ch.islower() for ch in tok):
            continue
        # A word right after a lone letter is a subscript ("C iss", "t d(on)"), not English.
        if idx > 0 and len(tokens[idx - 1]) == 1:
            continue
        # Short all-lowercase fragments ("aaa", "iss") are symbols; Titlecase 3-letter words ("Rev", "Max") count.
        if len(tok) >= 4 or (len(tok) == 3 and tok[0].isupper()):
            return True
    return False


def untranslated_hints(spans: list[dict[str, Any]], limit: int = 12) -> tuple[list[tuple[str, str]], int]:
    """Return up to `limit` (id, text) pairs plus the total count of spans that look like forgotten English."""
    hits = [(str(sp["id"]), _norm(sp.get("text", ""))) for sp in searchable_untouched(spans) if looks_untranslated_english(sp)]
    return hits[:limit], len(hits)
