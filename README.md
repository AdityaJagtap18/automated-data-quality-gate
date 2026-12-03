# Automated Data Quality Gate (POC 03)

A Python and Great Expectations data-quality gate that validates incoming retail order CSV files against explicit expectations, separates valid records from rejected records, and generates structured quality reports.

## Architecture

```text
Incoming CSV
     |
     v
Load dataset (pandas)
     |
     v
Great Expectations Checkpoint
     |
     +----------+
     |          |
     v          v
   PASS        FAIL
     |          |
     v          v
 Valid CSV    Rejected CSV (with rejection_reasons)
     |          |
     +-----+----+
           |
           v
  Quality Report (.json & .md)
```

## Validation Rules

| Column | Rule |
|---|---|
| `order_id` | Not null, unique |
| `customer_id` | Not null |
| `amount` | Not null, numeric type, strictly positive (`> 0`) |
| `discount` | Not null, numeric type, within `[0.0, 0.5]` |
| `timestamp` | Not null, matches `%Y-%m-%dT%H:%M:%SZ` |
| `status` | Not null, in `["completed", "processing", "shipped", "cancelled"]` |

## Usage

Start the Web UI:

```bash
.venv/bin/python app.py
```

Then open `http://127.0.0.1:8000` in your browser to run the clean/corrupted samples, upload a custom CSV, inspect rule results and separated records, and download the valid/rejected CSVs.

Run the clean vs. corrupted CLI demonstration:

```bash
.venv/bin/python main.py
```

Validate a specific CSV file:

```bash
.venv/bin/python main.py --input path/to/orders.csv --output-dir output
```

Run tests:

```bash
.venv/bin/python -m unittest discover -s tests -v
```
