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
        self.assertEqual(float(ini["colocated_threshold_km"]), 200.0)
        self.assertEqual(ini["prefer_norad"], "43570")
        self.assertEqual(ini["timezone"], "America/Chicago")

    def test_colocated_slot_merge_and_polar_crossing(self) -> None:
        gp = (
            "OBJECT_NAME,NORAD_CAT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,"
            "RA_OF_ASC_NODE,ARG_OF_PERICENTER,MEAN_ANOMALY,BSTAR,MEAN_MOTION_DOT,MEAN_MOTION_DDOT\n"
            "SYNTH SLOT A,20001,2026-11-29T00:00:00,14.34218,0.0002,86.4,20.0,90.0,0.0,0,0,0\n"
            "SYNTH SLOT B,20002,2026-11-29T00:00:00,14.34218,0.0002,86.4,20.0,90.0,0.4,0,0,0\n"
            "SYNTH CROSS,20003,2026-11-29T00:00:00,14.34218,0.0002,86.4,110.0,90.0,0.2,0,0,0\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tle_path = tmp_path / "synth.csv"
            tle_path.write_text(gp, encoding="utf-8")
            out_dir = tmp_path / "merged"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = planner.main(
                    [
                        "--binary",
                        str(self.binary),
                        "--tle-file",
                        str(tle_path),
                        "--lat",
                        "85.0",
                        "--lon",
                        "0.0",
                        "--alt",
                        "300",
                        "--start-utc",
                        "2026-11-29T00:00:00Z",
                        "--span-hours",
                        "2",
                        "--step",
                        "1",
                        "--min-el",
                        "10",
                        "--colocated-km",
                        "200",
                        "--prefer-norad",
                        "20002",
                        "--output",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc, 0)
            text = buf.getvalue()
            self.assertIn("SYNTH SLOT B (20002) [+ co-located 20001]", text)
            self.assertIn("MERGED CO-LOCATED SLOTS (1)", text)

            summary = json.loads((out_dir / "plan_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["working_satellites"], 2)
            self.assertEqual(summary["excluded_colocated_count"], 1)
            self.assertEqual(summary["windows_3plus_count"], 0)
            self.assertGreater(summary["windows_2sat_count"], 0)

            with (out_dir / "excluded_colocated.csv").open(newline="", encoding="utf-8") as f:
                coloc = list(csv.DictReader(f))
            self.assertEqual(len(coloc), 1)
            self.assertEqual(coloc[0]["norad_id"], "20001")
            self.assertEqual(coloc[0]["kept_norad_id"], "20002")
            self.assertGreater(float(coloc[0]["min_sep_km"]), 40.0)
            self.assertLess(float(coloc[0]["max_sep_km"]), 60.0)

            # Verify --exclude-norad manually removes 20003
            out_man = tmp_path / "manual"
            with redirect_stdout(io.StringIO()):
                rc2 = planner.main(
                    [
                        "--binary",
                        str(self.binary),
                        "--tle-file",
                        str(tle_path),
                        "--lat",
                        "85.0",
                        "--lon",
                        "0.0",
                        "--alt",
                        "300",
                        "--start-utc",
                        "2026-11-29T00:00:00Z",
                        "--span-hours",
                        "2",
                        "--step",
                        "1",
                        "--min-el",
                        "10",
                        "--exclude-norad",
                        "20003",
                        "--output",
                        str(out_man),
                    ]
                )
            self.assertEqual(rc2, 0)
            sum2 = json.loads((out_man / "plan_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(sum2["working_satellites"], 1)
            self.assertEqual(sum2["excluded_manual_count"], 1)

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
