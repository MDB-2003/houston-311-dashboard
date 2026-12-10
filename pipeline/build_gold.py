"""Build per-year gold snapshots, DuckDB tables, and cross-year attention index."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from pipeline.paths import (
    DUCKDB_PATH,
    MONTHS,
    PROJECT_ROOT,
    SILVER_ROOT,
    WAREHOUSE_DIR,
    YEARS,
    YEARS_PUBLIC,
)


def stage_replace(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def build_year_snapshot(year: int) -> dict:
    parquet = SILVER_ROOT / f"year={year}" / "requests.parquet"
    if not parquet.exists():
        raise FileNotFoundError(f"Missing silver parquet for {year}: {parquet}")
    frame = pd.read_parquet(parquet)
    cube: dict[tuple, list] = {}
    resolution_hours: dict[tuple, list] = {}
    ids: Counter = Counter()
    hours: list[float] = []
    maps = [Counter() for _ in range(5)]
    missing = negative = 0

    for row in frame.itertuples(index=False):
        key = (row.month, row.department, row.incident, row.status, row.channel)
        group = cube.setdefault(key, [0] * 10)
        samples = resolution_hours.setdefault(key, [])
        group[0] += 1
        closed_empty = not bool(row.closed)
        group[1] += closed_empty
        missing += closed_empty
        deadline = datetime.fromisoformat(row.resolve_by) if row.resolve_by else None
        extracted = datetime.fromisoformat(row.extract_date) if row.extract_date else None
        group[2] += (
            row.status == "Routed"
            and closed_empty
            and deadline is not None
            and extracted is not None
            and deadline < extracted
        )
        duration = row.duration_hours
        if duration is not None and duration == duration:  # not NaN
            if duration >= 0:
                hours.append(float(duration))
                samples.append(float(duration))
                group[3] += 1
                bucket = (
                    0
                    if duration < 24
                    else 1
                    if duration < 72
                    else 2
                    if duration < 168
                    else 3
                    if duration < 720
                    else 4
                )
                group[4 + bucket] += 1
            else:
                negative += 1
                group[9] += 1
        if row.case_number:
            ids[row.case_number] += 1
        for counts, value in zip(maps, key):
            counts[value] += 1

    if not hours:
        raise ValueError(f"Year {year}: no valid nonnegative resolution intervals")

    months, departments, incidents, statuses, channels = maps
    report_path = SILVER_ROOT / f"year={year}" / "clean-report.json"
    clean_report = json.loads(report_path.read_text()) if report_path.exists() else {}
    meta = {
        "year": year,
        "records": int(sum(months.values())),
        "uniqueCases": len(ids),
        "repeatedCaseIds": int(sum(v > 1 for v in ids.values())),
        "missingClosure": int(missing),
        "validResolution": len(hours),
        "negativeResolution": int(negative),
        "medianHours": float(statistics.median(hours)),
        "months": dict(months),
        "incidents": dict(incidents),
        "departments": dict(departments),
        "channels": dict(channels),
        "statuses": dict(statuses),
        "sourceSha256": clean_report.get("sourceSha256"),
        "coverageNote": clean_report.get("coverageNote"),
    }
    rows = [list(key) + counts + [resolution_hours[key]] for key, counts in cube.items()]
    identity = json.dumps({"meta": meta, "rows": rows}, sort_keys=True, separators=(",", ":"))
    meta["snapshotId"] = hashlib.sha256(identity.encode()).hexdigest()
    return {"meta": meta, "rows": rows}


def attention_for_year(meta: dict, top_n: int = 10) -> list[dict]:
    """Rank incidents by volume * median proxy using department-level unavailable;
    use incident volume and year median only as portfolio signal — documented formula.
    """
    # Per-incident medians need row samples; approximate attention from counts * year median
    # is weak. Better: compute from silver in DuckDB below. Placeholder filled in build_all.
    incidents = meta["incidents"]
    ranked = sorted(incidents.items(), key=lambda item: item[1], reverse=True)[:top_n]
    return [
        {
            "incident": name,
            "count": count,
            "share": count / meta["records"],
        }
        for name, count in ranked
    ]


def _rank_rows(rows: list[tuple], label_key: str) -> list[dict]:
    out = []
    for label, count, median_hours, valid_resolution, missing_closure in rows:
        med = float(median_hours) if median_hours is not None else None
        out.append(
            {
                label_key: label,
                "count": int(count),
                "medianHours": med,
                "validResolution": int(valid_resolution),
                "missingClosure": int(missing_closure),
                "attentionScore": float(count * med) if med is not None else float(count),
            }
        )
    return out


def dimension_stats(
    year: int,
    column: str,
    *,
    order: str,
    top_n: int = 15,
    min_count: int = 50,
    exclude_unknown: bool = False,
) -> list[dict]:
    """Rank a silver column by volume×median, slowest median, or volume."""
    if column not in {"incident", "department", "place"}:
        raise ValueError(f"Unsupported attention column: {column}")
    if order not in {"attention", "slowest", "volume"}:
        raise ValueError(f"Unsupported attention order: {order}")
    parquet = SILVER_ROOT / f"year={year}" / "requests.parquet"
    # place may be missing on older silver until re-clean; coalesce for safety.
    dim = f"COALESCE(NULLIF(trim(CAST({column} AS VARCHAR)), ''), 'Unknown')" if column == "place" else column
    where = f"WHERE {dim} <> 'Unknown'" if exclude_unknown else ""
    if order == "attention":
        order_sql = f"ORDER BY count * COALESCE(median_hours, 0) DESC LIMIT {top_n}"
    elif order == "slowest":
        order_sql = f"ORDER BY median_hours DESC NULLS LAST LIMIT {top_n}"
    else:
        order_sql = f"ORDER BY count DESC LIMIT {top_n}"
    con = duckdb.connect()
    try:
        cols = {row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet(?)", [str(parquet)]).fetchall()}
        if column == "place" and "place" not in cols:
            return []
        result = con.execute(
            f"""
            SELECT * FROM (
              SELECT
                {dim} AS label,
                COUNT(*)::BIGINT AS count,
                median(duration_hours) FILTER (WHERE duration_hours IS NOT NULL) AS median_hours,
                COUNT(duration_hours)::BIGINT AS valid_resolution,
                SUM(CASE WHEN closed = '' OR closed IS NULL THEN 1 ELSE 0 END)::BIGINT AS missing_closure
              FROM read_parquet(?)
              {where}
              GROUP BY 1
              HAVING COUNT(*) >= ?
            )
            {order_sql}
            """,
            [str(parquet), min_count],
        ).fetchall()
    finally:
        con.close()
    return _rank_rows(result, column)


def incident_attention(year: int, top_n: int = 15) -> list[dict]:
    return dimension_stats(year, "incident", order="attention", top_n=top_n)


def publish_year(snapshot: dict) -> Path:
    year = snapshot["meta"]["year"]
    year_dir = YEARS_PUBLIC / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(snapshot, separators=(",", ":")).encode()
    stage_replace(year_dir / "snapshot.json", payload)
    stage_replace(year_dir / "summary.json", json.dumps(snapshot["meta"], indent=2).encode() + b"\n")
    departments = dimension_stats(year, "department", order="attention", top_n=20, min_count=50)
    places = dimension_stats(
        year, "place", order="volume", top_n=15, min_count=50, exclude_unknown=True
    )
    attention = {
        "year": year,
        "formula": "attentionScore = incident_count * median_resolution_hours (valid intervals only; not a City SLA)",
        "incidents": incident_attention(year),
        "slowestIncidents": dimension_stats(year, "incident", order="slowest", top_n=10),
        "departments": departments,
        "places": places,
        "placeField": "Customer SuperNeighborhood",
        "topByVolume": attention_for_year(snapshot["meta"]),
        "medianHours": snapshot["meta"]["medianHours"],
        "records": snapshot["meta"]["records"],
        "notes": [
            "Department volume is a workload proxy, not staffing or labour capacity.",
            "Place rankings use Super Neighborhood aggregates only; addresses are not published.",
        ],
    }
    stage_replace(year_dir / "attention.json", json.dumps(attention, indent=2).encode() + b"\n")
    return year_dir


def refresh_duckdb(years: list[int]):
    WAREHOUSE_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("CREATE SCHEMA IF NOT EXISTS silver")
    con.execute("CREATE SCHEMA IF NOT EXISTS gold")
    for year in years:
        parquet = SILVER_ROOT / f"year={year}" / "requests.parquet"
        if not parquet.exists():
            continue
        con.execute(
            f"CREATE OR REPLACE TABLE silver.requests_{year} AS SELECT * FROM read_parquet(?)",
            [str(parquet)],
        )
    available = [y for y in years if (SILVER_ROOT / f"year={y}" / "requests.parquet").exists()]
    if available:
        unions = " UNION ALL BY NAME ".join(
            f"SELECT * FROM silver.requests_{y}" for y in available
        )
        con.execute(f"CREATE OR REPLACE VIEW silver.requests AS {unions}")
        con.execute(
            """
            CREATE OR REPLACE TABLE gold.year_summary AS
            SELECT
              year,
              COUNT(*)::BIGINT AS records,
              COUNT(DISTINCT NULLIF(case_number, ''))::BIGINT AS unique_cases,
              median(duration_hours) FILTER (WHERE duration_hours IS NOT NULL) AS median_hours,
              COUNT(duration_hours)::BIGINT AS valid_resolution,
              SUM(CASE WHEN closed = '' OR closed IS NULL THEN 1 ELSE 0 END)::BIGINT AS missing_closure
            FROM silver.requests
            GROUP BY 1
            ORDER BY 1
            """
        )
    con.close()


def write_index(years: list[int]):
    entries = []
    for year in years:
        summary_path = YEARS_PUBLIC / str(year) / "summary.json"
        attention_path = YEARS_PUBLIC / str(year) / "attention.json"
        if not summary_path.exists():
            continue
        summary = json.loads(summary_path.read_text())
        attention = json.loads(attention_path.read_text()) if attention_path.exists() else {}
        entries.append(
            {
                "year": year,
                "records": summary["records"],
                "medianHours": summary["medianHours"],
                "missingClosure": summary["missingClosure"],
                "snapshotId": summary["snapshotId"],
                "coverageNote": summary.get("coverageNote"),
                "topAttention": (attention.get("incidents") or [])[:5],
            }
        )
    index = {
        "years": entries,
        "defaultYear": entries[-1]["year"] if entries else None,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "notes": [
            "Manual one-time ingest for portfolio; no automatic City scrape or refresh.",
            "2021 coverage is Jul–Dec only because the City Jan–Jun link returns 404.",
            "attentionScore = count * median resolution hours; not an official SLA metric.",
        ],
    }
    stage_replace(YEARS_PUBLIC / "index.json", json.dumps(index, indent=2).encode() + b"\n")
    # Compatibility: keep src/data/summary.json pointing at default year for existing imports.
    if entries:
        default = entries[-1]["year"]
        summary = json.loads((YEARS_PUBLIC / str(default) / "summary.json").read_text())
        stage_replace(
            PROJECT_ROOT / "src" / "data" / "summary.json",
            json.dumps(summary, indent=2).encode() + b"\n",
        )
        snap = (YEARS_PUBLIC / str(default) / "snapshot.json").read_bytes()
        stage_replace(
            PROJECT_ROOT / "public" / "data" / "snapshots" / f"{summary['snapshotId']}.json",
            snap,
        )
        stage_replace(PROJECT_ROOT / "public" / "data" / "analytics.json", snap)
    return index


def build_years(years: list[int]) -> dict:
    built = []
    for year in years:
        snapshot = build_year_snapshot(year)
        publish_year(snapshot)
        built.append({"year": year, "records": snapshot["meta"]["records"], "snapshotId": snapshot["meta"]["snapshotId"]})
    refresh_duckdb(years)
    index = write_index(years)
    return {"built": built, "indexYears": [e["year"] for e in index["years"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, default=list(YEARS))
    args = parser.parse_args()
    result = build_years(args.years)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
