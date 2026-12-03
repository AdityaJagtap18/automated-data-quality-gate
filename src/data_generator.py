"""Synthetic retail-orders CSV generator for the Automated Data Quality Gate POC."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

COLUMNS = [
    "order_id",
    "customer_id",
    "amount",
    "discount",
    "timestamp",
    "status",
]


def build_clean_orders(num_rows: int = 20) -> list[dict[str, object]]:
    """Return a list of valid synthetic retail order records."""
    base_time = datetime(2026, 11, 1, 9, 0, 0, tzinfo=timezone.utc)
    statuses = ["completed", "processing", "shipped"]
    rows: list[dict[str, object]] = []

    for idx in range(1, num_rows + 1):
        ts = base_time + timedelta(hours=idx * 3)
        rows.append(
            {
                "order_id": f"ORD-{1000 + idx}",
                "customer_id": f"CUST-{200 + ((idx - 1) % 8) + 1}",
                "amount": round(25.50 + idx * 12.75, 2),
                "discount": round((idx % 5) * 0.05, 2),  # 0.00 to 0.20 (allowed: 0.00 - 0.50)
                "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "status": statuses[idx % len(statuses)],
            }
        )
    return rows


def build_corrupted_orders() -> list[dict[str, object]]:
    """Return a dataset containing both valid rows and deliberately injected defects."""
    rows = build_clean_orders(num_rows=15)

    # Inject deliberate data-quality violations:
    # 1. Missing customer_id
    rows.append(
        {
            "order_id": "ORD-2001",
            "customer_id": "",
            "amount": 120.00,
            "discount": 0.10,
            "timestamp": "2026-11-05T10:15:00Z",
            "status": "completed",
        }
    )
    # 2. Duplicate order_id (duplicates ORD-1003)
    rows.append(
        {
            "order_id": "ORD-1003",
            "customer_id": "CUST-203",
            "amount": 63.75,
            "discount": 0.15,
            "timestamp": "2026-11-01T18:00:00Z",
            "status": "completed",
        }
    )
    # 3. Negative transaction amount
    rows.append(
        {
            "order_id": "ORD-2002",
            "customer_id": "CUST-204",
            "amount": -49.99,
            "discount": 0.05,
            "timestamp": "2026-11-05T11:30:00Z",
            "status": "completed",
        }
    )
    # 4. Invalid timestamp
    rows.append(
        {
            "order_id": "ORD-2003",
            "customer_id": "CUST-205",
            "amount": 89.00,
            "discount": 0.00,
            "timestamp": "2026-13-45-invalid",
            "status": "processing",
        }
    )
    # 5. Discount outside allowed range [0.0, 0.5]
    rows.append(
        {
            "order_id": "ORD-2004",
            "customer_id": "CUST-206",
            "amount": 210.00,
            "discount": 0.85,
            "timestamp": "2026-11-05T14:00:00Z",
            "status": "shipped",
        }
    )
    # 6. Missing order_id and negative discount (multiple violations on one row)
    rows.append(
        {
            "order_id": "",
            "customer_id": "CUST-207",
            "amount": 55.00,
            "discount": -0.10,
            "timestamp": "2026-11-05T16:45:00Z",
            "status": "processing",
        }
    )
    return rows


def write_csv(rows: list[dict[str, object]], output_path: Path) -> Path:
    """Write order records to a CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def generate_sample_datasets(data_dir: Path) -> tuple[Path, Path]:
    """Generate clean_orders.csv and corrupted_orders.csv in data_dir."""
    clean_path = write_csv(build_clean_orders(), data_dir / "clean_orders.csv")
    corrupted_path = write_csv(build_corrupted_orders(), data_dir / "corrupted_orders.csv")
    return clean_path, corrupted_path
