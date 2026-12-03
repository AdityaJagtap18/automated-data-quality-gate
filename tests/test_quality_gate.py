"""Tests for the Automated Data Quality Gate."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.data_generator import generate_sample_datasets
from src.quality_gate import run_quality_gate


class TestQualityGate(unittest.TestCase):
    """Integration tests for clean and corrupted order datasets."""

    def test_clean_orders_pass_all_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            clean_path, _ = generate_sample_datasets(tmp_path / "data")
            report = run_quality_gate(clean_path, tmp_path / "output")

            self.assertTrue(report.overall_passed)
            self.assertEqual(report.total_rows, 20)
            self.assertEqual(report.valid_rows, 20)
            self.assertEqual(report.rejected_rows, 0)
            self.assertEqual(report.rules_failed, 0)

            valid_df = pd.read_csv(report.valid_output_path)
            rejected_df = pd.read_csv(report.rejected_output_path)
            self.assertEqual(len(valid_df), 20)
            self.assertEqual(len(rejected_df), 0)

    def test_corrupted_orders_isolate_all_defects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            _, corrupted_path = generate_sample_datasets(tmp_path / "data")
            report = run_quality_gate(corrupted_path, tmp_path / "output")

            self.assertFalse(report.overall_passed)
            self.assertEqual(report.total_rows, 21)
            self.assertEqual(report.valid_rows, 14)
            self.assertEqual(report.rejected_rows, 7)
            self.assertEqual(report.rules_failed, 6)

            valid_df = pd.read_csv(report.valid_output_path)
            rejected_df = pd.read_csv(report.rejected_output_path)
            self.assertEqual(len(valid_df), 14)
            self.assertEqual(len(rejected_df), 7)

            # No rejected records or violations leak into valid output
            self.assertEqual(valid_df["order_id"].isna().sum(), 0)
            self.assertEqual(valid_df["customer_id"].isna().sum(), 0)
            self.assertTrue(valid_df["order_id"].is_unique)
            self.assertTrue((valid_df["amount"] > 0).all())
            self.assertTrue(((valid_df["discount"] >= 0.0) & (valid_df["discount"] <= 0.5)).all())
            for bad_id in ("ORD-1003", "ORD-2001", "ORD-2002", "ORD-2003", "ORD-2004"):
                self.assertNotIn(bad_id, set(valid_df["order_id"]))

            # Rejected records carry non-empty rejection reasons
            self.assertTrue(rejected_df["rejection_reasons"].notna().all())

            # JSON and Markdown reports exist and match summary counts
            report_json = json.loads(Path(report.report_json_path).read_text(encoding="utf-8"))
            self.assertFalse(report_json["overall_passed"])
            self.assertEqual(report_json["rejected_rows"], 7)
            self.assertTrue(Path(report.report_md_path).exists())


if __name__ == "__main__":
    unittest.main()
