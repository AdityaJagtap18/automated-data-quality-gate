"""Tests for the web UI HTTP server and API endpoints."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

from app import QualityGateHandler


class TestUiServer(unittest.TestCase):
    """End-to-end HTTP tests for the local UI server."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QualityGateHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_index_serves_html(self) -> None:
        with urlopen(f"http://127.0.0.1:{self.port}/") as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Automated Data Quality Gate", html)

    def test_validate_sample_clean_and_corrupted(self) -> None:
        req_clean = Request(
            f"http://127.0.0.1:{self.port}/api/validate/sample?kind=clean",
            method="POST",
        )
        with urlopen(req_clean) as resp:
            self.assertEqual(resp.status, 200)
            clean_data = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(clean_data["report"]["overall_passed"])
            self.assertEqual(clean_data["report"]["valid_rows"], 20)
            self.assertEqual(clean_data["report"]["rejected_rows"], 0)

        req_bad = Request(
            f"http://127.0.0.1:{self.port}/api/validate/sample?kind=corrupted",
            method="POST",
        )
        with urlopen(req_bad) as resp:
            self.assertEqual(resp.status, 200)
            bad_data = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(bad_data["report"]["overall_passed"])
            self.assertEqual(bad_data["report"]["valid_rows"], 14)
            self.assertEqual(bad_data["report"]["rejected_rows"], 7)

            # Verify download endpoint works for rejected CSV
            dl_file = bad_data["files"]["rejected"]
            with urlopen(f"http://127.0.0.1:{self.port}/api/download?file={dl_file}") as dl_resp:
                self.assertEqual(dl_resp.status, 200)
                csv_text = dl_resp.read().decode("utf-8")
                self.assertIn("rejection_reasons", csv_text)

    def test_validate_upload_csv(self) -> None:
        csv_body = (
            "order_id,customer_id,amount,discount,timestamp,status\n"
            "ORD-9001,CUST-1,50.0,0.1,2026-11-01T10:00:00Z,completed\n"
            "ORD-9002,,10.0,0.0,2026-11-01T11:00:00Z,completed\n"
        ).encode("utf-8")
        req = Request(
            f"http://127.0.0.1:{self.port}/api/validate/upload?filename=test_upload.csv",
            data=csv_body,
            headers={"Content-Type": "text/csv"},
            method="POST",
        )
        with urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(payload["report"]["overall_passed"])
            self.assertEqual(payload["report"]["valid_rows"], 1)
            self.assertEqual(payload["report"]["rejected_rows"], 1)


if __name__ == "__main__":
    unittest.main()
