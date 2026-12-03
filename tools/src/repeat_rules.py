"""Repeat rules: translate every recurring source label once instead of writing one item per occurrence.

A rule maps the *source text* of a label to its Vietnamese text and is applied to every source span (or
stack of lines) that matches and that no explicit item already claims.

```json
{"repeat": {"Without magnet": "Không nam châm", "Single\\nacting": "Tác động\\nđơn"},
 "items": [...]}
```

* A key with several lines (``\\n``) matches that many vertically stacked spans of one cell; its text is
  usually broken over the same number of lines.
* The value is a string, or an object with ``text`` plus any item option (``bold``, ``align``, ``size``...).
* Rules live in the page JSON (``repeat``) and/or in ``work\\repeat.json`` (shared by every page; the page's own
  rule wins for the same key).

Matching is tolerant of what OCR does to short labels: spaces and dots may be missing or extra ("CB: CBtype",
"Thruhole"), a glyph or two of a longer label may be misread ("AB+8troke", "AtStroke"), and a one-line key also matches a row of adjacent spans ("Without" + "magnet"). With the page image,
`split_embedded_labels` also translates a key that sits inside a longer span between codes and numbers
("M4x0.7 Thru.hole:Φ3.4"): the span is cut at the blank columns around the label, so the codes keep their pixels.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from typing import Any

import numpy as np

_ITEM_OPTIONS = (
    "bold", "align", "valign", "size", "min_size", "color", "bg_mode", "expand", "multiline", "paragraph", "justify",
)


@functools.lru_cache(maxsize=8192)
def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


def _squash(text: str) -> str:
    return re.sub(r"[\s.]", "", text)


def _loose(key: str) -> str:
    """Regex for `key` where OCR may drop or add spaces and drop dots."""
    out = []
    for ch in key:
        if ch.isspace():
            out.append(r"\s*")
        elif ch == ".":
            out.append(r"[.\s]?")
        else:
            out.append(re.escape(ch))
    return "".join(out)


@functools.lru_cache(maxsize=2048)
def _loose_re(key: str) -> re.Pattern[str]:
    return re.compile(_loose(key))


# Glyphs Tesseract mistakes for one another on small catalog labels: key character -> what OCR may print.
_SLIPS = {
    "S": "58$", "s": "58", "O": "0", "o": "0", "B": "8", "Z": "2", "G": "6", "l": "1I|i", "I": "1l|", "i": "l1",
    "+": "t4", "t": "+",
}


def _ocr_slip(key: str, text: str) -> bool:
    """`text` is `key` with a glyph or two misread ("AB+8troke", "AtStroke"); short keys never qualify."""
    k, t = _squash(key), _squash(text)
    if len(k) != len(t) or sum(ch.isalpha() for ch in k) < 4:
        return False
    diffs = [(a, b) for a, b in zip(k, t, strict=True) if a != b]
    return 0 < len(diffs) <= (2 if len(k) >= 14 else 1) and all(b in _SLIPS.get(a, "") for a, b in diffs)


def _matches(key: str, text: str) -> bool:
    return text == key or _loose_re(key).fullmatch(text) is not None or _ocr_slip(key, text)


def _row_chains(key: str, free: list[dict[str, Any]], used: set[str]) -> list[list[dict[str, Any]]]:
    """Rows of 2-4 adjacent spans (left to right, same line) whose joined text matches a one-line key with a space."""
    target = _squash(key)
    found: list[list[dict[str, Any]]] = []
    taken: set[str] = set()
    for first in sorted(free, key=lambda s: (s["box"][1], s["box"][0])):
        sq = _squash(_norm(first["text"]))
        if not sq or not target.startswith(sq) or sq == target or first["id"] in used | taken:
            continue
        chain = [first]
        while len(chain) < 4:
            prev = chain[-1]
            ph = max(1, prev["box"][3] - prev["box"][1])
            nxt = None
            for cand in free:
                if cand["id"] in used or cand["id"] in taken or cand in chain:
                    continue
                gap = cand["box"][0] - prev["box"][2]
                ch = max(1, cand["box"][3] - cand["box"][1])
                vov = min(prev["box"][3], cand["box"][3]) - max(prev["box"][1], cand["box"][1])
                if -2 <= gap <= 1.5 * ph and vov >= 0.6 * min(ph, ch) and (nxt is None or cand["box"][0] < nxt["box"][0]):
                    nxt = cand
            if nxt is None:
                break
            chain.append(nxt)
            joined = " ".join(_norm(sp["text"]) for sp in chain)
            if _matches(key, joined):
                found.append(chain)
                taken.update(sp["id"] for sp in chain)
                break
            if not target.startswith(_squash(joined)):
                break
    return found


def _clean_rules(raw: Any, origin: str, errors: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        errors.append(f"ERROR: {origin} (INVALID_REPEAT): 'repeat' must be an object mapping source text to translation")
        return out
    for key, val in raw.items():
        spec = val if isinstance(val, dict) else {"text": val}
        text = spec.get("text")
        if not isinstance(key, str) or not key.strip() or not isinstance(text, str) or not text.strip():
            errors.append(f"ERROR: {origin} (INVALID_REPEAT): rule {key!r} needs a non-empty source text and translation")
            continue
        out[key] = spec
    return out


def merge_rules(
    shared: Any,
    page: Any,
    errors: list[str],
    page_no: int,
) -> dict[str, Any]:
    """Merge shared (`work\\repeat.json`) and page rules; page rules win for identical keys."""
    rules = _clean_rules(shared, "repeat.json", errors)
    rules.update(_clean_rules(page, f"page {page_no} repeat", errors))
    return rules


def _chain(
    lines: list[str],
    candidates: list[dict[str, Any]],
    used: set[str],
) -> list[list[dict[str, Any]]]:
    """Find disjoint stacks of spans whose texts equal `lines` (top to bottom, same column)."""
    found: list[list[dict[str, Any]]] = []
    taken: set[str] = set()
    by_text: dict[str, list[dict[str, Any]]] = {}
    for sp in candidates:
        by_text.setdefault(_norm(sp["text"]), []).append(sp)
    for first in sorted(by_text.get(lines[0], []), key=lambda s: (s["box"][1], s["box"][0])):
        if first["id"] in used or first["id"] in taken:
            continue
        stack = [first]
        ok = True
        for want in lines[1:]:
            prev = stack[-1]
            ph = max(1, prev["box"][3] - prev["box"][1])
            nxt = None
            for cand in by_text.get(want, []):
                if cand["id"] in used or cand["id"] in taken or cand in stack:
                    continue
                gap = cand["box"][1] - prev["box"][3]
                overlap = min(prev["box"][2], cand["box"][2]) - max(prev["box"][0], cand["box"][0])
                narrow = max(1, min(prev["box"][2] - prev["box"][0], cand["box"][2] - cand["box"][0]))
                if -0.4 * ph <= gap <= 1.6 * ph and overlap >= 0.3 * narrow:
                    if nxt is None or cand["box"][1] < nxt["box"][1]:
                        nxt = cand
            if nxt is None:
                ok = False
                break
            stack.append(nxt)
        if ok:
            found.append(stack)
            taken.update(sp["id"] for sp in stack)
    return found


def expand_repeat_rules(
    rules: dict[str, Any],
    spans: list[dict[str, Any]],
    claimed: set[str],
    first_index: int = 1,
) -> list[dict[str, Any]]:
    """Turn repeat rules into ordinary translation items over the still-unclaimed source spans."""
    if not rules:
        return []
    used = set(claimed)
    candidates = [sp for sp in spans if _norm(sp.get("text", ""))]
    items: list[dict[str, Any]] = []
    n = first_index
    # Longer (multi-line) keys first so "Single\nacting" is not eaten by a rule for "acting". Every exact match is
    # taken before any OCR-tolerant one, so "A+Stroke" keeps its own rule rather than the looser "A+ Stroke".
    order = sorted(rules, key=lambda k: (-len([ln for ln in k.split("\n") if ln.strip()]), -len(k)))
    for loose, key in [(False, k) for k in order] + [(True, k) for k in order]:
        spec = rules[key] if isinstance(rules[key], dict) else {"text": rules[key]}
        lines =[_norm(ln) for ln in key.split("\n") if _norm(ln)]
        if not lines:
            continue
        free = [sp for sp in candidates if sp["id"] not in used]
        if len(lines) > 1:
            if loose:
                continue
            stacks = _chain(lines, free, used)
        elif not loose:
            stacks = [[sp] for sp in free if _norm(sp["text"]) == lines[0]]
        else:
            stacks = [[sp] for sp in free if _matches(lines[0], _norm(sp["text"]))]
            if " " in lines[0]:
                single = {sp["id"] for st in stacks for sp in st}
                stacks += _row_chains(lines[0], [sp for sp in free if sp["id"] not in single], used)
        for stack in stacks:
            item: dict[str, Any] = {
                "id": f"RP{n}",
                "span_ids": [sp["id"] for sp in stack],
                "text": spec["text"],
            }
            for opt in _ITEM_OPTIONS:
                if opt in spec:
                    item[opt] = spec[opt]
            if "\n" in spec["text"] and "multiline" not in item:
                item["multiline"] = True
            items.append(item)
            used.update(sp["id"] for sp in stack)
            n += 1
    return items


# ----------------------------------------------------------------------------------------------- labels inside spans
_NARROW = set(".,:;'`|!ilIj1()[]{}\"")
_SEMI = set("frt -/")
_WIDE = set("mwMW@%")
_WORD = re.compile(r"[A-Za-z]{3,}")
_SEP_AFTER = set(":;<>=≤≥(/")
_SEP_BEFORE = set(":;<>=≤≥)/+")


def _char_w(ch: str) -> float:
    if ch in _NARROW:
        return 0.45
    if ch in _SEMI:
        return 0.6
    if ch in _WIDE:
        return 1.4
    return 1.15 if ch.isupper() else 1.0


def _ink_runs(gray: np.ndarray, box: list[int]) -> tuple[np.ndarray, int, int] | None:
    """Per-column ink flags inside `box`, plus the first and last inked column (absolute x)."""
    x1, y1, x2, y2 = box
    sub = gray[max(0, y1):y2, max(0, x1):x2]
    if sub.size == 0:
        return None
    dark = np.abs(sub - np.median(sub)) > 40
    dark = dark[dark.mean(axis=1) < 0.6]  # drop table rules running through the span box
    if dark.size == 0:
        return None
    ink = dark.any(axis=0)
    cols = np.nonzero(ink)[0]
    if cols.size == 0:
        return None
    return ink, x1 + int(cols[0]), x1 + int(cols[-1]) + 1


def _gaps(ink: np.ndarray, x0: int) -> list[tuple[int, int]]:
    """Interior blank column runs (absolute [start, end) x)."""
    out = []
    n = len(ink)
    i = 0
    while i < n:
        if ink[i]:
            i += 1
            continue
        j = i
        while j < n and not ink[j]:
            j += 1
        if 0 < i and j < n:
            out.append((x0 + i, x0 + j))
        i = j
    return out


def _cut(gaps: list[tuple[int, int]], est: float, unit: float, word_gap: bool) -> tuple[int, int] | None:
    """Blank run where to cut near `est`. At a word space take the widest run nearby (a space is wider than the
    gaps inside "1.75"); between glued characters take the nearest run."""
    if word_gap:
        near = [g for g in gaps if abs((g[0] + g[1]) / 2.0 - est) <= 1.6 * unit]
        if near:
            return max(near, key=lambda g: (g[1] - g[0], -abs((g[0] + g[1]) / 2.0 - est)))
        return None
    near = [g for g in gaps if abs((g[0] + g[1]) / 2.0 - est) <= 0.9 * unit]
    return min(near, key=lambda g: abs((g[0] + g[1]) / 2.0 - est)) if near else None


def split_embedded_labels(
    rules: dict[str, Any],
    spans: list[dict[str, Any]],
    claimed: set[str],
    gray: np.ndarray,
    first_index: int = 1,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Translate a one-line key that sits inside a longer unclaimed span between codes and numbers.

    Only when the key is a real word (3+ letters), is not glued to other letters, and the rest of the span holds no
    other English word (so "F+Stroke+Adjustable" is never half translated). The span is cut at the blank pixel
    columns around the label; when no clean cut exists the span is left alone. Returns {parent id: sub-spans} (the
    parent is replaced by them: prefix / label / suffix, ids `<id>a`, `<id>b`, `<id>c`) and the new items.
    """
    keys = sorted((k for k in rules if "\n" not in k.strip() and _WORD.search(k)), key=lambda k: -len(k))
    pats = [(k, re.compile(r"(?<![A-Za-z])" + _loose(_norm(k)) + r"(?![A-Za-z])")) for k in keys]
    splits: dict[str, list[dict[str, Any]]] = {}
    items: list[dict[str, Any]] = []
    n = first_index
    for sp in spans:
        if sp["id"] in claimed or (sp.get("style") or {}).get("rotate", 0):
            continue
        text = _norm(sp.get("text", ""))
        for key, pat in pats:
            m = pat.search(text)
            if m is None or (m.start() == 0 and m.end() == len(text)):
                continue
            before, label, after = text[:m.start()], text[m.start():m.end()], text[m.end():]
            if _WORD.search(before) or _WORD.search(after):
                break
            # the label must be set off from the codes by a space or a separator sign; glued to anything else the
            # OCR may have dropped a character right at the cut ("[Note1]" read as "[Note]")
            if (before and not (before[-1].isspace() or before[-1] in _SEP_BEFORE)) or (
                after and not (after[0].isspace() or after[0] in _SEP_AFTER)
            ):
                break
            runs = _ink_runs(gray, sp["box"])
            if runs is None:
                break
            ink, ix1, ix2 = runs
            weights = [_char_w(c) for c in text]
            unit = (ix2 - ix1) / max(1e-6, sum(weights))
            gaps = _gaps(ink, sp["box"][0])
            cut_l = cut_r = None
            if before.strip():
                cut_l = _cut(gaps, ix1 + unit * sum(weights[:m.start()]), unit, before != before.rstrip())
                if cut_l is None:
                    break
            if after.strip():
                cut_r = _cut(gaps, ix1 + unit * sum(weights[:m.end()]), unit, after != after.lstrip())
                if cut_r is None:
                    break
                # keep a narrow separator glued to the label (":" in "Thru.hole:Φ3.4") on the code side
                k = gaps.index(cut_r)
                if after[0] in ":;,." and k > 0 and cut_r[0] - gaps[k - 1][1] <= 0.6 * unit:
                    cut_r = gaps[k - 1]
            # sanity: the prefix and the label must take about the width their characters need, else the cut is
            # in the wrong place (never risk erasing a digit of the code)
            if cut_l:
                want = unit * sum(weights[:len(before.rstrip())])
                if not 0.7 * want <= cut_l[0] - ix1 <= 1.35 * want + 2:
                    break
            lx1 = cut_l[1] if cut_l else ix1
            lx2 = cut_r[0] if cut_r else ix2
            if lx2 - lx1 < 4:
                break
            # the erased part may hold no more glyphs than the key has characters (OCR may drop the key's dot): more
            # means a code character the OCR missed ("Thru.hole:Φ6.8" read as "Thruhole:6.8", "[Note1]" as
            # "[Note]") would be erased with the label
            glyphs = sum(1 for a, _ in gaps if lx1 < a < lx2) + 1
            if glyphs > len(re.sub(r"\s", "", key)):
                break
            # the freed room must hold the translation at about the smallest size the renderer accepts
            spec = rules[key] if isinstance(rules[key], dict) else {"text": rules[key]}
            size = float((sp.get("style") or {}).get("size_px") or (sp["box"][3] - sp["box"][1]))
            longest = max((len(ln) for ln in str(spec["text"]).split("\n")), default=0)
            if lx2 - lx1 < 0.55 * 0.5 * size * longest:
                break
            y1, y2 = sp["box"][1], sp["box"][3]
            parts: list[dict[str, Any]] = []
            if cut_l:
                parts.append({**sp, "id": f"{sp['id']}a", "box": [sp["box"][0], y1, cut_l[0], y2], "text": before.strip()})
            label_span = {**sp, "id": f"{sp['id']}b", "box": [lx1, y1, lx2, y2], "text": label}
            parts.append(label_span)
            if cut_r:
                parts.append({**sp, "id": f"{sp['id']}c", "box": [cut_r[1], y1, sp["box"][2], y2], "text": after.strip()})
            for part in parts:
                part["split_from"] = sp["id"]  # the renderer keeps the code parts as barriers, whatever they hold
            splits[sp["id"]] = parts
            item: dict[str, Any] = {"id": f"RP{n}", "span_ids": [label_span["id"]], "text": spec["text"]}
            for opt in _ITEM_OPTIONS:
                if opt in spec:
                    item[opt] = spec[opt]
            # the code beside the label decides where it sits, whatever the rule says for the stand-alone label:
            # glued to the separator that follows ("Lỗ xuyên:Φ3.4") or to the code before it
            if after and not after[0].isspace():
                item["align"] = "right"
            elif before and not before[-1].isspace():
                item["align"] = "left"
            items.append(item)
            n += 1
            break
    return splits, items
