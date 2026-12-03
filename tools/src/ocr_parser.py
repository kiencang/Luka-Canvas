"""Tesseract TSV OCR runner and table/column-aware word-to-span grouper."""

from __future__ import annotations

import csv
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from layout_barriers import has_vertical_barrier_between

_NUM_OR_CODE_RE = re.compile(
    r"^(?:[-+±~]?\d+(?:[.,/×xX:\-]\d+)*(?:\s*(?:mm|cm|m|MPa|kPa|Pa|bar|N|kg|g|°C|µm|um|%|Hz|V|A|W|psi))?"
    r"|(?:NPT|PT|Rc|Rp|M|G|R)\d+(?:[.,/]\d+)?(?:x\d+(?:[.,]\d+)?)?"
    r"|[A-Z]{1,4}-[A-Z0-9][A-Z0-9\-/]*|[A-Z]{1,4}\d+[A-Z0-9\-/]*"
    r"|[A-Z]{1,5}(?:/[A-Z]{1,5})?|[ΦØ]\d+(?:[.,]\d+)?)$"
)
_COMMON_SHORT_WORDS = frozenset({"NO", "YES", "OR", "AND", "THE", "FOR", "ALL", "ADD", "NEW", "OLD", "TOP", "END", "OUT", "IN", "ON", "OFF", "MIN", "MAX", "TYPE", "ITEM", "NOTE", "UNIT", "BODY", "HOLE", "SIZE", "ROD", "AIR", "OIL"})


def is_likely_keep(text: str) -> bool:
    """Heuristic hint that a span is pure measurement, thread spec, single-char mark, or product code."""
    t = text.strip()
    if not t:
        return True
    if len(t) == 1:
        return True
    if not any(ch.isalpha() for ch in t):
        return True
    if t.upper() in _COMMON_SHORT_WORDS:
        return False
    return bool(_NUM_OR_CODE_RE.match(t))


def find_tesseract_bin(project_root: Path | None = None) -> tuple[Path, Path]:
    """Locate portable tesseract.exe and its tessdata directory (source checkout or PyInstaller bundle)."""
    import sys

    candidates: list[Path] = []
    if project_root is not None:
        candidates.append(project_root / "tools" / "bin" / "tesseract")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", exe_dir))
        candidates.extend([
            meipass / "bin" / "tesseract",
            exe_dir / "bin" / "tesseract",
            exe_dir.parent / "bin" / "tesseract",
        ])
    here = Path(__file__).resolve().parent
    candidates.extend([
        here.parent / "bin" / "tesseract",
        here / "bin" / "tesseract",
    ])
    for d in candidates:
        exe = d / "tesseract.exe"
        td = d / "tessdata"
        if exe.is_file() and (td / "eng.traineddata").is_file():
            return exe, td
    raise FileNotFoundError(
        "Portable tesseract.exe / tessdata/eng.traineddata not found in tools\\bin\\tesseract."
    )


def run_tesseract_tsv(
    image_path: Path,
    tesseract_exe: Path,
    tessdata_dir: Path,
    *,
    psm: int = 11,
    lang: str = "eng",
    timeout_seconds: int = 45,
    omp_threads: int | None = None,
    config: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Run tesseract.exe on `image_path` and return parsed level-5 word boxes (`config`: extra "name=value")."""
    env = os.environ.copy()
    env["TESSDATA_PREFIX"] = str(tessdata_dir)
    if omp_threads is not None and omp_threads >= 1:
        env["OMP_THREAD_LIMIT"] = str(omp_threads)
    with tempfile.TemporaryDirectory(prefix="luka_tess_") as tmp:
        out_base = Path(tmp) / "ocr"
        cmd = [
            str(tesseract_exe),
            str(image_path),
            str(out_base),
            "--tessdata-dir",
            str(tessdata_dir),
            "-l",
            lang,
            "--psm",
            str(psm),
            "-c",
            "tessedit_create_tsv=1",
            "-c",
            "tessedit_create_txt=0",
        ]
        for opt in config:
            cmd += ["-c", opt]
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
        tsv_path = Path(f"{out_base}.tsv")
        if proc.returncode != 0 or not tsv_path.is_file():
            raise RuntimeError(f"Tesseract failed (exit={proc.returncode}): {proc.stderr.strip()}")
        return parse_tsv_words(tsv_path)


def parse_tsv_words(tsv_path: Path) -> list[dict[str, Any]]:
    """Parse level-5 valid word boxes from a Tesseract TSV file (QUOTE_NONE avoids swallowing rows on inch `\"`)."""
    words: list[dict[str, Any]] = []
    with open(tsv_path, encoding="utf-8", errors="replace", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row.get("level") != "5":
                continue
            txt = (row.get("text") or "").strip()
            if not txt:
                continue
            try:
                conf = float(row.get("conf", -1))
                x, y = int(row["left"]), int(row["top"])
                w, h = int(row["width"]), int(row["height"])
            except (ValueError, KeyError):
                continue
            if conf < 0 or w <= 0 or h <= 0:
                continue
            # Filter huge non-text noise boxes or zero-confidence single punctuation artifacts
            if w > 900 and h > 220:
                continue
            if conf < 20 and len(txt) <= 2 and not any(ch.isalnum() for ch in txt):
                continue
            words.append({
                "x1": x,
                "y1": y,
                "x2": x + w,
                "y2": y + h,
                "w": w,
                "h": h,
                "conf": conf,
                "text": txt,
                "block": int(row.get("block_num", 0)),
                "par": int(row.get("par_num", 0)),
                "line": int(row.get("line_num", 0)),
            })
    return words


def _touches_vertical_barrier(w: dict[str, Any], v_barriers: list[list[float]]) -> bool:
    """True when a thin pipe/bracket OCR artifact sits right on top of a vertical vector border."""
    cx = 0.5 * (w["x1"] + w["x2"])
    for vx, vy0, _, vy1 in v_barriers:
        if abs(cx - vx) <= 5.0 and min(w["y2"], vy1) - max(w["y1"], vy0) >= 0.3 * w["h"]:
            return True
    return False


def _pipe_rule(cx: float, w: dict[str, Any], v_barriers: list[list[float]], snap: float = 8.0) -> list[float]:
    """Virtual vertical rule for an OCR '|' at x=cx, snapped onto a real vector rule close by."""
    best = None
    for vx, vy0, _, vy1 in v_barriers:
        if abs(vx - cx) <= snap and min(w["y2"], vy1) - max(w["y1"], vy0) >= 0.3 * w["h"]:
            if best is None or abs(vx - cx) < abs(best - cx):
                best = vx
    x = float(best if best is not None else cx)
    return [round(x, 1), float(w["y1"]), round(x, 1), float(w["y2"])]


def _split_at_pipes(w: dict[str, Any], txt: str, v_barriers: list[list[float]]) -> list[dict[str, Any]]:
    """Cut an OCR word at each embedded '|' (a table rule read as a glyph); register the cuts as rules."""
    n = len(txt)
    width = max(1.0, float(w["x2"] - w["x1"]))
    char_w = width / n
    cuts: list[float] = []
    for i, ch in enumerate(txt):
        if ch == "|":
            rule = _pipe_rule(w["x1"] + (i + 0.5) * char_w, w, v_barriers, snap=max(8.0, 1.5 * char_w))
            v_barriers.append(rule)
            cuts.append(rule[0])
    out: list[dict[str, Any]] = []
    pieces = txt.split("|")
    for k, piece in enumerate(pieces):
        text = piece.strip()
        if not text:
            continue
        x1 = w["x1"] if k == 0 else int(cuts[k - 1] + 2)
        x2 = w["x2"] if k == len(pieces) - 1 else int(cuts[k] - 2)
        if x2 <= x1:
            continue
        out.append({**w, "x1": x1, "x2": x2, "w": x2 - x1, "text": text})
    return out


def group_words_into_spans(
    words: list[dict[str, Any]],
    v_lines: list[list[float]] | None = None,
) -> list[dict[str, Any]]:
    """Group word boxes into same-line phrase spans without `y // 10` quantization artifacts.

    Respects vertical table rules (`v_lines`) and font height compatibility so adjacent table cells
    or neighboring icons/leader lines never merge into one text span.
    """
    if not words:
        return []
    v_barriers = list(v_lines or [])
    # 1. Drop thin vertical-border artifacts. Tesseract reads a table rule crossing a text line as '|'
    # (often wider than the rule itself, and on scans there is no vector rule at all), so every '|' is
    # treated as a cell separator: pure-pipe tokens become virtual vertical rules, and words with an
    # embedded pipe ("sizeltem|", "|30.5|3.5/29|") are cut at the pipe into separate words.
    cleaned_words: list[dict[str, Any]] = []
    for w in words:
        txt = w["text"].strip()
        if not txt:
            continue
        if set(txt) <= {"|"}:
            v_barriers.append(_pipe_rule(0.5 * (w["x1"] + w["x2"]), w, v_barriers))
            continue
        if set(txt) <= set("[]!Il") and w["w"] <= 14 and _touches_vertical_barrier(w, v_barriers):
            continue
        # Drop suspicious low-confidence tall graphic noise (e.g. leader line / CAD edge read as letters)
        if w["h"] > 95 and w["conf"] < 65:
            continue
        if "|" in txt:
            cleaned_words.extend(_split_at_pipes(w, txt, v_barriers))
            continue
        cleaned_words.append(w)

    # 2. Group into height-consistent visual lines using median center-Y and median height
    ordered = sorted(cleaned_words, key=lambda w: (w["y1"] + 0.5 * w["h"], w["x1"]))
    visual_lines: list[list[dict[str, Any]]] = []
    for w in ordered:
        w_cy = w["y1"] + 0.5 * w["h"]
        placed = False
        for line in reversed(visual_lines[-16:]):
            hs = sorted(item["h"] for item in line)
            med_h = hs[len(hs) // 2]
            if max(w["h"], med_h) > 2.0 * min(w["h"], med_h):
                continue
            ys1 = sorted(item["y1"] for item in line)
            ys2 = sorted(item["y2"] for item in line)
            med_y1, med_y2 = ys1[len(ys1) // 2], ys2[len(ys2) // 2]
            l_cy = 0.5 * (med_y1 + med_y2)
            ov = min(w["y2"], med_y2) - max(w["y1"], med_y1)
            if ov >= 0.45 * min(w["h"], med_h) and abs(w_cy - l_cy) <= 0.55 * max(w["h"], med_h):
                line.append(w)
                placed = True
                break
        if not placed:
            visual_lines.append([w])

    # 3. Sort lines top-to-bottom and split left-to-right at gaps, vertical table rules, or height jumps
    visual_lines.sort(key=lambda ln: min(item["y1"] for item in ln))
    spans: list[dict[str, Any]] = []
    for line in visual_lines:
        line.sort(key=lambda w: w["x1"])
        cur: dict[str, Any] | None = None
        for w in line:
            if cur is not None:
                gap = w["x1"] - cur["x2"]
                ref_h = max(cur["h_max"], w["h"])
                min_h = max(1, min(cur["h_min"], w["h"]))
                max_gap = max(18.0, ref_h * 1.15)
                y_top = min(cur["y1"], w["y1"])
                y_bot = max(cur["y2"], w["y2"])
                cur_cy = 0.5 * (cur["y1"] + cur["y2"])
                w_cy = 0.5 * (w["y1"] + w["y2"])
                blocked = has_vertical_barrier_between(cur["x2"], w["x1"], y_top, y_bot, v_barriers)
                height_ok = ref_h <= 1.9 * min_h and abs(cur_cy - w_cy) <= 0.6 * ref_h
                both_numeric = is_likely_keep(cur["text"]) and is_likely_keep(w["text"]) and gap > max(10.0, ref_h * 0.6)
                if not blocked and height_ok and not both_numeric and -8 <= gap <= max_gap:
                    cur["x1"] = min(cur["x1"], w["x1"])
                    cur["y1"] = y_top
                    cur["x2"] = max(cur["x2"], w["x2"])
                    cur["y2"] = y_bot
                    cur["h_max"] = ref_h
                    cur["h_min"] = min_h
                    cur["text"] = f"{cur['text']} {w['text']}"
                    cur["confs"].append(w["conf"])
                    cur["words"].append([w["x1"], w["y1"], w["x2"], w["y2"], w["text"]])
                    continue
                spans.append(_finalize_span(cur))
            cur = {
                "x1": w["x1"],
                "y1": w["y1"],
                "x2": w["x2"],
                "y2": w["y2"],
                "h_max": w["h"],
                "h_min": w["h"],
                "text": w["text"],
                "confs": [w["conf"]],
                "words": [[w["x1"], w["y1"], w["x2"], w["y2"], w["text"]]],
            }
        if cur is not None:
            spans.append(_finalize_span(cur))

    return spans


# Tesseract's English model has no "Ø": it reads the diameter sign as "®" or "©" ("Thru.hole:®5.2", "®CD").
# (not a copyright year: "©2020")
_DIAMETER_BEFORE_NUMBER = re.compile(r"[®©](?=\d)(?!(?:19|20)\d\d(?!\d))")
# the upper end of a diameter range loses its sign to a look-alike: "Ø32~0100", "Ø32~d100", "Ø12~»25"
_DIAMETER_RANGE_END = re.compile(r"(Ø\d+(?:\.\d+)?\s?[~\-/]\s?)[0d%»®©](?=\d{2})")
_DIAMETER_RANGE_NINE = re.compile(r"(Ø(\d+(?:\.\d+)?)\s?[~\-/]\s?)(9)(\d{2,3})(?![\d.])")
# a dimension letter code ("ØCD", "8-ØJ"); a circled item number glued to a word ("①Model" read as "®Model") stays
_DIAMETER_BEFORE_CODE = re.compile(r"(?<![A-Za-z])[®©](?=[A-Z]{1,3}(?![A-Za-z]))")


def fix_diameter_misreads(text: str) -> str:
    """Restore the diameter sign OCR read as a look-alike symbol."""
    if not any(ch in text for ch in "®©Ø"):
        return text
    text = _DIAMETER_BEFORE_NUMBER.sub("Ø", text)
    text = _DIAMETER_BEFORE_CODE.sub("Ø", text)
    text = _DIAMETER_RANGE_END.sub(lambda m: m.group(1) + "Ø", text)
    return _DIAMETER_RANGE_NINE.sub(_nine_as_diameter, text)


def _nine_as_diameter(m: re.Match[str]) -> str:
    # "Ø32~9100": the sign of the upper end read as "9". Only when the "9" makes the range absurd (more than 20x
    # its lower end) and the rest is still a larger size: "Ø12~925" -> "Ø12~Ø25", but "Ø10~95" stays.
    low, rest = float(m.group(2)), int(m.group(4))
    if rest > low and int("9" + m.group(4)) > 20 * low:
        return f"{m.group(1)}Ø{m.group(4)}"
    return m.group(0)


def _finalize_span(cur: dict[str, Any]) -> dict[str, Any]:
    confs = cur["confs"]
    avg_conf = round(sum(confs) / max(1, len(confs)), 1)
    text = fix_diameter_misreads(cur["text"])
    return {
        "box": [int(cur["x1"]), int(cur["y1"]), int(cur["x2"]), int(cur["y2"])],
        "text": text,
        "conf": avg_conf,
        "likely_keep": is_likely_keep(text),
        # Per-word boxes for page-level style estimation (dropped before spans JSON is written)
        "words": [[int(v) for v in wd[:4]] + [wd[4]] for wd in cur["words"]],
    }
