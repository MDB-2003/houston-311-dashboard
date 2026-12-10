"""Clean one City pipe export into silver parquet for a target creation year."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import duckdb

from pipeline.paths import MONTHS, RAW_ROOT, REQUIRED, SILVER_ROOT, YEAR_URLS

HEADER_ALIASES = {
    "Sample Case Confilcts Notes": "Sample Case Conflicts Notes",
}


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def locate_header(raw: Path) -> tuple[list[str], int]:
    """Return normalized header fields and 0-based skip count for DuckDB."""
    with raw.open("rb") as handle:
        for number, binary in enumerate(handle, 1):
            line = binary.decode("utf-8-sig" if number == 1 else "utf-8").rstrip("\r\n")
            if not line or set(line) <= {"-"}:
                continue
            if line.startswith("----- 311") or line.startswith("Extract date-time"):
                continue
            if "|" in line and "Case Number" in line and "Created Date Local" in line:
                fields = [HEADER_ALIASES.get(part, part) for part in line.split("|")]
                return fields, number - 1
    raise ValueError(f"No recognizable header in {raw}")


def clean_year(year: int, raw: Path | None = None) -> dict:
    raw = Path(raw) if raw else RAW_ROOT / f"year={year}" / "export.txt"
    if not raw.exists():
        if year == 2025:
            candidate = RAW_ROOT.parent / "2025YTD(piped).txt"
            if candidate.exists():
                raw = candidate
        if not raw.exists():
            raise FileNotFoundError(f"Missing raw export for {year}: {raw}")

    fields, skip = locate_header(raw)
    missing = REQUIRED - set(fields)
    if missing:
        raise ValueError(f"Year {year}: missing columns {sorted(missing)}")

    out_dir = SILVER_ROOT / f"year={year}"
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet = out_dir / "requests.parquet"
    staging = out_dir / "_staging.parquet"

    # Quote columns that may contain spaces for DuckDB.
    col = {name: f'"{name}"' for name in fields}
    # Aggregate place only; addresses stay out of silver/public outputs.
    if "Customer SuperNeighborhood" in fields:
        place_sql = (
            f"COALESCE(NULLIF(upper(trim({col['Customer SuperNeighborhood']})), ''), 'Unknown')"
        )
    else:
        place_sql = "'Unknown'"
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
          WITH raw AS (
            SELECT * FROM read_csv(
              ?,
              delim='|',
              header=true,
              skip={skip},
              quote='',
              escape='',
              auto_detect=false,
              columns={{{", ".join(repr(name) + ": 'VARCHAR'" for name in fields)}}},
              ignore_errors=true,
              parallel=false
            )
          ),
          typed AS (
            SELECT
              {year} AS year,
              COALESCE({col['Case Number']}, '') AS case_number,
              try_strptime(
                regexp_replace(NULLIF(trim({col['Created Date Local']}), ''), '\\.\\d+$', ''),
                '%Y-%m-%d %H:%M:%S'
              ) AS created_ts,
              try_strptime(
                regexp_replace(NULLIF(trim({col['Closed Date']}), ''), '\\.\\d+$', ''),
                '%Y-%m-%d %H:%M:%S'
              ) AS closed_ts,
              COALESCE(NULLIF(trim({col['Department']}), ''), 'Unknown') AS department,
              COALESCE(NULLIF(trim({col['Incident Case Type']}), ''), 'Unknown') AS incident,
              COALESCE(NULLIF(trim({col['Status']}), ''), 'Unknown') AS status,
              COALESCE(NULLIF(trim({col['Channel']}), ''), 'Unknown') AS channel,
              {place_sql} AS place,
              try_strptime(
                regexp_replace(NULLIF(trim({col['Resolve By Time']}), ''), '\\.\\d+$', ''),
                '%Y-%m-%d %H:%M:%S'
              ) AS resolve_ts,
              try_strptime(
                regexp_replace(NULLIF(trim({col['Extract Date']}), ''), '\\.\\d+$', ''),
                '%Y-%m-%d %H:%M:%S'
              ) AS extract_ts
            FROM raw
            WHERE {col['Case Number']} IS DISTINCT FROM 'Case Number'
          ),
          filtered AS (
            SELECT * FROM typed
            WHERE created_ts IS NOT NULL
              AND year(created_ts) = {year}
          )
          SELECT
            year,
            case_number,
            strftime(created_ts, '%Y-%m-%d %H:%M:%S') AS created_local,
            COALESCE(strftime(closed_ts, '%Y-%m-%d %H:%M:%S'), '') AS closed,
            department,
            incident,
            status,
            channel,
            place,
            COALESCE(strftime(resolve_ts, '%Y-%m-%d %H:%M:%S'), '') AS resolve_by,
            COALESCE(strftime(extract_ts, '%Y-%m-%d %H:%M:%S'), '') AS extract_date,
            CASE
              WHEN closed_ts IS NOT NULL AND date_diff('second', created_ts, closed_ts) >= 0
              THEN date_diff('second', created_ts, closed_ts) / 3600.0
              ELSE NULL
            END AS duration_hours,
            CASE month(created_ts)
              WHEN 1 THEN 'Jan' WHEN 2 THEN 'Feb' WHEN 3 THEN 'Mar' WHEN 4 THEN 'Apr'
              WHEN 5 THEN 'May' WHEN 6 THEN 'Jun' WHEN 7 THEN 'Jul' WHEN 8 THEN 'Aug'
              WHEN 9 THEN 'Sep' WHEN 10 THEN 'Oct' WHEN 11 THEN 'Nov' ELSE 'Dec'
            END AS month
          FROM filtered
        ) TO ? (FORMAT PARQUET)
        """,
        [str(raw), str(staging)],
    )

    before = con.execute("SELECT COUNT(*) FROM read_parquet(?)", [str(staging)]).fetchone()[0]
    con.execute(
        """
        COPY (
          SELECT * FROM read_parquet(?)
          QUALIFY row_number() OVER (
            PARTITION BY case_number, created_local, closed, department, incident, status, channel, place, resolve_by, extract_date, duration_hours, month
            ORDER BY case_number
          ) = 1
        ) TO ? (FORMAT PARQUET)
        """,
        [str(staging), str(parquet)],
    )
    after = con.execute("SELECT COUNT(*) FROM read_parquet(?)", [str(parquet)]).fetchone()[0]
    other_year = con.execute(
        f"""
        SELECT COUNT(*) FROM read_csv(
          ?,
          delim='|',
          header=true,
          skip={skip},
          quote='',
          escape='',
          auto_detect=false,
          columns={{{", ".join(repr(name) + ": 'VARCHAR'" for name in fields)}}},
          ignore_errors=true,
          parallel=false
        )
        WHERE try_strptime(
          regexp_replace(NULLIF(trim({col['Created Date Local']}), ''), '\\.\\d+$', ''),
          '%Y-%m-%d %H:%M:%S'
        ) IS NOT NULL
          AND year(try_strptime(
            regexp_replace(NULLIF(trim({col['Created Date Local']}), ''), '\\.\\d+$', ''),
            '%Y-%m-%d %H:%M:%S'
          )) <> {year}
          AND {col['Case Number']} IS DISTINCT FROM 'Case Number'
        """,
        [str(raw)],
    ).fetchone()[0]
    con.close()
    staging.unlink(missing_ok=True)

    if after == 0:
        raise ValueError(f"Year {year}: no rows with creation year {year}")

    digest = sha256_file(raw)
    report = {
        "year": year,
        "source": str(raw),
        "sourceUrl": YEAR_URLS.get(year),
        "sourceSha256": digest,
        "sourceBytes": raw.stat().st_size,
        "rows": int(after),
        "duplicatesRemoved": int(before - after),
        "skippedOtherYear": int(other_year),
        "coverageNote": "2021 City export is Jul–Dec only; Jan–Jun link returns 404"
        if year == 2021
        else None,
        "parquet": str(parquet),
    }
    (out_dir / "clean-report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", type=int, choices=sorted(YEAR_URLS))
    parser.add_argument("--raw", type=Path, default=None)
    args = parser.parse_args()
    report = clean_year(args.year, args.raw)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
