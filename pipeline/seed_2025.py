"""Load the existing cleaned 2025 CSV into silver without re-parsing the raw export."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from pipeline.paths import DATA_ROOT, MONTHS, SILVER_ROOT


def parse_naive(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        result = datetime.fromisoformat(text)
    except ValueError:
        return None
    if result.tzinfo is not None:
        raise ValueError("Timezone-aware timestamps are unsupported")
    return result


def main():
    source = DATA_ROOT / "houston_311_2025_cleaned.csv"
    if not source.exists():
        raise SystemExit(f"Missing {source}")
    frame = pd.read_csv(source, low_memory=False)
    rows = []
    for row in frame.to_dict(orient="records"):
        created = parse_naive(row.get("Created Date Local"))
        if created is None or created.year != 2025:
            continue
        closed = parse_naive(row.get("Closed Date"))
        deadline = parse_naive(row.get("Resolve By Time"))
        extracted = parse_naive(row.get("Extract Date"))
        duration = None
        if closed is not None:
            hours = (closed - created).total_seconds() / 3600
            if hours >= 0:
                duration = hours
        place = str(row.get("Customer SuperNeighborhood") or "").strip().upper()
        rows.append(
            {
                "year": 2025,
                "case_number": str(row.get("Case Number") or ""),
                "created_local": created.isoformat(sep=" ", timespec="seconds"),
                "closed": closed.isoformat(sep=" ", timespec="seconds") if closed else "",
                "department": row.get("Department") or "Unknown",
                "incident": row.get("Incident Case Type") or "Unknown",
                "status": row.get("Status") or "Unknown",
                "channel": row.get("Channel") or "Unknown",
                "place": place or "Unknown",
                "resolve_by": deadline.isoformat(sep=" ", timespec="seconds") if deadline else "",
                "extract_date": extracted.isoformat(sep=" ", timespec="seconds") if extracted else "",
                "duration_hours": duration,
                "month": MONTHS[created.month - 1],
            }
        )
    out = pd.DataFrame(rows)
    out_dir = SILVER_ROOT / "year=2025"
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet = out_dir / "requests.parquet"
    out.to_parquet(parquet, index=False)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    report = {
        "year": 2025,
        "source": str(source),
        "sourceSha256": digest,
        "sourceBytes": source.stat().st_size,
        "rows": int(len(out)),
        "duplicatesRemoved": 0,
        "skippedOtherYear": 0,
        "coverageNote": None,
        "parquet": str(parquet),
        "seededFromCleanedCsv": True,
    }
    (out_dir / "clean-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
