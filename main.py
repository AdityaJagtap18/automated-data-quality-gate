"""CLI entry point for the Automated Data Quality Gate POC."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.data_generator import generate_sample_datasets
from src.quality_gate import ValidationReport, run_quality_gate


def print_report_summary(report: ValidationReport) -> None:
    """Print a concise console summary of a validation run."""
    status = "PASS" if report.overall_passed else "FAIL"
    print("=" * 72)
    print(f"Dataset: {report.dataset_name} | Status: {status}")
    print(
        f"Rows: total={report.total_rows}, valid={report.valid_rows}, "
        f"rejected={report.rejected_rows}"
    )
    print(
        f"Rules: {report.rules_passed}/{report.rules_evaluated} passed "
        f"({report.rules_failed} failed)"
    )
    print("-" * 72)
    for rule in report.rule_results:
        marker = "[PASS]" if rule.passed else "[FAIL]"
        extra = ""
        if not rule.passed:
            extra = (
                f" -> unexpected={rule.unexpected_count} "
                f"(rows={rule.unexpected_indices}, sample={rule.sample_unexpected_values})"
            )
        print(f"  {marker} {rule.rule_description}{extra}")
    print("-" * 72)
    print(f"Valid output:    {report.valid_output_path}")
    print(f"Rejected output: {report.rejected_output_path}")
    print(f"JSON report:     {report.report_json_path}")
    print(f"Markdown report: {report.report_md_path}")
    print("=" * 72)


def main() -> int:
    """Parse CLI arguments and execute the Automated Data Quality Gate."""
    parser = argparse.ArgumentParser(
        description="Automated Data Quality Gate powered by Great Expectations."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional path to a specific CSV file to validate. If omitted, runs the clean vs. corrupted demo.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Directory for generated sample CSVs (default: data).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for valid/rejected CSVs and quality reports (default: output).",
    )
    args = parser.parse_args()

    if args.input is not None:
        if not args.input.is_file():
            print(f"Error: CSV file not found: {args.input}")
            return 2
        report = run_quality_gate(args.input, args.output_dir)
        print_report_summary(report)
        return 0 if report.overall_passed else 1

    clean_path, corrupted_path = generate_sample_datasets(args.data_dir)
    print(f"Generated sample datasets:\n  - {clean_path}\n  - {corrupted_path}\n")

    clean_report = run_quality_gate(clean_path, args.output_dir)
    print_report_summary(clean_report)
    print()
    corrupted_report = run_quality_gate(corrupted_path, args.output_dir)
    print_report_summary(corrupted_report)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
