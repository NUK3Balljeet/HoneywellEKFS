"""Stage9.2: real RF decoding, detector isolation, estimator and evidence gates."""
from copy import deepcopy
from io import BytesIO
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
sys.path.insert(0, str(ROOT/"src"))
from extract_independent_iridium import (Settings, frame_peaks, group_detections, detect_stream,
    requested_windows, iq_bytes, phase_fit, automatic_prefix, decode_toolkit, carrier_candidates,
    analyze, ARCHIVE, MEMBER)
from assess_independent_iridium import readiness_reasons, local_minute_hypothesis
from validate_october_tle import validate
from honeywell_nav.orbits.tle import load_tles

FIXTURES = json.loads((ROOT/"tests/data/independent_iridium/real_packet_fixtures.json").read_text())


class IndependentRfMathTests(unittest.TestCase):
    def test_unsigned_IQ_sign_and_sample_count(self):
        raw = np.array([[130,127],[126,129]],np.uint8).tobytes()
        np.testing.assert_allclose(iq_bytes(raw),[2.5-.5j,-1.5+1.5j])
        with self.assertRaises(ValueError):
            iq_bytes(raw[:-1])

    def test_invalid_detector_rate_and_grid_refused(self):
        for kwargs in [{"sample_rate_hz":0},{"sample_rate_hz":2_400_001},{"nfft":1000}]:
            with self.assertRaises(ValueError):
                Settings(**kwargs)

    def test_subbin_phase_frequency_both_signs(self):
        fs = 200_000
        t = np.arange(400)/fs
        for hz in [-317.125,186.375]:
            estimate = phase_fit(np.exp(2j*np.pi*hz*t),fs)
            self.assertAlmostEqual(estimate["frequency_hz"],hz,places=7)
            self.assertLess(estimate["conditional_sigma_hz"],1e-5)

    def test_noise_gives_nonzero_conditional_error(self):
        random = np.random.default_rng(194)
        x = np.exp(2j*np.pi*143.2*np.arange(400)/200_000)+.05*(random.normal(size=400)+1j*random.normal(size=400))
        estimate = phase_fit(x,200_000)
        self.assertGreater(estimate["conditional_sigma_hz"],0)
        self.assertAlmostEqual(estimate["frequency_hz"],143.2,delta=5)

    def test_automatic_prefix_uses_waveform_edges(self):
        random = np.random.default_rng(112)
        fs = 200_000
        x = .01*(random.normal(size=4000)+1j*random.normal(size=4000))
        x[600:1112] += np.exp(2j*np.pi*170*np.arange(512)/fs)
        a,b = automatic_prefix(x,fs)
        self.assertLess(abs(a/fs-.003),.0005)
        self.assertGreater((b-a)/fs,.001)

    def test_pure_noise_has_no_prefix(self):
        random = np.random.default_rng(91)
        x = random.normal(size=4000)+1j*random.normal(size=4000)
        self.assertIsNone(automatic_prefix(x,200_000))

    def test_detector_has_no_reference_file_reads(self):
        s = Settings()
        random = np.random.default_rng(12)
        x = (.1*(random.normal(size=40000)+1j*random.normal(size=40000))).astype(np.complex64)
        x[10000:17000] += np.exp(2j*np.pi*470000*np.arange(7000)/s.sample_rate_hz)
        with patch("builtins.open", side_effect=AssertionError("detector accessed a reference file")):
            peaks = frame_peaks(x,0,s)
            groups = group_detections(peaks,s)
        self.assertTrue(groups)
        self.assertLess(abs(groups[0]["coarse_baseband_hz"]-470000),1500)

    def test_fft_window_boundaries_keep_global_indices(self):
        s = Settings()
        x = np.exp(2j*np.pi*470000*np.arange(16384)/s.sample_rate_hz)
        whole = frame_peaks(x,0,s)
        a = frame_peaks(x[:8192],0,s)
        b = frame_peaks(x[8192-1024:],8192-1024,s)
        self.assertEqual([(p["sample"],p["frequency_hz"]) for p in whole],
                         [(p["sample"],p["frequency_hz"]) for p in a+b])

    def test_overlapping_reads_preserve_bytes_without_seeking(self):
        class NoSeek(BytesIO):
            def seek(self,*args):
                raise AssertionError("deep seek forbidden")
        raw = bytes(range(256))*100
        result = list(requested_windows(NoSeek(raw),[(1024,4096),(2048,4096),(10000,4096)]))
        self.assertEqual(result,[raw[1024:5120],raw[2048:6144],raw[10000:14096]])
        with self.assertRaises(ValueError):
            list(requested_windows(BytesIO(raw),[(1024,4096),(0,4096)]))

    def test_truncated_and_odd_requests_refused(self):
        for requests in [[(1,4096)],[(0,4097)],[(30000,4096)]]:
            with self.assertRaises(ValueError):
                list(requested_windows(BytesIO(bytes(10000)),requests))


class RealIridiumDecodeTests(unittest.TestCase):
    def test_two_real_protocol_ids_validate_without_NORAD(self):
        for fixture in FIXTURES:
            decoded = decode_toolkit(fixture["demodulation"],fixture["rf_hypothesis_hz"],fixture["relative_time_hypothesis_s"])
            self.assertTrue(decoded["protocol_identity_validated"])
            self.assertEqual(decoded["internal_satellite_id"],fixture["expected_internal_id"])
            self.assertTrue(all(w["bch_syndrome_zero"] and w["even_parity"] for w in decoded["ra_header_checks"]))
            self.assertNotIn("norad_id",decoded)
            self.assertIsNone(decoded["absolute_time_from_packet"])

    def test_corrupted_access_is_not_decoded(self):
        data = deepcopy(FIXTURES[0]["demodulation"])
        data["access_bit_errors"] = 1
        result = decode_toolkit(data,1_626_270_833,0)
        self.assertIsNone(result["internal_satellite_id"])

    def test_header_corruption_cannot_validate_identity(self):
        data = deepcopy(FIXTURES[0]["demodulation"])
        bits = list(data["bitstream"])
        for index in [24,29,37,48,59,83,99]:
            bits[index] = str(1-int(bits[index]))
        data["bitstream"] = "".join(bits)
        result = decode_toolkit(data,1_626_270_833,0)
        self.assertFalse(result.get("protocol_identity_validated",False))

    def test_ring_alert_channel_requires_validated_packet(self):
        f = 1_626_270_833.3333333+31_000
        candidates = carrier_candidates(f,{"protocol_identity_validated":True})
        self.assertEqual([c["simplex_channel"] for c in candidates],[7])
        self.assertAlmostEqual(candidates[0]["received_minus_nominal_hz"],31000,places=5)

    def test_messaging_carrier_ambiguity_is_retained(self):
        f = (1_626_000_000+(3-.5)*1_000_000/24 + 1_626_000_000+(4-.5)*1_000_000/24)/2
        self.assertEqual([c["simplex_channel"] for c in carrier_candidates(f,{})],[3,4])

    def test_actual_IQ_window_reproduces_protocol_packet(self):
        fixture = next(f for f in FIXTURES if f["expected_internal_id"]==71)
        offset = 2*fixture["window_start_sample"]
        with ZipFile(ROOT/ARCHIVE) as z, z.open(MEMBER) as stream:
            remaining = offset
            while remaining:
                part = stream.read(min(1024*1024,remaining))
                self.assertTrue(part)
                remaining -= len(part)
            raw = stream.read(144000)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),fixture["window_sha256"])
        result = analyze(raw,fixture["window_start_sample"],fixture["detection"],Settings())
        self.assertTrue(result["decoded"]["protocol_identity_validated"])
        self.assertEqual(result["decoded"]["internal_satellite_id"],71)
        self.assertFalse(result["navigation_admissible"])
        self.assertIsNone(result["frequency_sigma_hz"])


class OctoberEvidenceGateTests(unittest.TestCase):
    def test_CDT_conversion_remains_a_hypothesis(self):
        self.assertEqual(local_minute_hypothesis().isoformat(),"2026-10-30T23:59:00+00:00")

    def test_missing_evidence_cannot_admit(self):
        reasons = readiness_reasons({"valid_carrier_estimate":True,"decoded":{"protocol_identity_validated":True},"channel_candidates":[{}]})
        self.assertIn("missing_verified_NORAD",reasons)
        self.assertIn("missing_verified_UTC",reasons)
        self.assertIn("missing_calibrated_frequency_uncertainty",reasons)

    def test_truthy_placeholders_never_admit(self):
        row = {k:"verified" for k in ["norad_id","utc","orbital_provenance","full_covariance_evidence","transmitter_frequency_prior"]}
        row.update(valid_carrier_estimate=True,frequency_sigma_hz=-1,decoded={"protocol_identity_validated":True},channel_candidates=[{}])
        self.assertIn("not_certified_navigation_dataset",readiness_reasons(row))
        self.assertIn("invalid_frequency_uncertainty",readiness_reasons(row))
        self.assertIn("duplicate_RF_integration",readiness_reasons(row,duplicate=True))

    def test_November_TLE_is_rejected_for_October(self):
        path = ROOT/"tests/data/orbits/iridium_next.tle"
        record = next(r for r in load_tles(path,source="existing November fixture") if r.norad_id==43931)
        with patch("validate_october_tle.load_tles",return_value=[record]):
            with self.assertRaisesRegex(ValueError,"October29-31"):
                validate(path,"existing November fixture")

    def test_credential_bearing_source_labels_refused(self):
        with self.assertRaises(ValueError):
            validate("unused", "https://user:password@example.com")


if __name__=="__main__":
    unittest.main()
