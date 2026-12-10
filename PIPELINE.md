# Five-year pipeline (manual)

Scope: **2021–2025**. No scheduled scrape or auto-update.

## Layout

| Path | Contents |
|---|---|
| `../data/raw/year=YYYY/export.txt` | City pipe exports (gitignored) |
| `../data/silver/year=YYYY/requests.parquet` | Cleaned analytics columns |
| `warehouse/houston_311.duckdb` | DuckDB silver/gold tables |
| `public/data/years/YYYY/` | `summary.json`, `snapshot.json`, `attention.json` |
| `public/data/years/index.json` | Year list + top attention teasers |

## One-time commands

```sh
# Optional: re-seed 2025 from the existing cleaned CSV
npm run pipeline:seed-2025

# Clean raw years that exist under ../data/raw, then publish gold
npm run pipeline:build

# Or specific years after placing export.txt files:
warehouse/.venv/bin/python -m pipeline.clean_year 2024
warehouse/.venv/bin/python -m pipeline.build_gold --years 2021 2022 2023 2024 2025
```

## Attention score

`attentionScore = incident_count × median_resolution_hours` for incidents with ≥50 records.  
This is a portfolio ranking aid, **not** a City SLA metric.

## 2021 note

Only the Jul–Dec City file is available. The Jan–Jun link returns HTTP 404.
