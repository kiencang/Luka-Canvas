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
"""

from __future__ import annotations

import unicodedata
from typing import Any

_ITEM_OPTIONS = (
    "bold", "align", "valign", "size", "min_size", "color", "bg_mode", "expand", "multiline", "paragraph", "justify",
)


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(text or "")).split())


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
    # Longer (multi-line) keys first so "Single\nacting" is not eaten by a rule for "acting"
    for key in sorted(rules, key=lambda k: (-len([ln for ln in k.split("\n") if ln.strip()]), -len(k))):
        spec = rules[key] if isinstance(rules[key], dict) else {"text": rules[key]}
        lines =[_norm(ln) for ln in key.split("\n") if _norm(ln)]
        if not lines:
            continue
        free = [sp for sp in candidates if sp["id"] not in used]
        stacks = _chain(lines, free, used) if len(lines) > 1 else [
            [sp] for sp in free if _norm(sp["text"]) == lines[0]
        ]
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
