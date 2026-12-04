"""Regression benchmark for Luka-Canvas (developer tool, never used when translating documents).

Two commands, run from the repo root (see dev/BENCHMARKS.md for the full procedure):

    python dev/bench.py run --suite core [--rev HEAD] [--prepare | --e2e] [--label NAME]   # core = main suite
    python dev/bench.py compare <result_dir_A> <result_dir_B>

`run` re-renders every frozen work dir of a suite (spans + translations never change between runs) with the
engine of the current working tree, or of a git revision (`--rev`, checked out in a temporary worktree), and
measures four layers per page:

* prepare  - spans on the frozen input (or a fresh `--prepare` of the source PDF): rule-crossing spans,
             '|' spans, OCR noise spans, mean OCR confidence
* render   - typography (shrunk, cohort_spread, family_mix), warnings per type, untranslated spans,
             pixels changed outside every translated box (collateral damage to the untouched page)
* pdf      - searchable layer characters, NUL characters, stray '|'
* effort   - items, manual `box` items, repeat-generated items

plus wall-clock timing per step and the pass/fail checks of dev/bench_expectations.json. `--e2e` re-prepares the
source PDFs, remaps the frozen translations onto the new spans (see _remap_translations) and renders: a prepare change
measured end to end. `meta.json` records commit, dirty state, a hash of the
engine source and a hash of every input dir, so `compare` can refuse to compare runs on different inputs.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import fnmatch
import hashlib
import platform
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
BENCH = REPO / "no-upload-dev" / "bench"
RESULTS = BENCH / "results"
SCRATCH = BENCH / "scratch"
EXPECTATIONS = REPO / "dev" / "bench_expectations.json"
REQUIRED = BENCH / "required"  # ground truth, mirrors the work dir path: required/<path under bench>/page_XXXX.json

SUITES: dict[str, dict[str, Any]] = {
    # Secondary regression set (native-text PDFs, fully translated pages). Replaced `multi` on 2026-12-03:
    # t03/t06b (a few items on huge pages), t08/t11 (scanned parts lists) and t10 (no translation) dropped.
    "native": {"base": BENCH / "suite-multi", "dirs": ["t01", "t02", "t04", "t05", "t07", "t09"]},
    # tag = data version (inputs + ground truth); bump it when either changes so result names never collide.
    # r2 (2026-12-03): ground truth in required/ added.
    # r3 (2026-12-03): 36 JIS label regions tightened from the whole span to the label ("Thru.hole" inside
    # "M4x0.7 Thru.hole:Φ3.4"); required_unspanned also reads the span that holds a region.
    "jis": {"base": BENCH / "jis-acq", "dirs": ["work_690842b"], "tag": "r3"},
    # Main suite since 2026-12-03: complex technical pages only (outlined-vector CAD, dense tables,
    # scans with old OCR layers, rotated chart labels). See dev/BENCHMARKS.md §2.
    # r4 (2026-12-04): NASA re-prepared with v0.6.0 as `nasa-r4` (+ p79: slanted labels, a two-line slanted label),
    # frozen translations moved onto the vertical/slanted label spans; army08/army11 (scanned parts lists, no rotated
    # labels) added as negative control pages.
    "core": {"tag": "r4", "paths": {
        "jis": BENCH / "jis-acq" / "work_690842b",
        "airtac": BENCH / "suite-core" / "airtac",
        "misumi": BENCH / "suite-core" / "misumi",
        "hiwin": BENCH / "suite-core" / "hiwin",
        "mindman": BENCH / "suite-core" / "mindman",
        "nasa": BENCH / "suite-core" / "nasa-r4",
        "jhf": BENCH / "suite-core" / "jhf",
        "army08": BENCH / "suite-core" / "army08",
        "army11": BENCH / "suite-core" / "army11",
    }},
}


def _suite_dirs(suite: dict[str, Any]) -> dict[str, Path]:
    """Map short dir name (used in page keys '<name>/p<n>') to its frozen work dir."""
    if "paths" in suite:
        return dict(suite["paths"])
    return {d: suite["base"] / d for d in suite["dirs"]}

# metric -> (direction, tolerance). direction: "down" = lower is better, "up" = higher is better, None = report only.
METRICS: dict[str, tuple[str | None, float]] = {
    "spans": (None, 0),
    "rule_crossing_spans": ("down", 0),
    "pipe_spans": ("down", 0),
    "noise_spans": (None, 0),
    "ocr_conf": ("up", 0.5),
    "items": (None, 0),
    "shrunk": ("down", 0),
    "cohort_spread": ("down", 0.02),
    "family_mix": ("down", 0),
    "OVERFLOW": ("down", 0),
    "TINY_FONT": ("down", 0),
    "BOX_COLLISION": ("down", 0),
    "OUT_OF_BOUNDS": ("down", 0),
    "errors": ("down", 0),
    "untranslated_spans": ("down", 0),
    "outside_changed_px": ("down", 50),
    "pdf_chars": (None, 0),
    "pdf_nul": ("down", 0),
    "pdf_pipes": ("down", 0),
    "manual_boxes": ("down", 0),
    "repeat_items": (None, 0),
    "required": (None, 0),
    "required_unspanned": ("down", 0),
    "required_uncovered": ("down", 0),
    "remap_lost": ("down", 0),
    "remap_changed": ("down", 0),
    "rotated_spans": (None, 0),
    "extra_spans": (None, 0),
    "erase_residue": ("down", 0),
    "erase_residue_px": (None, 0),
    "erase_damage": ("down", 0),
}

# wall-clock seconds per suite dir (metrics.json "timing"); noisy, so compare flags only big slowdowns
TIMING = ("prepare_s", "render_s", "build_pdf_s")
SLOW_RATIO, SLOW_MIN_S = 1.5, 5.0

# metrics computed from spans only: valid in `run --prepare` too
PREPARE_METRICS = {"spans", "rule_crossing_spans", "pipe_spans", "noise_spans", "ocr_conf", "required", "required_unspanned",
                   "rotated_spans", "extra_spans"}

WARN_TYPE = re.compile(r"\((OVERFLOW|TINY_FONT|BOX_COLLISION|OUT_OF_BOUNDS)\)")
HINT_COUNT = re.compile(r"\(UNTRANSLATED_HINT\): (\d+) source span")
PAGE_OK = re.compile(r"\[RENDER OK\] page (\d+): \d+ items \| warnings: \d+ \| errors: (\d+)")
_DIFF_THRESH = 48  # per-channel difference that counts as a changed pixel (above JPEG/anti-alias noise)


# ----------------------------------------------------------------------------------------------- helpers
def _git(*args: str, cwd: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _sha_files(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.name.encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _input_files(wd: Path) -> list[Path]:
    """Everything render reads from a frozen work dir (manifest.json is skipped: it holds absolute paths)."""
    files = list((wd / "pages").glob("page_*.png")) + list((wd / "pages").glob("page_*_spans.json"))
    files += list((wd / "pages").glob("page_*_barriers.json")) + list((wd / "translations").glob("page_*.json"))
    if (wd / "repeat.json").is_file():
        files.append(wd / "repeat.json")
    return files


def _run_cli(src: Path, *args: str, allow_fail: bool = False, timing: dict[str, float] | None = None,
             key: str = "") -> str:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(src / "cli.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        env={**os.environ, "LUKA_BENCH_ERASED": "1"},  # the renderer also writes the erased page (_erase_metrics)
    )
    if proc.returncode != 0 and not allow_fail:
        raise RuntimeError(f"cli {' '.join(args[:2])} failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    if timing is not None:
        timing[key] = round(time.perf_counter() - t0, 1)
    return proc.stdout


# ----------------------------------------------------------------------------------------------- ground truth
def _gt_dir(src_wd: Path) -> Path:
    return REQUIRED / src_wd.resolve().relative_to(BENCH.resolve())


def _required(src_wd: Path, page: int) -> list[dict[str, Any]] | None:
    """Hand-checked regions that must be translated (see REQUIRED), or None when the page has no ground truth."""
    f = _gt_dir(src_wd) / f"page_{page:04d}.json"
    if not f.is_file():
        return None
    return json.loads(f.read_text(encoding="utf-8"))["regions"]


def _tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", text.lower())
    long = [t for t in toks if len(t) >= 2]
    return long or toks


def _text_found(gt_text: str, span_texts: list[str]) -> bool:
    """>= 70% of the region's words appear (exactly, glued together, or with OCR typos at ratio >= 0.8) inside it."""
    want = _tokens(gt_text)
    have = [t for txt in span_texts for t in _tokens(txt)]
    if not want:
        return True
    glued = "".join(have)  # OCR often glues words ("Thruhole", "Bore sizeltem")
    if "".join(want) in glued:
        return True
    hit = 0
    for w in want:
        if w in have or any((len(w) >= 3 and w in h) or difflib.SequenceMatcher(None, w, h).ratio() >= 0.8 for h in have):
            hit += 1
    return hit >= 0.7 * len(want)


def _inside(span_box: list[int], region: list[int], frac: float = 0.5) -> bool:
    x1, y1, x2, y2 = span_box
    ix = max(0, min(x2, region[2]) - max(x1, region[0]))
    iy = max(0, min(y2, region[3]) - max(y1, region[1]))
    return ix * iy >= frac * max(1, (x2 - x1) * (y2 - y1))


def _required_unspanned(spans: list[dict[str, Any]], regions: list[dict[str, Any]]) -> int:
    """Prepare recall: regions whose English text is not readable from the spans that lie inside them (or from the
    span that holds the region: a label inside "M4x0.7 Thru.hole:Φ3.4")."""
    missed = 0
    for r in regions:
        inside = sorted((s for s in spans if _inside(s["box"], r["box"]) or _inside(r["box"], s["box"])),
                        key=lambda s: (s["box"][1], s["box"][0]))
        if not _text_found(r["text"], [s["text"] for s in inside]):
            missed += 1
    return missed


def _required_uncovered(wd: Path, page: int, regions: list[dict[str, Any]]) -> int:
    """Render coverage: regions less than half covered by the boxes the renderer actually translated."""
    lay = json.loads((wd / "rendered" / f"page_{page:04d}_layout.json").read_text(encoding="utf-8"))
    boxes = [rec["box"] for rec in lay.get("translated", [])]
    missed = 0
    for r in regions:
        x1, y1, x2, y2 = r["box"]
        if x2 <= x1 or y2 <= y1:
            continue
        mask = np.zeros((y2 - y1, x2 - x1), dtype=bool)
        for bx1, by1, bx2, by2 in boxes:
            mask[max(0, by1 - y1):max(0, by2 - y1), max(0, bx1 - x1):max(0, bx2 - x1)] = True
        if mask.mean() < 0.5:
            missed += 1
    return missed


# ----------------------------------------------------------------------------------------------- e2e remap
def _overlap(a: list[int], b: list[int]) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def _norm_text(texts: list[str]) -> str:
    return "".join(re.findall(r"[a-z0-9]+", " ".join(texts).lower()))


def _remap_translations(src_wd: Path, wd: Path) -> dict[int, dict[str, int]]:
    """Move the frozen translations of `src_wd` onto the freshly prepared spans of `wd` (`run --e2e`).

    A frozen item keeps its text and options. A new span identical to an old one (box + text) keeps the old owner (or
    stays untranslated), so an unchanged prepare reproduces the frozen translations exactly. Any other new span joins
    the item whose old spans (padded 3 px for OCR jitter) hold >= 50% of its area, the larger overlap winning; span
    order follows the item's old reading order. Per page: `remap_lost` = items left with no span (dropped: the English stays on the image, as it would
    for a translator who never saw the span), `remap_changed` = items whose new spans read differently
    (text ratio < 0.8: the prepare change split, merged or re-read that text).
    """
    stats: dict[int, dict[str, int]] = {}
    (wd / "translations").mkdir(exist_ok=True)
    for tf in sorted((src_wd / "translations").glob("page_*.json")):
        page = int(tf.stem.split("_")[1])
        tr = json.loads(tf.read_text(encoding="utf-8"))
        old = {s["id"]: s for s in json.loads(
            (src_wd / "pages" / f"page_{page:04d}_spans.json").read_text(encoding="utf-8"))["spans"]}
        new = json.loads((wd / "pages" / f"page_{page:04d}_spans.json").read_text(encoding="utf-8"))["spans"]
        # an unchanged span (same box + text) keeps its owner, or stays untranslated if the translator left it out
        owner = {sid: idx for idx, item in enumerate(tr["items"]) for sid in item.get("span_ids", [])}
        exact = {(tuple(s["box"]), s["text"]): s["id"] for s in old.values()}
        claims: dict[str, tuple[int, int]] = {}  # new span id -> (item index, overlap)
        rank: dict[str, tuple[int, int, int]] = {}  # new span id -> position of its best old span in the item
        marked: set[int] = set()  # items whose old span lost its circled item number to a kept marker span
        for s in new:
            if s.get("keep_ink"):
                # a marker cut off a label is a code a translator never sees (omitted from the AI view): the printed
                # number stays on the image, so the frozen text drops the number it had copied ("①Kiểu" -> "Kiểu")
                marked.update(owner[i] for i, o in old.items() if i in owner and _overlap(s["box"], o["box"]) > 0)
                continue
            hit = exact.get((tuple(s["box"]), s["text"]))
            if hit is not None:
                if hit in owner:
                    claims[s["id"]] = (owner[hit], 1 << 62)
                    rank[s["id"]] = (tr["items"][owner[hit]]["span_ids"].index(hit), 0, 0)
                continue
            x1, y1, x2, y2 = s["box"]
            area = max(1, (x2 - x1) * (y2 - y1))
            for idx, item in enumerate(tr["items"]):
                ids = [i for i in item.get("span_ids", []) if i in old]
                ovs = [_overlap(s["box"], [old[i]["box"][0] - 3, old[i]["box"][1] - 3,
                                           old[i]["box"][2] + 3, old[i]["box"][3] + 3]) for i in ids]
                ov = min(sum(ovs), area)
                if ovs and ov >= 0.5 * area and ov > claims.get(s["id"], (-1, 0))[1]:
                    claims[s["id"]] = (idx, ov)
                    rank[s["id"]] = (max(range(len(ids)), key=lambda j: ovs[j]), y1, x1)
        owned: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for s in new:
            if s["id"] in claims:
                owned[claims[s["id"]][0]].append(s)
        items, lost, changed = [], 0, 0
        for idx, item in enumerate(tr["items"]):
            if not item.get("span_ids"):
                items.append(item)  # manual `box` item: independent of spans
                continue
            mine = sorted(owned.get(idx, []), key=lambda s: rank[s["id"]])  # keep the translator's reading order
            if not mine:
                lost += 1
                continue
            a = _norm_text([old[i]["text"] for i in item["span_ids"] if i in old])
            b = _norm_text([s["text"] for s in mine])
            if difflib.SequenceMatcher(None, a, b).ratio() < 0.8:
                changed += 1
            text = re.sub(r"^[①-⑳]\s?", "", item["text"]) if idx in marked else item["text"]
            items.append({**item, "text": text, "span_ids": [s["id"] for s in mine]})
        (wd / "translations" / tf.name).write_text(
            json.dumps({**tr, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
        stats[page] = {"remap_lost": lost, "remap_changed": changed}
    if (src_wd / "repeat.json").is_file():  # repeat rules match by text: they apply to the new spans as they are
        shutil.copyfile(src_wd / "repeat.json", wd / "repeat.json")
    return stats


# ----------------------------------------------------------------------------------------------- layer metrics
def _prepare_metrics(wd: Path, page: int, src_wd: Path) -> dict[str, Any]:
    sys.path.insert(0, str(REPO / "tools" / "src"))
    from span_quality import is_noise_span  # noqa: PLC0415

    tag = f"page_{page:04d}"
    spans = json.loads((wd / "pages" / f"{tag}_spans.json").read_text(encoding="utf-8"))["spans"]
    v_lines = json.loads((wd / "pages" / f"{tag}_barriers.json").read_text(encoding="utf-8")).get("v_lines", [])
    crossing = 0
    for s in spans:
        # OCR noise and 1-2 character fragments on CAD strokes are not merged cells; skip them
        if is_noise_span(s) or sum(ch.isalnum() for ch in s["text"]) < 3:
            continue
        x1, y1, x2, y2 = s["box"]
        h = max(1, y2 - y1)
        for vx, vy0, _, vy1 in v_lines:
            if x1 + 4 < vx < x2 - 4 and min(y2, vy1) - max(y1, vy0) >= 0.6 * h:
                crossing += 1
                break
    confs = [s["conf"] for s in spans if s.get("source") == "ocr" and s.get("conf") is not None]
    row = {
        "spans": len(spans),
        "rule_crossing_spans": crossing,
        "pipe_spans": sum("|" in s["text"] for s in spans),
        "noise_spans": sum(1 for s in spans if is_noise_span(s)),
        "ocr_conf": round(statistics.mean(confs), 2) if confs else 0.0,
    }
    # rotated or slanted spans: on a page without such labels (negative control pages) every one is a false find
    row["rotated_spans"] = sum(1 for s in spans if (s.get("style") or {}).get("rotate") or s.get("rbox"))
    regions = _required(src_wd, page)
    if regions is not None:
        row["required"] = len(regions)
        row["required_unspanned"] = _required_unspanned(spans, regions)
        row["extra_spans"] = _extra_spans(spans, regions, is_noise_span)
    return row


def _extra_spans(spans: list[dict[str, Any]], regions: list[dict[str, Any]], is_noise: Any) -> int:
    """Precision proxy: word-like spans (a run of >= 3 letters, not OCR noise) that touch no required region. Codes,
    logos and part numbers land here too, so it is report-only; a jump means prepare started reading new things."""
    n = 0
    for s in spans:
        if is_noise(s) or not re.search(r"[A-Za-z]{3}", s["text"]):
            continue
        if not any(_overlap(s["box"], r["box"]) > 0 for r in regions):
            n += 1
    return n


def _typography(wd: Path, page: int) -> dict[str, Any]:
    tag = f"page_{page:04d}"
    lay = json.loads((wd / "rendered" / f"{tag}_layout.json").read_text(encoding="utf-8"))
    tr = json.loads((wd / "translations" / f"{tag}.json").read_text(encoding="utf-8"))
    spans = {s["id"]: s for s in json.loads((wd / "pages" / f"{tag}_spans.json").read_text(encoding="utf-8"))["spans"]}
    src_size: dict[str, int] = {}
    for it in tr.get("items", []):
        sids = it.get("span_ids") or []
        if sids and sids[0] in spans:
            src_size[it["id"]] = int((spans[sids[0]].get("style") or {}).get("size_px") or 0)
    ratios: list[float] = []
    cohorts: dict[int, list[tuple[float, str]]] = defaultdict(list)
    for rec in lay.get("translated", []):
        s = src_size.get(rec["id"], 0)
        if s <= 0 or rec.get("rotate", 0):
            continue
        r = rec["size_px"] / s
        ratios.append(r)
        cohorts[s].append((r, rec.get("font_family", "normal")))
    spreads, mixes = [], 0
    for items in cohorts.values():
        if len(items) >= 3:
            rs = [r for r, _ in items]
            spreads.append(max(rs) - min(rs))
            mixes += len({f for _, f in items}) > 1
    return {
        "items": len(lay.get("translated", [])),
        "shrunk": sum(1 for r in ratios if r < 0.8),
        "cohort_spread": round(statistics.mean(spreads), 3) if spreads else 0.0,
        "family_mix": mixes,
        "repeat_items": sum(1 for rec in lay.get("translated", []) if str(rec["id"]).startswith("RP")),
        "manual_boxes": sum(1 for it in tr.get("items", []) if it.get("box") and not it.get("span_ids")),
    }


def _outside_changed(wd: Path, page: int) -> int:
    """Pixels the render changed outside every translated box (+4px): the untouched page must stay identical."""
    tag = f"page_{page:04d}"
    orig = np.asarray(Image.open(wd / "pages" / f"{tag}.png").convert("RGB"), dtype=np.int16)
    rend = np.asarray(Image.open(wd / "rendered" / f"{tag}.png").convert("RGB"), dtype=np.int16)
    if orig.shape != rend.shape:
        return -1
    changed = (np.abs(orig - rend).max(axis=2) > _DIFF_THRESH)
    lay = json.loads((wd / "rendered" / f"{tag}_layout.json").read_text(encoding="utf-8"))
    h, w = changed.shape
    for rec in lay.get("translated", []):
        x1, y1, x2, y2 = rec["box"]
        changed[max(0, y1 - 4):min(h, y2 + 4), max(0, x1 - 4):min(w, x2 + 4)] = False
    return int(changed.sum())


def _poly_mask(shape: tuple[int, int], rbox: list[float], rotate: float) -> np.ndarray:
    """Pixels inside a slanted label's rectangle (rbox = centre, length along the slant, thickness across)."""
    from PIL import ImageDraw  # noqa: PLC0415

    cx, cy, length, thick = rbox
    ang = math.radians((rotate + 90) % 180 - 90)
    ux, uy = math.cos(ang), -math.sin(ang)  # along the baseline (image y down)
    nx, ny = -uy, ux
    pts = [(cx + sx * length / 2 * ux + sy * thick / 2 * nx, cy + sx * length / 2 * uy + sy * thick / 2 * ny)
           for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    img = Image.new("L", (shape[1], shape[0]), 0)
    ImageDraw.Draw(img).polygon(pts, fill=1)
    return np.asarray(img, dtype=bool)


def _lum(rgb: list[int] | tuple[int, ...]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _erase_metrics(wd: Path, page: int, detail: list[tuple[str, str, float]] | None = None) -> dict[str, int]:
    """English left behind by the erase, measured on the page as erased before any Vietnamese is drawn (the renderer
    writes it when LUKA_BENCH_ERASED is set; engines older than the metric write nothing and get no value).

    * erase_residue / erase_residue_px: ink blobs of text colour lying wholly inside an item's source spans (inside
      the slanted rectangle for a slanted label) that were ink in the source too (on a level label at least a quarter
      of the text line long: smaller dots are stipple the erase rightly keeps). Rules, grid lines and curves that
      run through the label reach outside the spans and are not counted. An item counts when its blobs hold >= 25 px.
    * erase_damage: items whose erase changed >= 4% of their box away from the source glyphs: a flat patch over stipple
      or scan grain, or drawing lines eaten by the erase. A clean erase only touches the letters.
    """
    from scipy import ndimage  # noqa: PLC0415

    tag = f"page_{page:04d}"
    f_img, f_js = wd / "rendered" / f"{tag}_erased.png", wd / "rendered" / f"{tag}_erased.json"
    if not (f_img.is_file() and f_js.is_file()):
        return {}
    orig = np.asarray(Image.open(wd / "pages" / f"{tag}.png").convert("L"), dtype=np.float32)
    er = np.asarray(Image.open(f_img).convert("L"), dtype=np.float32)
    if orig.shape != er.shape:
        return {}
    h, w = er.shape
    items = json.loads(f_js.read_text(encoding="utf-8"))["items"]
    residue_items = residue_px = damaged = 0
    for it in items:
        bg, fg = _lum(it["bg_rgb"]), _lum(it["fg_rgb"])
        if abs(bg - fg) < 40:
            continue
        thr = (bg + fg) / 2
        slanted = bool(it.get("rbox"))
        if slanted:
            # the text line of each source span: its rbox is two glyph sizes thick, the letters fill the middle; chart
            # curves and dashes alongside the label stay out
            region = np.zeros((h, w), dtype=bool)
            for rb in [r for r in it.get("src_rboxes") or [] if r] or [it["rbox"]]:
                region |= _poly_mask((h, w), [rb[0], rb[1], rb[2], 0.55 * rb[3]], it["rotate"])
        else:
            region = np.zeros((h, w), dtype=bool)
            for x1, y1, x2, y2 in it["src_boxes"]:
                region[max(0, y1 - 2):min(h, y2 + 2), max(0, x1 - 2):min(w, x2 + 2)] = True
        if not region.any():
            continue
        ys, xs = np.nonzero(region)
        pad = 60
        y0, y1, x0, x1 = max(0, ys.min() - pad), min(h, ys.max() + pad + 1), max(0, xs.min() - pad), min(w, xs.max() + pad + 1)
        reg = region[y0:y1, x0:x1]
        e, o = er[y0:y1, x0:x1], orig[y0:y1, x0:x1]
        ink_e = e < thr if fg < bg else e > thr
        ink_o = o < thr if fg < bg else o > thr
        # cut rules and grid lines that run out of the label (a leftover letter fused to one still counts); not on a
        # slanted label, where a chart curve crossing the text line would be cut into "letters"
        for st in () if slanted else (np.array([[0, 0, 0], [1, 1, 1], [0, 0, 0]]), np.array([[0, 1, 0], [0, 1, 0], [0, 1, 0]])):
            runs, nr = ndimage.label(ink_e, structure=st)
            if nr:
                out_run = ndimage.sum(~reg, runs, np.arange(1, nr + 1)) > 0
                long_run = ndimage.sum(np.ones_like(runs), runs, np.arange(1, nr + 1)) >= 40
                ink_e = ink_e & ~np.isin(runs, np.nonzero(out_run & long_run)[0] + 1)
        lab, n = ndimage.label(ink_e, structure=np.ones((3, 3)))
        if n:
            idx = np.arange(1, n + 1)
            size = ndimage.sum(np.ones_like(lab), lab, idx)
            inside = ndimage.sum(reg, lab, idx)
            was_ink = ndimage.sum(ink_o, lab, idx)
            keep = (inside == size) & (was_ink >= 0.5 * size) & (size >= 4)
            if not slanted:  # stipple dots inside the spans are background, kept by a clean erase: count blobs of
                # at least a quarter of the text line
                line = min(min(b[2] - b[0], b[3] - b[1]) for b in it["src_boxes"])
                objs = ndimage.find_objects(lab)
                ext = np.array([max(o_[0].stop - o_[0].start, o_[1].stop - o_[1].start) for o_ in objs])
                keep &= ext >= 0.25 * line
            px = int(size[keep].sum())
            residue_px += px
            residue_items += px >= 25
            if detail is not None and px >= 25:
                detail.append((it["id"], "residue_px", px))
        # erase damage: pixels changed away from (> 3 px off) the item's source glyphs, inside its box (inside the
        # whole slanted rectangle for a slanted label). A clean erase only touches the letters; a flat fill over
        # stipple or scan grain, or an erase that eats drawing lines or the dashes of a chart curve, does not.
        if slanted:  # only outside the text lines: inside them the erase refills scan grain around faint letter rims
            area = _poly_mask((h, w), it["rbox"], it["rotate"])[y0:y1, x0:x1]
            glyphs = reg
        else:
            bx1, by1, bx2, by2 = (int(v) for v in it["box"])
            area = np.zeros_like(reg)
            area[max(0, by1 - y0):max(0, by2 - y0), max(0, bx1 - x0):max(0, bx2 - x0)] = True
            glyphs = ink_o & area
            lab_b, nb = ndimage.label(glyphs, structure=np.ones((3, 3)))
            if nb:  # glyph strokes, not stipple dots or scan specks (<= 16 px)
                sz = ndimage.sum(np.ones_like(lab_b), lab_b, np.arange(1, nb + 1))
                # small, thin type breaks at the mid threshold into strokes of a few px: inside the spans an
                # elongated bit (a dot or speck is compact) is a letter stroke too
                line = min(b[3] - b[1] for b in it["src_boxes"])
                ext = np.array([max(s[0].stop - s[0].start, s[1].stop - s[1].start) for s in ndimage.find_objects(lab_b)])
                in_reg = ndimage.sum(reg, lab_b, np.arange(1, nb + 1)) == sz
                glyphs = np.isin(lab_b, np.nonzero((sz > 16) | (in_reg & (ext >= max(6, 0.4 * line))))[0] + 1)
                # with the faint rims and hairlines of scanned letters, which a clean erase removes too: lighter ink
                # connected to a glyph stroke, close to it
                faint = (o < bg - 0.15 * (bg - fg) if fg < bg else o > bg + 0.15 * (fg - bg)) & area
                faint &= ndimage.binary_dilation(glyphs, iterations=6)  # not a whole stipple field linked up
                faint &= glyphs | ~ink_o  # only lighter rims: a dark drawing line touching a letter is no part of it
                lab_f, nf = ndimage.label(faint, structure=np.ones((3, 3)))
                if nf:
                    glyphs |= np.isin(lab_f, np.unique(lab_f[glyphs & faint]))
        if area.sum() < 1500:
            continue
        off = (np.abs(e - o) > 25) & area & ~ndimage.binary_dilation(glyphs, iterations=3)
        frac = float(off.sum()) / float(area.sum())
        if (not slanted and frac >= 0.04) or (slanted and off.sum() >= 500):
            damaged += 1
            if detail is not None:
                detail.append((it["id"], "damage", round(frac, 3)))
    return {"erase_residue": int(residue_items), "erase_residue_px": int(residue_px), "erase_damage": int(damaged)}


def _pdf_metrics(pdf: Path) -> dict[str, list[int]]:
    import pymupdf  # noqa: PLC0415

    out: dict[str, list[int]] = {"pdf_chars": [], "pdf_nul": [], "pdf_pipes": []}
    with pymupdf.open(pdf) as doc:
        for p in doc:
            t = p.get_text()
            out["pdf_chars"].append(len(t))
            out["pdf_nul"].append(t.count("\x00"))
            out["pdf_pipes"].append(t.count("|"))
    return out


def _render_warnings(stdout: str) -> dict[int, Counter]:
    per: dict[int, Counter] = defaultdict(Counter)
    for line in stdout.splitlines():
        m = PAGE_OK.search(line)
        if m:
            per[int(m.group(1))]["errors"] += int(m.group(2))
            continue
        pg = re.search(r"page (\d+)", line)
        if not pg:
            continue
        t = WARN_TYPE.search(line)
        if t:
            per[int(pg.group(1))][t.group(1)] += 1
        hc = HINT_COUNT.search(line)
        if hc:
            per[int(pg.group(1))]["untranslated_spans"] += int(hc.group(1))
    return per


# ----------------------------------------------------------------------------------------------- expectations
def _check(exp: dict[str, Any], wd: Path, page: int, row: dict[str, Any]) -> tuple[bool, str]:
    tag = f"page_{page:04d}"
    kind = exp["check"]
    if kind in ("span_exists", "no_span_regex"):
        spans = json.loads((wd / "pages" / f"{tag}_spans.json").read_text(encoding="utf-8"))["spans"]
        if kind == "span_exists":
            ok = any(s["text"] == exp["text"] for s in spans)
            return ok, f"span {exp['text']!r} {'found' if ok else 'missing'}"
        bad = [s["text"] for s in spans if re.search(exp["regex"], s["text"])]
        return not bad, f"{len(bad)} span(s) match {exp['regex']!r}" + (f": {bad[:3]}" if bad else "")
    if kind in ("item_min_size", "item_style"):
        lay = json.loads((wd / "rendered" / f"{tag}_layout.json").read_text(encoding="utf-8"))
        px, py = exp["near"]
        cands = [r for r in lay["translated"] if r["text"] == exp["text"]]
        if not cands:
            return False, f"no item with text {exp['text']!r}"
        best = min(cands, key=lambda r: abs((r["box"][0] + r["box"][2]) / 2 - px) + abs((r["box"][1] + r["box"][3]) / 2 - py))
        x1, y1, x2, y2 = best["box"]
        gap = max(0, x1 - px, px - x2) + max(0, y1 - py, py - y2)
        if gap > 40:  # the same text elsewhere on the page does not count
            return False, f"no {exp['text']!r} item within 40 px of {exp['near']} (nearest is {gap:.0f} px away)"
        if kind == "item_min_size":
            ok = best["size_px"] >= exp["min"]
            return ok, f"{exp['text']!r} drawn at {best['size_px']}px (min {exp['min']})"
        return _style_ok(exp, best)
    if kind == "max_metric":
        if exp["metric"] not in row:  # e.g. an engine older than the metric: not measured is not a pass
            return False, f"{exp['metric']} not measured"
        val = row[exp["metric"]]
        return val <= exp["max"], f"{exp['metric']}={val} (max {exp['max']})"
    return False, f"unknown check {kind!r}"


def _style_ok(exp: dict[str, Any], rec: dict[str, Any]) -> tuple[bool, str]:
    """item_style: the drawn item matches the source look. Optional keys: rotate (CCW degrees, +-3), size [min, max],
    bold (true/false), lines (number of drawn lines)."""
    bad, got = [], []
    if "rotate" in exp:
        d = abs((rec.get("rotate", 0) - exp["rotate"] + 180) % 360 - 180)
        got.append(f"rotate {rec.get('rotate', 0)}")
        if d > 3:
            bad.append(f"rotate {rec.get('rotate', 0)} != {exp['rotate']}")
    if "size" in exp:
        lo, hi = exp["size"]
        got.append(f"{rec['size_px']}px")
        if not lo <= rec["size_px"] <= hi:
            bad.append(f"size {rec['size_px']} not in [{lo}, {hi}]")
    for key in ("bold", "lines"):
        if key in exp:
            got.append(f"{key} {rec.get(key)}")
            if rec.get(key) != exp[key]:
                bad.append(f"{key} {rec.get(key)} != {exp[key]}")
    return not bad, f"{exp['text']!r}: " + ("; ".join(bad) if bad else ", ".join(got))


def _is_render_check(exp: dict[str, Any]) -> bool:
    if exp["check"] in ("item_min_size", "item_style"):
        return True
    return exp["check"] == "max_metric" and exp["metric"] not in PREPARE_METRICS


def _page_patterns(exp: dict[str, Any]) -> list[str]:
    return exp["page"] if isinstance(exp["page"], list) else [exp["page"]]


def _exp_key(e: dict[str, Any]) -> tuple[str, str, str]:
    return (json.dumps(e["page"]), e["check"], e.get("note", ""))


def _exp_label(e: dict[str, Any], before: bool | None = None) -> str:
    """PASS / FAIL / XFAIL (known open bug) / XPASS (open bug now fixed: drop the xfail flag) / REGRESSED."""
    if e.get("xfail"):
        return "**XPASS** (fixed: remove `xfail`)" if e["pass"] else "XFAIL"
    if e["pass"]:
        return "PASS"
    return "**REGRESSED**" if before else "FAIL"


def _run_expectations(
    suite: str, pages: dict[str, dict[str, Any]], dirs: dict[str, Path], mode: str
) -> list[dict[str, Any]]:
    """Evaluate dev/bench_expectations.json; a pattern page check passes only if it holds on every matching page.

    `xfail: true` marks a known open bug: it is expected to fail, is reported as XFAIL, and an XPASS proves the fix.
    """
    if not EXPECTATIONS.is_file():
        return []
    spec = json.loads(EXPECTATIONS.read_text(encoding="utf-8")).get(suite, [])
    out = []
    for exp in spec:
        if mode == "prepare" and _is_render_check(exp):
            continue
        # Plain `run` reads the frozen spans, so a prepare metric there measures the frozen input, not the engine
        # under test: it is checked by `--prepare` and `--e2e` instead.
        if mode == "render" and exp["check"] == "max_metric" and exp["metric"] in PREPARE_METRICS:
            continue
        if "modes" in exp and mode not in exp["modes"]:
            continue  # e.g. a render check that only holds once prepare finds the label (`--e2e`)
        pats = _page_patterns(exp)
        targets = [k for k in pages if any(fnmatch.fnmatchcase(k, pt) for pt in pats)]
        if not targets:
            out.append({**exp, "pass": False, "detail": "page not in run"})
            continue
        fails = []
        detail = ""
        for key in targets:
            dname, p = key.split("/p")
            ok, detail = _check(exp, dirs[dname], int(p), pages[key])
            if not ok:
                fails.append(f"{key}: {detail}")
        if len(pats) > 1 or any(c in pats[0] for c in "*?["):
            detail = f"all {len(targets)} page(s) ok" if not fails else "; ".join(fails[:5])
        out.append({**exp, "pass": not fails, "detail": detail})
    return out


# ----------------------------------------------------------------------------------------------- run
def _engine_src(rev: str | None, tmp: Path) -> tuple[Path, str, bool]:
    """Return (tools/src dir, commit, dirty) for the working tree or a temporary worktree at `rev`."""
    if rev is None:
        dirty = bool(_git("status", "--porcelain", "--", "tools/src"))
        return REPO / "tools" / "src", _git("rev-parse", "--short", "HEAD"), dirty
    wt = tmp / "engine"
    _git("worktree", "add", "--detach", str(wt), rev)
    # Tesseract binaries are not in git: link them into the worktree for `--prepare`.
    subprocess.run(["cmd", "/c", "mklink", "/J", str(wt / "tools" / "bin"), str(REPO / "tools" / "bin")],
                   capture_output=True, check=False)
    return wt / "tools" / "src", _git("rev-parse", "--short", rev), False


def cmd_run(args: argparse.Namespace) -> int:
    suite = SUITES[args.suite]
    tmp = Path(tempfile.mkdtemp(prefix="luka_bench_"))
    src, commit, dirty = _engine_src(args.rev, tmp)
    try:
        label = args.label or (commit + ("-dirty" if dirty else ""))
        official = not dirty and not args.label
        name = args.suite + (f"-{suite['tag']}" if suite.get("tag") else "")  # tag = data version of the suite
        mode = "e2e" if args.e2e else "prepare" if args.prepare else "render"
        suffix = {"e2e": "_e2e", "prepare": "_prep", "render": ""}[mode]
        out = (RESULTS if official else SCRATCH) / f"{name}_{label}{suffix}"
        if out.exists():
            if not args.force:
                print(f"ERROR: {out} exists; results are never overwritten (pass --force for scratch runs).")
                return 2
            if official:
                print("ERROR: refusing to overwrite an official result.")
                return 2
            shutil.rmtree(out)
        stage = tmp / "result"  # moved into place only when the whole run succeeded
        (stage / "snap").mkdir(parents=True)
        pages: dict[str, dict[str, Any]] = {}
        dirs: dict[str, Path] = {}
        input_hash: dict[str, str] = {}
        required_hash: dict[str, str] = {}
        timing: dict[str, dict[str, float]] = {}
        for dname, src_wd in _suite_dirs(suite).items():
            input_hash[dname] = _sha_files(_input_files(src_wd))
            gt_files = list(_gt_dir(src_wd).glob("page_*.json"))
            if gt_files:
                required_hash[dname] = _sha_files(gt_files)
            wd = tmp / "work" / dname
            tm = timing.setdefault(dname, {})
            remap: dict[int, dict[str, int]] = {}
            if mode in ("prepare", "e2e"):
                man = json.loads((src_wd / "manifest.json").read_text(encoding="utf-8"))
                spec = ",".join(str(p["page"]) for p in man["pages"])
                _run_cli(src, "--mode", "prepare", man["source_pdf"], "--work-dir", str(wd), "--pages", spec,
                         timing=tm, key="prepare_s")
                if mode == "e2e":
                    remap = _remap_translations(src_wd, wd)
            else:
                shutil.copytree(src_wd, wd, ignore=shutil.ignore_patterns("rendered", "rendered_previews"))
            dirs[dname] = wd
            page_nums = sorted(int(p.stem.split("_")[1]) for p in (wd / "pages").glob("page_*_spans.json"))
            if mode == "prepare":
                for p in page_nums:
                    pages[f"{dname}/p{p}"] = _prepare_metrics(wd, p, src_wd)
                continue
            # schema errors (e.g. GROUP_SPREAD) exit non-zero but are measured, not fatal
            warns = _render_warnings(_run_cli(src, "--mode", "render", "--work-dir", str(wd), allow_fail=True,
                                              timing=tm, key="render_s"))
            pdf = tmp / f"{dname}.pdf"
            _run_cli(src, "--mode", "build-pdf", "--work-dir", str(wd), "--out-pdf", str(pdf), timing=tm, key="build_pdf_s")
            pdfm = _pdf_metrics(pdf)
            tr_pages = sorted(int(p.stem.split("_")[1]) for p in (wd / "translations").glob("page_*.json"))
            for p in tr_pages:
                row = _prepare_metrics(wd, p, src_wd)
                row.update(_typography(wd, p))
                row.update(remap.get(p, {}))
                regions = _required(src_wd, p)
                if regions is not None:
                    row["required_uncovered"] = _required_uncovered(wd, p, regions)
                for k in ("OVERFLOW", "TINY_FONT", "BOX_COLLISION", "OUT_OF_BOUNDS", "errors", "untranslated_spans"):
                    row[k] = warns.get(p, Counter()).get(k, 0)
                row["outside_changed_px"] = _outside_changed(wd, p)
                row.update(_erase_metrics(wd, p))
                for k, vals in pdfm.items():  # the exported PDF holds every source page, in source order
                    row[k] = vals[p - 1] if p - 1 < len(vals) else -1
                pages[f"{dname}/p{p}"] = row
                prev = wd / "rendered_previews" / f"page_{p:04d}.jpg"
                if prev.is_file():
                    shutil.copyfile(prev, stage / "snap" / f"{dname}_p{p}.jpg")
        expectations = _run_expectations(args.suite, pages, dirs, mode)
        totals: Counter = Counter()
        for row in pages.values():
            for k, v in row.items():
                if k not in ("cohort_spread", "ocr_conf"):
                    totals[k] += v
        for k in ("cohort_spread", "ocr_conf"):
            vals = [r[k] for r in pages.values() if r.get(k)]
            totals[k] = round(statistics.mean(vals), 3) if vals else 0.0
        meta = {
            "suite": args.suite,
            "label": label,
            "commit": commit,
            "rev": args.rev or "working tree",
            "dirty": dirty,
            "mode": mode,
            "machine": platform.node(),
            "engine_src_hash": _sha_files(list(src.glob("*.py"))),
            "input_hash": input_hash,
            "required_hash": required_hash,
            "date": _dt.datetime.now().isoformat(timespec="seconds"),
            "note": args.note,
        }
        (stage / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        (stage / "metrics.json").write_text(
            json.dumps({"totals": dict(totals), "timing": timing, "pages": pages, "expectations": expectations},
                       ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stage), str(out))
        hard = [e for e in expectations if not e.get("xfail")]
        known = [e for e in expectations if e.get("xfail")]
        print(f"[{args.suite}] {label} -> {out}")
        print("totals: " + ", ".join(f"{k}={totals[k]}" for k in METRICS if k in totals))
        print("timing: " + ", ".join(f"{k}={round(sum(t.get(k, 0) for t in timing.values()), 1)}s"
                                     for k in TIMING if any(k in t for t in timing.values())))
        print(f"expectations: {sum(e['pass'] for e in hard)}/{len(hard)} pass"
              + (f" | open bugs (xfail): {sum(not e['pass'] for e in known)}/{len(known)} still failing" if known else ""))
        for e in expectations:
            if not e["pass"] or e.get("xfail"):
                print(f"  {_exp_label(e).replace('**', '')} {e['page']} {e['check']}: {e['detail']}  ({e.get('note', '')})")
        return 0
    finally:
        if args.rev is not None:
            subprocess.run(["cmd", "/c", "rmdir", str(tmp / "engine" / "tools" / "bin")], capture_output=True, check=False)
            subprocess.run(["git", "worktree", "remove", "--force", str(tmp / "engine")], cwd=REPO, capture_output=True, check=False)
        shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------------------------- compare
def _verdict(metric: str, a: float, b: float) -> str:
    direction, tol = METRICS.get(metric, (None, 0))
    if a == b or direction is None:
        return "=" if a == b else "~"
    delta = b - a
    if abs(delta) <= tol:
        return "~"
    better = delta < 0 if direction == "down" else delta > 0
    return "better" if better else "WORSE"


def _diff_regions(a: Path, b: Path) -> list[tuple[int, int, int, int]]:
    ia = np.asarray(Image.open(a).convert("L"), dtype=np.int16)
    ib = np.asarray(Image.open(b).convert("L"), dtype=np.int16)
    if ia.shape != ib.shape:
        return [(0, 0, ia.shape[1], ia.shape[0])]
    mask = np.abs(ia - ib) > 40
    if not mask.any():
        return []
    cell = 16
    gh, gw = (mask.shape[0] + cell - 1) // cell, (mask.shape[1] + cell - 1) // cell
    grid = np.zeros((gh, gw), dtype=bool)
    ys, xs = np.nonzero(mask)
    grid[ys // cell, xs // cell] = True
    seen = np.zeros_like(grid)
    regions = []
    for gy, gx in zip(*np.nonzero(grid), strict=True):
        if seen[gy, gx]:
            continue
        stack, cells = [(gy, gx)], []
        seen[gy, gx] = True
        while stack:
            cy, cx = stack.pop()
            cells.append((cy, cx))
            for ny in range(cy - 2, cy + 3):  # bridge gaps of up to two cells
                for nx in range(cx - 2, cx + 3):
                    if 0 <= ny < gh and 0 <= nx < gw and grid[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        cy0, cx0 = min(c[0] for c in cells), min(c[1] for c in cells)
        cy1, cx1 = max(c[0] for c in cells), max(c[1] for c in cells)
        pad = 24
        regions.append((max(0, cx0 * cell - pad), max(0, cy0 * cell - pad),
                        min(ia.shape[1], (cx1 + 1) * cell + pad), min(ia.shape[0], (cy1 + 1) * cell + pad)))
    return regions


def cmd_compare(args: argparse.Namespace) -> int:
    da, db = Path(args.a), Path(args.b)
    ma = json.loads((da / "meta.json").read_text(encoding="utf-8"))
    mb = json.loads((db / "meta.json").read_text(encoding="utf-8"))
    if ma["suite"] != mb["suite"] or ma["mode"] != mb["mode"]:
        print("ERROR: different suites or modes.")
        return 2
    if ma["input_hash"] != mb["input_hash"] and not args.allow_input_change:
        diff = [k for k in ma["input_hash"] if ma["input_hash"].get(k) != mb["input_hash"].get(k)]
        print(f"ERROR: inputs differ in {diff}: tool and data changes would be mixed. Re-run the baseline on the same "
              "inputs (run --rev <commit>), or pass --allow-input-change for a documented re-baseline.")
        return 2
    if ma.get("required_hash", {}) != mb.get("required_hash", {}) and not args.allow_input_change:
        print("ERROR: ground truth (required/) differs between the runs: coverage metrics are not comparable. "
              "Re-run the baseline with the current ground truth.")
        return 2
    xa = json.loads((da / "metrics.json").read_text(encoding="utf-8"))
    xb = json.loads((db / "metrics.json").read_text(encoding="utf-8"))
    out = Path(args.out) if args.out else SCRATCH / f"compare_{da.name}__{db.name}"
    if out.exists():
        shutil.rmtree(out)
    (out / "regions").mkdir(parents=True)

    lines = [f"# {da.name} → {db.name}", "",
             f"- A: commit {ma['commit']} ({ma['rev']}), engine {ma['engine_src_hash']}",
             f"- B: commit {mb['commit']} ({mb['rev']}), engine {mb['engine_src_hash']}",
             f"- inputs identical: {ma['input_hash'] == mb['input_hash']}", "", "## Totals", "",
             "| Metric | A | B | Verdict |", "| :-- | --: | --: | :-- |"]
    worse_total = 0
    for k in METRICS:
        if k in xa["totals"] and k in xb["totals"]:  # a metric newer than one run is not compared
            a, b = xa["totals"].get(k, 0), xb["totals"].get(k, 0)
            v = _verdict(k, a, b)
            worse_total += v == "WORSE"
            lines.append(f"| {k} | {a} | {b} | {v} |")
    lines += ["", "## Per page (only metrics that changed)", "", "| Page | Metric | A | B | Verdict |", "| :-- | :-- | --: | --: | :-- |"]
    worse_pages: list[str] = []
    better_pages: list[str] = []
    for key in sorted(set(xa["pages"]) | set(xb["pages"])):
        ra, rb = xa["pages"].get(key, {}), xb["pages"].get(key, {})
        for k in METRICS:
            if ra and rb and (k in ra) != (k in rb):
                continue  # a metric newer than one of the runs
            a, b = ra.get(k, 0), rb.get(k, 0)
            if a != b:
                v = _verdict(k, a, b)
                lines.append(f"| {key} | {k} | {a} | {b} | {v} |")
                if v == "WORSE":
                    worse_pages.append(f"{key}:{k}")
                elif v == "better":
                    better_pages.append(f"{key}:{k}")
    ea = {_exp_key(e): e["pass"] for e in xa.get("expectations", [])}
    lines += ["", "## Expectations (B)", ""]
    for e in xb.get("expectations", []):
        before = ea.get(_exp_key(e))
        lines.append(f"- {_exp_label(e, before)} `{e['page']}` {e['check']}: {e['detail']} — {e.get('note', '')}")

    changed_pages: list[str] = []
    slow: list[str] = []
    ta, tb = xa.get("timing", {}), xb.get("timing", {})
    if ta and tb:
        lines += ["", "## Timing (wall-clock seconds)", ""]
        if ma.get("machine") != mb.get("machine"):
            lines.append(f"- machines differ ({ma.get('machine')} vs {mb.get('machine')}): timing not comparable")
        lines += ["| Dir | Step | A | B | Verdict |", "| :-- | :-- | --: | --: | :-- |"]
        for dname in sorted(set(ta) & set(tb)):
            for k in TIMING:
                if k in ta[dname] and k in tb[dname]:
                    a, b = ta[dname][k], tb[dname][k]
                    v = "SLOWER" if b > SLOW_RATIO * a and b - a > SLOW_MIN_S else "~"
                    if v == "SLOWER" and ma.get("machine") == mb.get("machine"):
                        slow.append(f"{dname}:{k} {a}s -> {b}s")
                    lines.append(f"| {dname} | {k} | {a} | {b} | {v} |")
    if ma["mode"] in ("render", "e2e"):
        lines += ["", "## Pixel changes (rendered previews)", ""]
        for img_b in sorted((db / "snap").glob("*.jpg")):
            img_a = da / "snap" / img_b.name
            if not img_a.is_file():
                continue
            regions = _diff_regions(img_a, img_b)
            if not regions:
                continue
            changed_pages.append(img_b.stem)
            ia, ib = Image.open(img_a).convert("RGB"), Image.open(img_b).convert("RGB")
            names = []
            for n, box in enumerate(regions[:40]):
                ca, cb = ia.crop(box), ib.crop(box)
                w, h = ca.size
                scale = max(1.0, 500 / max(1, w))
                ca = ca.resize((int(w * scale), int(h * scale)))
                cb = cb.resize((int(w * scale), int(h * scale)))
                pair = Image.new("RGB", (ca.width, ca.height * 2 + 6), (220, 0, 0))
                pair.paste(ca, (0, 0))
                pair.paste(cb, (0, ca.height + 6))
                name = f"{img_b.stem}_{n:02d}.png"
                pair.save(out / "regions" / name)
                names.append(name)
            lines.append(f"- `{img_b.stem}`: {len(regions)} region(s) — " + ", ".join(names[:40]))
        if not changed_pages:
            lines.append("- none: every page is pixel-identical")
    lines += ["", "## Review notes (fill in for every changed page before accepting)", ""]
    lines += [f"- `{p}`: " for p in changed_pages]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    regressed = [e for e in xb.get("expectations", []) if not e["pass"] and ea.get(_exp_key(e))]
    fixed = [e for e in xb.get("expectations", []) if e.get("xfail") and e["pass"] and not ea.get(_exp_key(e))]
    print(f"report -> {out / 'report.md'}")
    print(f"pages with pixel changes: {len(changed_pages)} | metric better: {len(better_pages)} | metric WORSE: {len(worse_pages)}"
          f" | totals WORSE: {worse_total} | expectations regressed: {len(regressed)} | open bugs fixed (XPASS): {len(fixed)}"
          f" | SLOWER: {len(slow)}")
    for w in worse_pages[:30]:
        print(f"  WORSE {w}")
    for w in slow:
        print(f"  SLOWER {w}")
    return 1 if (worse_pages or regressed or slow) else 0


def cmd_seed_required(args: argparse.Namespace) -> int:
    """Draft required/<work dir>/page_XXXX.json from a checked translation + its render; a human reviews every entry.

    Seeds one region per translated item (span union, English text from the spans), per repeat-rule match and per
    manual `box` item (text left empty: fill it in). Labels nobody translated must be ADDED by hand: that is the point.
    """
    wd = Path(args.dir)
    for tf in sorted((wd / "translations").glob("page_*.json")):
        page = int(tf.stem.split("_")[1])
        out = _gt_dir(wd) / f"page_{page:04d}.json"
        if out.exists() and not args.force:
            print(f"skip {out} (exists)")
            continue
        spans = {s["id"]: s for s in json.loads((wd / "pages" / f"page_{page:04d}_spans.json").read_text(encoding="utf-8"))["spans"]}
        tr = json.loads(tf.read_text(encoding="utf-8"))
        regions: list[dict[str, Any]] = []
        used: set[str] = set()
        for it in tr.get("items", []):
            sids = [s for s in it.get("span_ids") or [] if s in spans]
            if sids:
                bs = [spans[s]["box"] for s in sids]
                box = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
                text = " ".join(spans[s]["text"] for s in sids)
                used.update(sids)
                regions.append({"box": box, "text": text, "src": f"item {it['id']}"})
            elif it.get("box"):
                regions.append({"box": it["box"], "text": "", "src": f"manual {it['id']}", "todo": "fill English text"})
        lay_f = wd / "rendered" / f"page_{page:04d}_layout.json"
        if lay_f.is_file():
            for rec in json.loads(lay_f.read_text(encoding="utf-8")).get("translated", []):
                if not str(rec["id"]).startswith("RP"):
                    continue
                x1, y1, x2, y2 = rec["box"]
                inside = [s for sid, s in spans.items() if sid not in used
                          and x1 <= (s["box"][0] + s["box"][2]) / 2 <= x2 and y1 <= (s["box"][1] + s["box"][3]) / 2 <= y2]
                inside.sort(key=lambda s: (s["box"][1], s["box"][0]))
                if inside:
                    used.update(s["id"] for s in inside)
                    regions.append({"box": rec["box"], "text": " ".join(s["text"] for s in inside), "src": f"repeat {rec['id']}"})
        out.parent.mkdir(parents=True, exist_ok=True)
        body = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in regions)
        out.write_text(f'{{\n "page": {page},\n "regions": [\n{body}\n ]\n}}\n', encoding="utf-8")
        print(f"{out}: {len(regions)} region(s), {sum('todo' in r for r in regions)} to fill")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="measure one engine on a frozen suite")
    r.add_argument("--suite", choices=sorted(SUITES), required=True)
    r.add_argument("--rev", help="git revision to measure (temporary worktree); default: the working tree")
    mode = r.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="re-prepare the source PDFs and measure the prepare layer only")
    mode.add_argument("--e2e", action="store_true",
                      help="re-prepare, remap the frozen translations onto the new spans, then render (prepare changes end to end)")
    r.add_argument("--label", help="custom label (always goes to scratch/, never to official results/)")
    r.add_argument("--note", default="", help="free-text note stored in meta.json")
    r.add_argument("--force", action="store_true", help="overwrite an existing scratch result")
    r.set_defaults(func=cmd_run)
    c = sub.add_parser("compare", help="compare two result dirs (A = baseline, B = candidate)")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--out", help="report dir (default: scratch/compare_<A>__<B>)")
    c.add_argument("--allow-input-change", action="store_true", help="compare runs on different inputs (re-baseline)")
    c.set_defaults(func=cmd_compare)
    sr = sub.add_parser("seed-required", help="draft ground-truth required regions for a frozen work dir")
    sr.add_argument("dir")
    sr.add_argument("--force", action="store_true", help="overwrite existing drafts")
    sr.set_defaults(func=cmd_seed_required)
    args = ap.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
