"""Regression benchmark for Luka-Canvas (developer tool, never used when translating documents).

Two commands, run from the repo root (see dev/BENCHMARKS.md for the full procedure):

    python dev/bench.py run --suite core [--rev HEAD] [--prepare] [--label NAME]   # core = main suite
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

plus the pass/fail checks of dev/bench_expectations.json. `meta.json` records commit, dirty state, a hash of the
engine source and a hash of every input dir, so `compare` can refuse to compare runs on different inputs.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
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

SUITES: dict[str, dict[str, Any]] = {
    # Secondary regression set (native-text PDFs, fully translated pages). Replaced `multi` on 2026-12-03:
    # t03/t06b (a few items on huge pages), t08/t11 (scanned parts lists) and t10 (no translation) dropped.
    "native": {"base": BENCH / "suite-multi", "dirs": ["t01", "t02", "t04", "t05", "t07", "t09"]},
    "jis": {"base": BENCH / "jis-acq", "dirs": ["work_690842b"]},
    # Main suite since 2026-12-03: complex technical pages only (outlined-vector CAD, dense tables,
    # scans with old OCR layers, rotated chart labels). See dev/BENCHMARKS.md §2.
    "core": {"paths": {
        "jis": BENCH / "jis-acq" / "work_690842b",
        "airtac": BENCH / "suite-core" / "airtac",
        "misumi": BENCH / "suite-core" / "misumi",
        "hiwin": BENCH / "suite-core" / "hiwin",
        "mindman": BENCH / "suite-core" / "mindman",
        "nasa": BENCH / "suite-core" / "nasa",
        "jhf": BENCH / "suite-core" / "jhf",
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
}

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


def _run_cli(src: Path, *args: str, allow_fail: bool = False) -> str:
    proc = subprocess.run(
        [sys.executable, str(src / "cli.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if proc.returncode != 0 and not allow_fail:
        raise RuntimeError(f"cli {' '.join(args[:2])} failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    return proc.stdout


# ----------------------------------------------------------------------------------------------- layer metrics
def _prepare_metrics(wd: Path, page: int) -> dict[str, Any]:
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
    return {
        "spans": len(spans),
        "rule_crossing_spans": crossing,
        "pipe_spans": sum("|" in s["text"] for s in spans),
        "noise_spans": sum(1 for s in spans if is_noise_span(s)),
        "ocr_conf": round(statistics.mean(confs), 2) if confs else 0.0,
    }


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
    if kind == "item_min_size":
        lay = json.loads((wd / "rendered" / f"{tag}_layout.json").read_text(encoding="utf-8"))
        px, py = exp["near"]
        cands = [r for r in lay["translated"] if r["text"] == exp["text"]]
        if not cands:
            return False, f"no item with text {exp['text']!r}"
        best = min(cands, key=lambda r: abs((r["box"][0] + r["box"][2]) / 2 - px) + abs((r["box"][1] + r["box"][3]) / 2 - py))
        ok = best["size_px"] >= exp["min"]
        return ok, f"{exp['text']!r} drawn at {best['size_px']}px (min {exp['min']})"
    if kind == "max_metric":
        val = row.get(exp["metric"], 0)
        return val <= exp["max"], f"{exp['metric']}={val} (max {exp['max']})"
    return False, f"unknown check {kind!r}"


_RENDER_CHECKS = {"item_min_size", "max_metric"}


def _run_expectations(
    suite: str, pages: dict[str, dict[str, Any]], dirs: dict[str, Path], mode: str
) -> list[dict[str, Any]]:
    """Evaluate dev/bench_expectations.json; a '*' page check passes only if it holds on every page."""
    if not EXPECTATIONS.is_file():
        return []
    spec = json.loads(EXPECTATIONS.read_text(encoding="utf-8")).get(suite, [])
    out = []
    for exp in spec:
        if mode == "prepare" and exp["check"] in _RENDER_CHECKS:
            continue
        targets = [k for k in pages if fnmatch.fnmatchcase(k, exp["page"])]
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
        if any(c in exp["page"] for c in "*?["):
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
        out = (RESULTS if official else SCRATCH) / f"{args.suite}_{label}{'_prep' if args.prepare else ''}"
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
        for dname, src_wd in _suite_dirs(suite).items():
            input_hash[dname] = _sha_files(_input_files(src_wd))
            wd = tmp / "work" / dname
            if args.prepare:
                man = json.loads((src_wd / "manifest.json").read_text(encoding="utf-8"))
                spec = ",".join(str(p["page"]) for p in man["pages"])
                _run_cli(src, "--mode", "prepare", man["source_pdf"], "--work-dir", str(wd), "--pages", spec)
            else:
                shutil.copytree(src_wd, wd, ignore=shutil.ignore_patterns("rendered", "rendered_previews"))
            dirs[dname] = wd
            page_nums = sorted(int(p.stem.split("_")[1]) for p in (wd / "pages").glob("page_*_spans.json"))
            if args.prepare:
                for p in page_nums:
                    pages[f"{dname}/p{p}"] = _prepare_metrics(wd, p)
                continue
            # schema errors (e.g. GROUP_SPREAD) exit non-zero but are measured, not fatal
            warns = _render_warnings(_run_cli(src, "--mode", "render", "--work-dir", str(wd), allow_fail=True))
            pdf = tmp / f"{dname}.pdf"
            _run_cli(src, "--mode", "build-pdf", "--work-dir", str(wd), "--out-pdf", str(pdf))
            pdfm = _pdf_metrics(pdf)
            tr_pages = sorted(int(p.stem.split("_")[1]) for p in (wd / "translations").glob("page_*.json"))
            for p in tr_pages:
                row = _prepare_metrics(wd, p)
                row.update(_typography(wd, p))
                for k in ("OVERFLOW", "TINY_FONT", "BOX_COLLISION", "OUT_OF_BOUNDS", "errors", "untranslated_spans"):
                    row[k] = warns.get(p, Counter()).get(k, 0)
                row["outside_changed_px"] = _outside_changed(wd, p)
                for k, vals in pdfm.items():  # the exported PDF holds every source page, in source order
                    row[k] = vals[p - 1] if p - 1 < len(vals) else -1
                pages[f"{dname}/p{p}"] = row
                prev = wd / "rendered_previews" / f"page_{p:04d}.jpg"
                if prev.is_file():
                    shutil.copyfile(prev, stage / "snap" / f"{dname}_p{p}.jpg")
        expectations = _run_expectations(args.suite, pages, dirs, "prepare" if args.prepare else "render")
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
            "mode": "prepare" if args.prepare else "render",
            "engine_src_hash": _sha_files(list(src.glob("*.py"))),
            "input_hash": input_hash,
            "date": _dt.datetime.now().isoformat(timespec="seconds"),
            "note": args.note,
        }
        (stage / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        (stage / "metrics.json").write_text(
            json.dumps({"totals": dict(totals), "pages": pages, "expectations": expectations}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stage), str(out))
        failed = [e for e in expectations if not e["pass"]]
        print(f"[{args.suite}] {label} -> {out}")
        print("totals: " + ", ".join(f"{k}={totals[k]}" for k in METRICS if k in totals))
        print(f"expectations: {len(expectations) - len(failed)}/{len(expectations)} pass")
        for e in failed:
            print(f"  FAIL {e['page']} {e['check']}: {e['detail']}  ({e.get('note', '')})")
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
        if k in xa["totals"] or k in xb["totals"]:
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
            a, b = ra.get(k, 0), rb.get(k, 0)
            if a != b:
                v = _verdict(k, a, b)
                lines.append(f"| {key} | {k} | {a} | {b} | {v} |")
                if v == "WORSE":
                    worse_pages.append(f"{key}:{k}")
                elif v == "better":
                    better_pages.append(f"{key}:{k}")
    ea = {(e["page"], e["check"], e.get("note", "")): e["pass"] for e in xa.get("expectations", [])}
    lines += ["", "## Expectations (B)", ""]
    for e in xb.get("expectations", []):
        before = ea.get((e["page"], e["check"], e.get("note", "")))
        flag = "PASS" if e["pass"] else ("**REGRESSED**" if before else "FAIL")
        lines.append(f"- {flag} `{e['page']}` {e['check']}: {e['detail']} — {e.get('note', '')}")

    changed_pages: list[str] = []
    if ma["mode"] == "render":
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

    regressed = [e for e in xb.get("expectations", []) if not e["pass"] and ea.get((e["page"], e["check"], e.get("note", "")))]
    print(f"report -> {out / 'report.md'}")
    print(f"pages with pixel changes: {len(changed_pages)} | metric better: {len(better_pages)} | metric WORSE: {len(worse_pages)}"
          f" | totals WORSE: {worse_total} | expectations regressed: {len(regressed)}")
    for w in worse_pages[:30]:
        print(f"  WORSE {w}")
    return 1 if (worse_pages or regressed) else 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="measure one engine on a frozen suite")
    r.add_argument("--suite", choices=sorted(SUITES), required=True)
    r.add_argument("--rev", help="git revision to measure (temporary worktree); default: the working tree")
    r.add_argument("--prepare", action="store_true", help="re-prepare the source PDFs and measure the prepare layer only")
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
    args = ap.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
