"""Offline archive/figure/IQ regression checks; no navigation or hardware I/O."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from audit_october_archives import Auditor
from recover_october_vectors import (ARCHIVE, MEMBER, extract, extract_measurement_table,
                                      joint_log_candidates, drawing_paths, linear_map)
from probe_october_iq import stream_windows, window_bounds, tone_probe


class ArchiveRecoveryTests(unittest.TestCase):
    def test_nested_attachment_and_numeric_chart_cache_are_inspected(self):
        inner = BytesIO()
        with ZipFile(inner, "w") as z:
            z.writestr("measurements.csv", "time,frequency\n1,1626000000\n")
        office = BytesIO()
        with ZipFile(office, "w") as z:
            z.writestr("ppt/embeddings/data.zip", inner.getvalue())
            z.writestr("ppt/charts/chart1.xml", "<chart><v>43931</v></chart>")
        with tempfile.TemporaryDirectory() as directory:
            audit = Auditor(directory)
            audit.payload(office.getvalue(), "input.pptx")
            self.assertTrue(any("data.zip!measurements.csv" in r["source"] for r in audit.rows))
            self.assertTrue(any("chart1.xml" in d["source"] and d["keyword_lines"] for d in audit.documents))

    def test_archive_traversal_names_never_extract(self):
        data = BytesIO()
        with ZipFile(data, "w") as z:
            z.writestr("../../unexpected.csv", "time,frequency\n1,2\n")
        with tempfile.TemporaryDirectory() as directory:
            audit = Auditor(directory)
            audit.payload(data.getvalue(), "input.zip")
            self.assertEqual(len(audit.rows), 1)
            self.assertTrue(all(p.parent == Path(directory) for p in Path(directory).iterdir()))

    def test_duplicate_member_refused(self):
        import warnings
        data = BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with ZipFile(data, "w") as z:
                z.writestr("a.txt", "a")
                z.writestr("a.txt", "b")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                Auditor(directory).payload(data.getvalue(), "duplicate.zip")


class FigureRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(ROOT / ARCHIVE) as z:
            cls.data = z.read(MEMBER)
        cls.rows, cls.curve, cls.summary = extract(cls.data)

    def test_graphics_transform_stack_and_reflection(self):
        operations = [([2, 0, 0, -3, 4, 8], b"cm"), ([], b"q"),
            ([1, 0, 0, 1, 5, 7], b"cm"), ([0, 0], b"m"), ([1, 1], b"l"), ([], b"S"),
            ([], b"Q"), ([0, 0], b"m"), ([1, 1], b"l"), ([], b"S")]
        paths = drawing_paths(operations)
        np.testing.assert_allclose(paths[0]["commands"][0][1], [14, -13])
        np.testing.assert_allclose(paths[1]["commands"][0][1], [4, 8])

    def test_tick_calibration(self):
        np.testing.assert_allclose(linear_map([10, 20, 30], 10, 30, -5, 5), [-5, 0, 5])
        with self.assertRaises(ValueError):
            linear_map([1], 2, 2, 0, 1)

    def test_original_48_points_and_internal_residual_consistency(self):
        self.assertEqual(len(self.rows), 48)
        self.assertAlmostEqual(self.summary["figure_residual_rms_hz"], 8.9166744, places=5)
        self.assertLess(self.summary["residual_reconstruction_max_difference_hz"], .02)
        self.assertTrue(all(not r["navigation_admissible"] for r in self.rows))
        self.assertIsNone(self.summary["fit_objective"])
        self.assertIsNone(self.summary["lag_convention"])

    def test_original_classification_figure_is_same_48_points(self):
        with ZipFile(ROOT / "Honeywell 2026 Fall -20261115T004107Z-1-001.zip") as z:
            points = extract_measurement_table(z.read("Honeywell 2026 Fall /Notes_NTGN/Iridium_Decode_Figures/5Min/measurement_table.pdf"))
        np.testing.assert_allclose([p["figure_time_s"] for p in points], [p["figure_time_s"] for p in self.rows], rtol=0, atol=3e-5)
        np.testing.assert_allclose([p["figure_measured_relative_ringalert_hz"] for p in points],
                                   [p["figure_measured_relative_ringalert_hz"] for p in self.rows], rtol=0, atol=.02)

    def test_unreviewed_pdf_refused(self):
        with self.assertRaises(ValueError):
            extract(self.data + b"changed")

    def test_log_correspondence_does_not_promote_identity(self):
        matches = joint_log_candidates(self.rows)
        self.assertEqual(len(matches), 41)
        self.assertTrue(all(not r["verified_same_burst"] for r in matches))


class IqProbeTests(unittest.TestCase):
    def test_streamed_windows_and_complete_hash(self):
        raw = bytes(range(256))*100
        windows, info = stream_windows(BytesIO(raw), [(2048, 4096), (8192, 4096)])
        self.assertEqual(windows, [raw[2048:6144], raw[8192:12288]])
        self.assertEqual(info["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(info["size"], len(raw))

    def test_overlap_odd_bounds_and_truncation_refused(self):
        for requests in [[(1, 4096)], [(0, 4096), (2048, 4096)], [(0, 4095)], [(10_000, 4096)]]:
            with self.assertRaises(ValueError):
                stream_windows(BytesIO(bytes(12_000)), requests)

    def test_timestamp_counts_complex_samples(self):
        start, count = window_bounds(10, 2_400_000)
        self.assertEqual(start, 2*round(9.996*2_400_000))
        self.assertEqual(count, 115200)
        with self.assertRaises(ValueError):
            window_bounds(0, 2_400_000)

    def test_positive_and_negative_frequency_sign_and_no_admission(self):
        fs = 200_000
        t = np.arange(6000)/fs
        for hz in [-3000, 3000]:
            x = 35*np.exp(2j*np.pi*hz*t)
            raw = np.column_stack([np.rint(127.5+x.real), np.rint(127.5+x.imag)]).astype(np.uint8).tobytes()
            result, _ = tone_probe(raw, fs=fs, tuner_hz=1e9, nominal_hypothesis_hz=1e9, start_sample=0, reference_time_s=.005)
            self.assertAlmostEqual(result["signed_carrier_relative_hypothesis_hz"], hz, delta=1)
            for prefix in result["prefix_phase_hypotheses"]:
                self.assertAlmostEqual(prefix["signed_carrier_relative_hypothesis_hz"], hz, delta=1)
            self.assertFalse(result["navigation_admissible"])
            self.assertIsNone(result["norad_id"])
            self.assertIsNone(result["utc"])


if __name__ == "__main__":
    unittest.main()
