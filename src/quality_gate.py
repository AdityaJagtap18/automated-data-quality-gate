"""Great Expectations data-quality gate for retail order CSVs."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import great_expectations as gx
import pandas as pd


@dataclass
class RuleResult:
    """Outcome of a single Great Expectations rule evaluation."""

    expectation_type: str
    column: str
    rule_description: str
    passed: bool
    unexpected_count: int
    unexpected_percent: float
    unexpected_indices: list[int]
    sample_unexpected_values: list[Any]


@dataclass
class ValidationReport:
    """Structured summary of a dataset validation run."""

    dataset_name: str
    source_path: str
    validated_at_utc: str
    overall_passed: bool
    total_rows: int
    valid_rows: int
    rejected_rows: int
    rules_evaluated: int
    rules_passed: int
    rules_failed: int
    rule_results: list[RuleResult]
    valid_output_path: str
    rejected_output_path: str
    report_json_path: str
    report_md_path: str


def _describe_expectation(exp_type: str, kwargs: dict[str, Any]) -> str:
    """Return a human-readable description for a Great Expectations rule."""
    col = kwargs.get("column", "<table-level>")
    if exp_type == "expect_column_values_to_not_be_null":
        return f"`{col}` is not null"
    if exp_type == "expect_column_values_to_be_unique":
        return f"`{col}` is unique"
    if exp_type == "expect_column_values_to_be_between":
        min_v = kwargs.get("min_value")
        max_v = kwargs.get("max_value")
        strict_min = kwargs.get("strict_min", False)
        if min_v is not None and max_v is None:
            op = ">" if strict_min else ">="
            return f"`{col}` {op} {min_v}"
        return f"`{col}` between {min_v} and {max_v}"
    if exp_type == "expect_column_values_to_match_strftime_format":
        fmt = kwargs.get("strftime_format", "")
        return f"`{col}` matches timestamp format `{fmt}`"
    if exp_type == "expect_column_values_to_be_in_type_list":
        types = kwargs.get("type_list", [])
        return f"`{col}` has type in {types}"
    if exp_type == "expect_column_values_to_be_in_set":
        allowed = kwargs.get("value_set", [])
        return f"`{col}` in {allowed}"
    return f"{exp_type} on `{col}`"


def build_expectation_suite(
    context: gx.data_context.AbstractDataContext,
    suite_name: str = "retail_orders_suite",
) -> gx.ExpectationSuite:
    """Create and register the explicit retail-orders ExpectationSuite."""
    suite = context.suites.add(gx.ExpectationSuite(name=suite_name))

    # 1. Required fields (not null)
    for col in ("order_id", "customer_id", "amount", "discount", "timestamp", "status"):
        suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column=col))

    # 2. Uniqueness
    suite.add_expectation(gx.expectations.ExpectColumnValuesToBeUnique(column="order_id"))

    # 3. Value ranges
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="amount",
            min_value=0,
            strict_min=True,
        )
    )
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeBetween(
            column="discount",
            min_value=0.0,
            max_value=0.5,
        )
    )

    # 4. Types and formats
    for numeric_col in ("amount", "discount"):
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToBeInTypeList(
                column=numeric_col,
                type_list=["int", "int64", "float", "float64"],
            )
        )

    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToMatchStrftimeFormat(
            column="timestamp",
            strftime_format="%Y-%m-%dT%H:%M:%SZ",
        )
    )
    suite.add_expectation(
        gx.expectations.ExpectColumnValuesToBeInSet(
            column="status",
            value_set=["completed", "processing", "shipped", "cancelled"],
        )
    )

    return suite


def _render_markdown_report(report: ValidationReport) -> str:
    """Render a concise Markdown quality report."""
    status_badge = "PASS" if report.overall_passed else "FAIL"
    lines = [
        f"# Data Quality Report — `{report.dataset_name}`",
        "",
        f"- **Status:** {status_badge}",
        f"- **Source CSV:** `{report.source_path}`",
        f"- **Validated at (UTC):** {report.validated_at_utc}",
        f"- **Total rows:** {report.total_rows}",
        f"- **Valid rows:** {report.valid_rows}",
        f"- **Rejected rows:** {report.rejected_rows}",
        f"- **Rules:** {report.rules_passed}/{report.rules_evaluated} passed ({report.rules_failed} failed)",
        "",
        "## Rule Results",
        "",
        "| Rule | Column | Status | Unexpected Count | Unexpected % |",
        "|---|---|---|---:|---:|",
    ]
    for rule in report.rule_results:
        rule_status = "PASS" if rule.passed else "FAIL"
        lines.append(
            f"| {rule.rule_description} | `{rule.column}` | {rule_status} | "
            f"{rule.unexpected_count} | {rule.unexpected_percent:.2f}% |"
        )
    lines.extend(
        [
            "",
            "## Output Artifacts",
            "",
            f"- Valid records: `{report.valid_output_path}`",
            f"- Rejected records: `{report.rejected_output_path}`",
            f"- JSON report: `{report.report_json_path}`",
            "",
        ]
    )
    return "\n".join(lines)


def run_quality_gate(csv_path: Path, output_dir: Path) -> ValidationReport:
    """Load csv_path, run Great Expectations checkpoint, separate valid/rejected rows, and write reports."""
    csv_path = csv_path.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(csv_path, keep_default_na=True)
    stem = csv_path.stem

    context = gx.get_context(mode="ephemeral")
    data_source = context.data_sources.add_pandas(name=f"{stem}_pandas_ds")
    data_asset = data_source.add_dataframe_asset(name=f"{stem}_orders_asset")
    batch_definition = data_asset.add_batch_definition_whole_dataframe(name=f"{stem}_batch")

    suite = build_expectation_suite(context, suite_name=f"{stem}_suite")
    validation_definition = context.validation_definitions.add(
        gx.ValidationDefinition(
            name=f"{stem}_validation",
            data=batch_definition,
            suite=suite,
        )
    )
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(
            name=f"{stem}_checkpoint",
            validation_definitions=[validation_definition],
            result_format={"result_format": "COMPLETE"},
        )
    )

    checkpoint_result = checkpoint.run(batch_parameters={"dataframe": df})

    rule_results: list[RuleResult] = []
    row_reasons: dict[int, list[str]] = {}

    for validation_result in checkpoint_result.run_results.values():
        for res in validation_result.results:
            exp_type = res.expectation_config.type
            kwargs = dict(res.expectation_config.kwargs)
            column = str(kwargs.get("column", ""))
            desc = _describe_expectation(exp_type, kwargs)
            result_dict = res.result or {}
            unexpected_indices = [int(i) for i in result_dict.get("unexpected_index_list", [])]
            unexpected_count = int(result_dict.get("unexpected_count", len(unexpected_indices)))
            unexpected_percent = float(result_dict.get("unexpected_percent", 0.0) or 0.0)
            sample_values = list(result_dict.get("partial_unexpected_list", []))[:5]

            rule_results.append(
                RuleResult(
                    expectation_type=exp_type,
                    column=column,
                    rule_description=desc,
                    passed=bool(res.success),
                    unexpected_count=unexpected_count,
                    unexpected_percent=round(unexpected_percent, 2),
                    unexpected_indices=unexpected_indices,
                    sample_unexpected_values=sample_values,
                )
            )

            if not res.success:
                for idx in unexpected_indices:
                    row_reasons.setdefault(idx, []).append(desc)

    rejected_index_set = set(row_reasons.keys())
    rejected_mask = df.index.isin(rejected_index_set)

    valid_df = df.loc[~rejected_mask].copy()
    rejected_df = df.loc[rejected_mask].copy()
    if not rejected_df.empty:
        rejected_df["rejection_reasons"] = [
            "; ".join(row_reasons[int(idx)]) for idx in rejected_df.index
        ]
    else:
        rejected_df["rejection_reasons"] = pd.Series(dtype="object")

    valid_output_path = output_dir / f"{stem}_valid.csv"
    rejected_output_path = output_dir / f"{stem}_rejected.csv"
    report_json_path = output_dir / f"{stem}_report.json"
    report_md_path = output_dir / f"{stem}_report.md"

    valid_df.to_csv(valid_output_path, index=False)
    rejected_df.to_csv(rejected_output_path, index=False)

    rules_passed = sum(1 for r in rule_results if r.passed)
    rules_failed = len(rule_results) - rules_passed

    report = ValidationReport(
        dataset_name=stem,
        source_path=str(csv_path),
        validated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        overall_passed=bool(checkpoint_result.success),
        total_rows=len(df),
        valid_rows=len(valid_df),
        rejected_rows=len(rejected_df),
        rules_evaluated=len(rule_results),
        rules_passed=rules_passed,
        rules_failed=rules_failed,
        rule_results=rule_results,
        valid_output_path=str(valid_output_path),
        rejected_output_path=str(rejected_output_path),
        report_json_path=str(report_json_path),
        report_md_path=str(report_md_path),
    )

    report_json_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    report_md_path.write_text(_render_markdown_report(report), encoding="utf-8")

    return report
