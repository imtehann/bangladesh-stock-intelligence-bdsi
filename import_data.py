"""Import a reviewed CSV with explicit point-in-time provenance."""
import argparse
import csv
import math
from datetime import date
from pathlib import Path
from .data import SCHEMAS, NUMERIC, ROOT
from .sources import read_records, write_records

KEYS = {"financials": ("symbol", "fiscal_end", "basis", "available_on"),
        "prices": ("symbol", "date", "available_on"), "market": ("date",),
        "evidence": ("symbol", "indicator", "available_on"), "sectors": ("date", "sector"),
        "economy": ("date", "indicator"),
        "disclosures": ("source_url",), "companies": ("symbol",)}

def validate(name, rows, today=None):
    today = today or date.today().isoformat()
    if not rows:
        raise ValueError("CSV has no rows")
    for row in rows:
        if set(row) != set(SCHEMAS[name]):
            raise ValueError("CSV columns must match the template")
        if name == "companies":
            if not all(row.get(k) for k in ("symbol", "name", "sector", "source_url", "verified_on")):
                raise ValueError("Company fields cannot be blank")
            if row["verified_on"]:
                date.fromisoformat(row["verified_on"])
            if row.get("market_cap_mn") not in ("", None) and not math.isfinite(float(row["market_cap_mn"])):
                raise ValueError("Invalid market cap")
            continue
        for col in ("available_on", "retrieved_on", "published_on", "fiscal_end", "date"):
            value = row.get(col)
            if value:
                date.fromisoformat(value)
                if value > today:
                    raise ValueError(f"{col} is in the future")
        if not row.get("available_on") or not row.get("retrieved_on") or not row.get("source_url"):
            raise ValueError("Source and availability dates are required")
        if not row["source_url"].startswith("https://"):
            raise ValueError("Live records need a public source URL")
        if row.get("published_on") and row["available_on"] < row["published_on"]:
            raise ValueError("Availability cannot precede publication")
        if row.get("fiscal_end") and row["available_on"] < row["fiscal_end"]:
            raise ValueError("Availability cannot precede the fiscal period end")
        if row.get("date") and row["available_on"] < row["date"]:
            raise ValueError("Availability cannot precede the observation")
        if row.get("verification") not in ("reviewed", "extracted", "official-list"):
            raise ValueError("Unknown verification status")
        numeric = NUMERIC | ({"value"} if name == "economy" else set())
        for col in set(row) & numeric:
            if row[col] not in ("", None) and not math.isfinite(float(row[col])):
                raise ValueError(f"Invalid numeric field {col}")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("table", choices=SCHEMAS)
    p.add_argument("file", type=Path)
    a = p.parse_args()
    with a.file.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    validate(a.table, rows)
    folder = ROOT / "data" / "live"
    existing = read_records(folder, a.table)
    key = lambda r: tuple(r.get(k, "") for k in KEYS[a.table])
    indexed = {key(r): r for r in existing}
    for row in rows:
        k = key(row)
        if k in indexed and indexed[k] != row:
            raise ValueError("Conflicting existing record. Use a later availability date for revisions.")
        indexed[k] = row
    write_records(folder, a.table, list(indexed.values()))
    print(f"Stored {len(rows)} {a.table} records")

if __name__ == "__main__":
    main()
