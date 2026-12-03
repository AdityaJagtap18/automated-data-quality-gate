"""Local web UI server for the Automated Data Quality Gate."""

from __future__ import annotations

import argparse
import errno
import json
import math
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pandas as pd

from src.data_generator import generate_sample_datasets
from src.quality_gate import ValidationReport, run_quality_gate

BASE_DIR = Path(__file__).resolve().parent
UI_HTML_PATH = BASE_DIR / "ui" / "index.html"
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
UPLOAD_DIR = OUTPUT_DIR / "uploads"


def _sanitize_json(obj: Any) -> Any:
    """Recursively replace NaN/Inf floats with None for strict JSON compliance."""
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if isinstance(obj, dict):
        return {k: _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json(v) for v in obj]
    return obj


def _build_api_payload(report: ValidationReport) -> dict[str, Any]:
    """Build the JSON response payload including report and separated records."""
    valid_df = pd.read_csv(report.valid_output_path)
    rejected_df = pd.read_csv(report.rejected_output_path)

    valid_records = valid_df.astype(object).where(valid_df.notna(), None).to_dict(orient="records")
    rejected_records = (
        rejected_df.astype(object).where(rejected_df.notna(), None).to_dict(orient="records")
    )

    out_root = OUTPUT_DIR.resolve()
    return _sanitize_json(
        {
            "report": asdict(report),
            "valid_records": valid_records,
            "rejected_records": rejected_records,
            "files": {
                "valid": str(Path(report.valid_output_path).resolve().relative_to(out_root)),
                "rejected": str(Path(report.rejected_output_path).resolve().relative_to(out_root)),
                "report_json": str(Path(report.report_json_path).resolve().relative_to(out_root)),
            },
        }
    )


class QualityGateHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the Data Quality Gate UI and API."""

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(_sanitize_json(payload), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str, download_name: str | None = None) -> None:
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            if not UI_HTML_PATH.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "UI file not found"})
                return
            self._send_file(UI_HTML_PATH, "text/html; charset=utf-8")
            return

        if parsed.path == "/api/download":
            params = parse_qs(parsed.query)
            rel_file = params.get("file", [""])[0]
            if not rel_file:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing file parameter"})
                return
            target = (OUTPUT_DIR / rel_file).resolve()
            if not target.is_relative_to(OUTPUT_DIR.resolve()) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found"})
                return
            ctype = "application/json; charset=utf-8" if target.suffix == ".json" else "text/csv; charset=utf-8"
            self._send_file(target, ctype, download_name=target.name)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        try:
            if parsed.path == "/api/validate/sample":
                kind = params.get("kind", ["corrupted"])[0]
                clean_path, corrupted_path = generate_sample_datasets(DATA_DIR)
                if kind == "clean":
                    target_csv = clean_path
                elif kind == "corrupted":
                    target_csv = corrupted_path
                else:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unknown sample kind: {kind}"})
                    return

                report = run_quality_gate(target_csv, OUTPUT_DIR)
                self._send_json(HTTPStatus.OK, _build_api_payload(report))
                return

            if parsed.path == "/api/validate/upload":
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Empty upload body"})
                    return
                raw_csv = self.rfile.read(length)
                raw_name = params.get("filename", ["uploaded_orders.csv"])[0]
                safe_name = Path(raw_name).name or "uploaded_orders.csv"
                if not safe_name.lower().endswith(".csv"):
                    safe_name += ".csv"

                UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                upload_path = UPLOAD_DIR / safe_name
                upload_path.write_bytes(raw_csv)

                report = run_quality_gate(upload_path, OUTPUT_DIR)
                self._send_json(HTTPStatus.OK, _build_api_payload(report))
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
        except Exception as exc:  # noqa: BLE001
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Silence noisy default stderr request logging during tests."""
        return


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with SO_REUSEADDR enabled."""

    allow_reuse_address = True


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the local web UI server, falling back to the next free port if busy."""
    server: ReusableThreadingHTTPServer | None = None
    chosen_port = port
    for candidate in range(port, port + 20):
        try:
            server = ReusableThreadingHTTPServer((host, candidate), QualityGateHandler)
            chosen_port = candidate
            break
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
    if server is None:
        raise OSError(errno.EADDRINUSE, f"No free port found in range {port}-{port + 19}")

    if chosen_port != port:
        print(f"Port {port} is already in use; using port {chosen_port} instead.")
    print(f"Automated Data Quality Gate UI running at http://{host}:{chosen_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
    finally:
        server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Automated Data Quality Gate web UI.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
