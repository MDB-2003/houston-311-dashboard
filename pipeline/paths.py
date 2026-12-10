"""Shared filesystem locations for the five-year warehouse."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parent
DATA_ROOT = REPO_ROOT / "data"
RAW_ROOT = DATA_ROOT / "raw"
SILVER_ROOT = DATA_ROOT / "silver"
WAREHOUSE_DIR = PROJECT_ROOT / "warehouse"
DUCKDB_PATH = WAREHOUSE_DIR / "houston_311.duckdb"
YEARS_PUBLIC = PROJECT_ROOT / "public" / "data" / "years"
YEARS = (2021, 2022, 2023, 2024, 2025)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# Manual source URLs used for the one-time download (no scheduled polling).
YEAR_URLS = {
    2021: "https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-compressed.txt",
    2022: "https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2022.txt",
    2023: "https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2023.txt",
    2024: "https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2024.txt",
    2025: "https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2025.txt",
}

REQUIRED = {
    "Case Number",
    "Created Date Local",
    "Closed Date",
    "Resolve By Time",
    "Extract Date",
    "Department",
    "Incident Case Type",
    "Status",
    "Channel",
}
