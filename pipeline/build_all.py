"""One-shot manual build: clean available years, then publish gold + index."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from pipeline.build_gold import build_years
from pipeline.clean_year import clean_year
from pipeline.paths import RAW_ROOT, YEARS


def ensure_2025_raw():
    """Reuse the existing local 2025 dump if year=2025/export.txt is absent."""
    target = RAW_ROOT / "year=2025" / "export.txt"
    if target.exists() and target.stat().st_size > 0:
        return target
    source = RAW_ROOT.parent / "2025YTD(piped).txt"
    if not source.exists():
        raise FileNotFoundError("Missing 2025 raw export")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        # Hardlink when possible to avoid another 382MB copy.
        try:
            target.hardlink_to(source)
        except OSError:
            shutil.copy2(source, target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, default=list(YEARS))
    parser.add_argument("--skip-clean", action="store_true")
    args = parser.parse_args()

    ensure_2025_raw()
    reports = []
    available = []
    for year in args.years:
        raw = RAW_ROOT / f"year={year}" / "export.txt"
        if year == 2025:
            ensure_2025_raw()
            raw = RAW_ROOT / "year=2025" / "export.txt"
        if not raw.exists():
            print(json.dumps({"year": year, "status": "skipped_missing_raw"}))
            continue
        if not args.skip_clean:
            report = clean_year(year, raw)
            reports.append(report)
            print(json.dumps({"year": year, "status": "cleaned", "rows": report["rows"]}))
        available.append(year)

    if not available:
        raise SystemExit("No years available to build")
    result = build_years(available)
    print(json.dumps({"cleanReports": len(reports), **result}, indent=2))


if __name__ == "__main__":
    main()
