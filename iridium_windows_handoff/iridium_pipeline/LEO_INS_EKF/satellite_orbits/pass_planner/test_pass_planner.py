#!/usr/bin/env python3
"""Unit and integration tests for iridium_pass_planner.py."""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import iridium_pass_planner as planner  # noqa: E402


class PassPlannerPythonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.binary = planner.find_or_build_binary(auto_build=True)
        self.tle_nov29 = planner.ORBITS_DIR / "tle_data" / "tle11_29_26"

    def test_default_ini_values(self) -> None:
        ini = planner.parse_ini(planner.DEFAULT_INI)
        self.assertEqual(float(ini["latitude_deg"]), 44.9)
        self.assertEqual(float(ini["longitude_deg"]), -93.21)
        self.assertEqual(float(ini["altitude_m"]), 300.0)
        self.assertEqual(float(ini["span_hours"]), 48.0)
        self.assertEqual(int(ini["step_s"]), 1)
        self.assertEqual(float(ini["min_elevation_deg"]), 15.0)
        self.assertEqual(float(ini["period_center_min"]), 100.40)
        self.assertEqual(float(ini["period_tolerance_min"]), 0.10)
        self.assertEqual(ini["timezone"], "America/Chicago")

    def test_timezone_dst_handling(self) -> None:
        tz = ZoneInfo("America/Chicago")
        winter = planner.to_local_str("2026-11-30T03:25:00Z", tz)
        summer = planner.to_local_str("2026-07-15T18:00:00Z", tz)
        self.assertEqual(winter, "2026-11-29 21:25:00 CST")
        self.assertEqual(summer, "2026-07-15 13:00:00 CDT")

    def test_celestrak_download_validation_rejects_html_and_accepts_tle(self) -> None:
        sample_tle = (
            "IRIDIUM 106\n"
            "1 41917U 17003A   26333.09803558  .00000018  00000-0 -58096-7 0  9995\n"
            "2 41917  86.3977  19.5944 0002369  93.2328 266.9139 14.34217729516840\n"
        ).encode("utf-8")

        class FakeResp:
            def __init__(self, status: int, body: bytes) -> None:
                self.status = status
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "FakeResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "fresh.tle"
            with mock.patch("urllib.request.urlopen", return_value=FakeResp(200, sample_tle)):
                saved = planner.download_celestrak_tle(planner.DEFAULT_CELESTRAK_TLE_URL, dest)
                self.assertTrue(saved.is_file())
                self.assertIn("41917", saved.read_text(encoding="utf-8"))

            html_err = b"<html><title>500 Internal Server Error</title></html>"
            with mock.patch("urllib.request.urlopen", return_value=FakeResp(200, html_err)):
                with self.assertRaises(RuntimeError):
                    planner.download_celestrak_tle(planner.DEFAULT_CELESTRAK_TLE_URL, Path(tmp) / "bad.tle")

    def test_cli_run_and_azimuth_mask_comparison(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cmp"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = planner.main(
                    [
                        "--binary",
                        str(self.binary),
                        "--tle-file",
                        str(self.tle_nov29),
                        "--lat",
                        "44.9",
                        "--lon",
                        "-93.21",
                        "--alt",
                        "300",
                        "--start-utc",
                        "2026-11-30T03:00:00Z",
                        "--span-hours",
                        "2",
                        "--step",
                        "1",
                        "--min-el",
                        "15",
                        "--compare-az-mask",
                        "45:135",
                        "--output",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc, 0)
            output = buf.getvalue()
            self.assertIn("EXCLUDED NON-OPERATIONAL / PARKED SPARES (13)", output)
            self.assertIn("43478", output)
            self.assertIn("43482", output)
            self.assertIn("43928", output)
            self.assertIn("AZIMUTH MASK COMPARISON", output)

            # Verify local-time CSVs exist and are sorted by start time.
            w2_csv = out_dir / "unmasked_360" / "windows_2sat.csv"
            self.assertTrue(w2_csv.is_file())
            with w2_csv.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertGreater(len(rows), 0)
            starts = [r["start_utc"] for r in rows]
            self.assertEqual(starts, sorted(starts))
            self.assertIn("CST", rows[0]["start_local"])

            # East mask should reduce total 2+ time over this interval.
            with (out_dir / "masked" / "windows_2sat.csv").open(newline="", encoding="utf-8") as f:
                masked_rows = list(csv.DictReader(f))
            unmasked_dur = sum(int(r["duration_s"]) for r in rows)
            masked_dur = sum(int(r["duration_s"]) for r in masked_rows)
            self.assertLess(masked_dur, unmasked_dur)

    def test_validate_20261129_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "val"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = planner.main(
                    [
                        "--binary",
                        str(self.binary),
                        "--validate-20261129",
                        "--output",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc, 0)
            text = buf.getvalue()
            self.assertIn("IRIDIUM 109 (41919)", text)
            self.assertIn("IRIDIUM 175 (43928)", text)
            val_csv = out_dir / "validation_20261129.csv"
            self.assertTrue(val_csv.is_file())
            with val_csv.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            by_id = {r["norad_id"]: r for r in rows}
            # All three parked spares had 0 received IRAs and are flagged excluded.
            for spare in ("43478", "43482", "43928"):
                self.assertEqual(by_id[spare]["orbit_class"], "excluded_parked_spare")
                self.assertEqual(int(by_id[spare]["rx_ira"]), 0)
            # Strong western working satellites were received.
            for active in ("41919", "41917", "43479", "43480"):
                self.assertEqual(by_id[active]["orbit_class"], "working")
                self.assertGreater(int(by_id[active]["rx_ira"]), 100)


if __name__ == "__main__":
    unittest.main()
