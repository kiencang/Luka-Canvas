"""Regression metrics for rendered pages (developer tool, not used when translating documents).

Usage (from repo root, after `prepare` + translations exist in each work dir):

    python dev/layout_metrics.py --work work --glob "t*" --out work/metrics_baseline.json [--render] [--snap DIR]

Per page it records render warnings by type and typography-consistency numbers computed from
`rendered/page_XXXX_layout.json`:

* ``shrunk``      - items drawn below 80% of their source size
* ``cohort_spread`` - mean (max-min) of chosen/source size ratio inside cohorts of >=3 items that share a source size
* ``family_mix``  - cohorts that mix normal and condensed fonts
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

RENDER_LINE = re.compile(r"\[RENDER OK\] page (\d+): (\d+) items \| warnings: (\d+) \| errors: (\d+)")
WARN_TYPE = re.compile(r"\((OVERFLOW|TINY_FONT|BOX_COLLISION|OUT_OF_BOUNDS|UNTRANSLATED_HINT)\)")


def _render(work_dir: Path, repo: Path) -> dict[int, Counter]:
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(repo / "tools" / "render_pdf.ps1"),
         "-Action", "Render", "-WorkDir", str(work_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=repo, check=False,
    )
    per_page: dict[int, Counter] = defaultdict(Counter)
    current = None
    for line in proc.stdout.splitlines():
        m = RENDER_LINE.search(line)
        if m:
            current = int(m.group(1))
            per_page[current]["errors"] += int(m.group(4))
            continue
        t = WARN_TYPE.search(line)
        pg = re.search(r"page (\d+)", line)
        if t and pg:
            per_page[int(pg.group(1))][t.group(1)] += 1
        elif line.startswith("ERROR") and pg:
            per_page[int(pg.group(1))]["ERROR_LINES"] += 1
    return per_page


def _typography(work_dir: Path, page: int) -> dict:
    tag = f"page_{page:04d}"
    lay_p = work_dir / "rendered" / f"{tag}_layout.json"
    tr_p = work_dir / "translations" / f"{tag}.json"
    sp_p = work_dir / "pages" / f"{tag}_spans.json"
    if not (lay_p.is_file() and tr_p.is_file() and sp_p.is_file()):
        return {}
    lay = json.loads(lay_p.read_text(encoding="utf-8"))
    tr = json.loads(tr_p.read_text(encoding="utf-8"))
    spans = {s["id"]: s for s in json.loads(sp_p.read_text(encoding="utf-8"))["spans"]}
    src_size = {}
    for it in tr.get("items", []):
        sids = it.get("span_ids") or []
        if sids and sids[0] in spans:
            src_size[it["id"]] = int((spans[sids[0]].get("style") or {}).get("size_px") or 0)
    ratios, cohorts = [], defaultdict(list)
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
            if len({f for _, f in items}) > 1:
                mixes += 1
    return {
        "items": len(ratios),
        "shrunk": sum(1 for r in ratios if r < 0.8),
        "cohort_spread": round(statistics.mean(spreads), 3) if spreads else 0.0,
        "family_mix": mixes,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="work")
    ap.add_argument("--glob", default="t*")
    ap.add_argument("--exclude", default="t06", help="work dirs to skip (comma separated)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--render", action="store_true", help="re-render every work dir before measuring")
    ap.add_argument("--snap", help="copy rendered previews here (keeps before/after images)")
    args = ap.parse_args()
    repo = Path(__file__).resolve().parents[1]
    work = (repo / args.work).resolve()
    skip = set(args.exclude.split(",")) if args.exclude else set()
    result: dict[str, dict] = {}
    for wd in sorted(work.glob(args.glob)):
        if not wd.is_dir() or wd.name in skip or not (wd / "translations").is_dir():
            continue
        warns = _render(wd, repo) if args.render else {}
        for tr in sorted((wd / "translations").glob("page_*.json")):
            page = int(tr.stem.split("_")[1])
            row = _typography(wd, page)
            row["warnings"] = dict(warns.get(page, {}))
            result[f"{wd.name}/p{page}"] = row
            if args.snap:
                prev = wd / "rendered_previews" / f"page_{page:04d}.jpg"
                if prev.is_file():
                    dest = Path(args.snap) / f"{wd.name}_p{page}.jpg"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(prev, dest)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tot = Counter()
    for row in result.values():
        for k in ("items", "shrunk", "family_mix"):
            tot[k] += row.get(k, 0)
        for k, v in row.get("warnings", {}).items():
            tot[k] += v
    spreads = [r["cohort_spread"] for r in result.values() if r.get("cohort_spread")]
    print(f"pages={len(result)} totals={dict(tot)} mean_cohort_spread={statistics.mean(spreads) if spreads else 0:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
