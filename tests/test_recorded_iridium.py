"""Lossless real-log regressions, malformed records, immutable provenance, IQ bounds."""

from dataclasses import FrozenInstanceError
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from honeywell_nav.recorded_iridium.parsed import parse_line, iter_records, read_log, read_zip_log
from honeywell_nav.recorded_iridium.provenance import sha256_stream, write_snapshot, load_snapshot
from honeywell_nav.recorded_iridium.iq import (read_window, read_zip_prefix, u8_hypothesis,
                                              compare_logged_burst, MAX_WINDOW_BYTES)

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "Honeywell 2026 Fall /"
A = ROOT/"Honeywell 2026 Fall -20261115T004107Z-1-001.zip"
B = ROOT/"Honeywell 2026 Fall -20261115T004107Z-1-003.zip"
EXAMPLE = b"IRA: u-recording-e002 000002935.7972 1626236800 73% -8.08|-60.77|19.59 364 DL sat:071 beam:38 {OK:UNCLEAN}\n"


class RealLogTests(unittest.TestCase):
    def test_all_real_lines_lossless_counts_times_and_frequencies(self):
        for archive, duration, count, first, last, ira in [(A,5,331,1.3157617,299.1220986,28), (B,10,621,1.1856011,599.5061316,16)]:
            member = PREFIX+f"gr_iridium/{duration}min.parsed"
            with ZipFile(archive) as z:
                original = z.read(member)
            records = list(read_zip_log(archive, member))
            self.assertEqual(b"".join(r.raw_bytes for r in records), original)
            self.assertEqual(len(records), count)
            rows = [r for r in records if r.relative_time_s is not None and r.estimated_burst_frequency_hz is not None]
            self.assertEqual(len(rows), count-1)
            self.assertAlmostEqual(rows[0].relative_time_s, first)
            self.assertAlmostEqual(rows[-1].relative_time_s, last)
            self.assertEqual(sum(r.message_type == "IRA" for r in rows), ira)
            self.assertTrue(all(r.estimated_burst_frequency_hz > 1e9 for r in rows))
            self.assertEqual([r.line_number for r in records], list(range(1,count+1)))
            self.assertTrue(all(r.source_filename == member and r.archive_filename == str(archive) for r in records))

    def test_real_internal_ids_errors_and_impossible_geometry(self):
        for archive, label, expected in [(A,5,{0,67,71}), (B,10,{0,65,72,99})]:
            rows=list(read_zip_log(archive,PREFIX+f"gr_iridium/{label}min.parsed"))
            self.assertEqual({r.internal_satellite_id for r in rows if r.internal_satellite_id is not None},expected)
            self.assertTrue(any("invalid_decoded_geometry" in r.rejection_reasons for r in rows))
            self.assertTrue(any("access_code_missing" in r.error_flags for r in rows))
            self.assertTrue(all("unknown_nominal_carrier" in r.integration_blockers for r in rows))
            self.assertFalse(hasattr(rows[1], "norad_id"))
            self.assertFalse(hasattr(rows[1], "doppler_hz"))

    def test_missing_archive_member_rejected(self):
        with self.assertRaises(ValueError): list(read_zip_log(A,"not-there.parsed"))


class ParserTests(unittest.TestCase):
    def parse(self, raw=EXAMPLE):
        return parse_line(raw,source_filename="capture.parsed",line_number=4)

    def test_fields_units_quality_and_immutable_record(self):
        r=self.parse()
        self.assertAlmostEqual(r.relative_time_s,2.9357972)
        self.assertEqual(r.estimated_burst_frequency_hz,1626236800)
        self.assertEqual(r.internal_satellite_id,71)
        self.assertEqual(r.correction_counts,(0,0,2))
        self.assertEqual(r.confidence_percent,73)
        self.assertEqual(r.snr_db,19.59)
        self.assertIn("unclean",r.rejection_reasons)
        with self.assertRaises(FrozenInstanceError):r.line_number=9

    def test_nonfinite_negative_and_out_of_range_values(self):
        for old,new,reason in [(b"000002935.7972",b"NaN","invalid_relative_time"),
            (b"000002935.7972",b"-1","invalid_relative_time"),
            (b"1626236800",b"Inf","invalid_burst_frequency"),
            (b"73%",b"101%","invalid_confidence"),
            (b"sat:071",b"sat:999","invalid_internal_satellite_id"),
            (b"364 DL",b"-2 DL","invalid_symbol_count"),
            (b"364 DL",b"364 XX","invalid_direction")]:
            r=self.parse(EXAMPLE.replace(old,new)); self.assertIn(reason,r.rejection_reasons)
            if reason != 'invalid_internal_satellite_id':self.assertFalse(r.header_valid)

    def test_channelized_frequency_not_invented(self):
        r=self.parse(EXAMPLE.replace(b"1626236800",b"S.06|+10954"))
        self.assertIsNone(r.estimated_burst_frequency_hz)
        self.assertIn("unsupported_channelized_frequency",r.rejection_reasons)

    def test_missing_malformed_non_utf8_and_line_endings_preserved(self):
        raw=b"\r\nERR: broken diagnostic\r\ninvalid \xff\nlast without newline"
        rows=list(iter_records(io.BytesIO(raw),source_filename="original"))
        self.assertEqual(len(rows),4)
        self.assertEqual(b"".join(r.raw_bytes for r in rows),raw)
        self.assertEqual(b"".join(r.raw_text.encode('utf-8',errors='surrogateescape') for r in rows),raw)
        self.assertTrue(all(not r.header_valid for r in rows))

    def test_repeated_records_never_silently_deduplicated(self):
        rows=list(iter_records(io.BytesIO(EXAMPLE*2),source_filename="repeat"))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0].raw_bytes,rows[1].raw_bytes)
        self.assertNotEqual(rows[0].line_number,rows[1].line_number)

    def test_partial_real_header_not_mistaken_for_symbol_count(self):
        rows=list(read_zip_log(A,PREFIX+'gr_iridium/5min.parsed'))
        partial=next(r for r in rows if r.relative_time_s is not None and 'malformed_missing_length_direction' in r.rejection_reasons)
        self.assertIsNone(partial.symbol_count)
        self.assertIsNone(partial.direction)
        self.assertIsNotNone(partial.estimated_burst_frequency_hz)
        self.assertFalse(partial.header_valid)

    def test_uplink_and_absent_internal_id(self):
        r=self.parse(EXAMPLE.replace(b" DL ",b" UL ").replace(b"sat:071 ",b""))
        self.assertIsNone(r.internal_satellite_id)
        self.assertIn("uplink_not_satellite_downlink",r.rejection_reasons)
        self.assertIn("missing_internal_satellite_id",r.rejection_reasons)

    def test_standalone_read_only(self):
        with tempfile.TemporaryDirectory(prefix=".iridium-test-", dir=ROOT) as d:
            p=Path(d)/"test.parsed";p.write_bytes(EXAMPLE);before=p.stat()
            self.assertEqual(list(read_log(p))[0].raw_bytes,EXAMPLE)
            self.assertEqual(p.stat().st_mtime_ns,before.st_mtime_ns)
            self.assertEqual(p.read_bytes(),EXAMPLE)


class ProvenanceAndIqTests(unittest.TestCase):
    def test_hash_stream_bounded_reads(self):
        class Bounded(io.BytesIO):
            def read(self,n=-1):
                if n<0 or n>1024: raise AssertionError("unbounded read")
                return super().read(n)
        data=b"test"*1000
        self.assertEqual(sha256_stream(Bounded(data),1024),(hashlib.sha256(data).hexdigest(),len(data)))

    def test_snapshot_no_overwrite_and_tamper_detection(self):
        with tempfile.TemporaryDirectory(prefix=".iridium-test-", dir=ROOT) as d:
            p=write_snapshot(d,{"unknown":None})
            self.assertEqual(load_snapshot(p),{"unknown":None})
            with self.assertRaises(FileExistsError):write_snapshot(d,{"unknown":None})
            p.write_bytes(b'{}')
            with self.assertRaises(ValueError):load_snapshot(p)

    def test_iq_bounds_and_archive_prefix(self):
        with tempfile.TemporaryDirectory(prefix=".iridium-test-", dir=ROOT) as d:
            p=Path(d)/"test.iq";p.write_bytes(bytes(range(256))*2)
            self.assertEqual(read_window(p,offset_bytes=2,count_bytes=4),bytes([2,3,4,5]))
            for off,size in [(1,4),(0,3),(-2,4),(0,MAX_WINDOW_BYTES+2),(500,16),(0,True)]:
                with self.assertRaises(ValueError):read_window(p,offset_bytes=off,count_bytes=size)
            z=Path(d)/"test.zip"
            with ZipFile(z,"w") as f:f.writestr("a.iq",p.read_bytes())
            self.assertEqual(read_zip_prefix(z,"a.iq",count_bytes=4),bytes(range(4)))

    def test_iq_synthetic_tone_sign_and_conditional_units(self):
        n=np.arange(8192);tone=20*np.exp(2j*np.pi*n/16)
        vals=np.column_stack((127.5+tone.real,127.5+tone.imag)).round().astype(np.uint8)
        raw=vals.tobytes();summary,plot=u8_hypothesis(raw,assumed_sample_rate_hz=16000)
        self.assertAlmostEqual(summary['peak_window_spectral_frequency_hz'],1000)
        swapped,_=u8_hypothesis(vals[:,::-1].tobytes(),assumed_sample_rate_hz=16000)
        self.assertAlmostEqual(swapped['peak_window_spectral_frequency_hz'],-1000)
        self.assertIn('unverified',summary['status'])
        for fs in [0,-1,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):u8_hypothesis(raw,assumed_sample_rate_hz=fs)

    def test_bounded_spectral_probe_sign_with_known_synthetic_tone(self):
        fs=2400000;n=np.arange(32768)
        tone=20*np.exp(2j*np.pi*n/8)
        vals=np.column_stack((127.5+tone.real,127.5+tone.imag)).round().astype(np.uint8)
        result=compare_logged_burst(vals.tobytes(),relative_time_s=.006,
            estimated_burst_frequency_hz=1000300000,assumed_tuner_center_hz=1000000000,
            assumed_sample_rate_hz=fs)
        branches=result['branches']
        self.assertGreater(branches['positive_RF_mapping']['peak_over_spectral_median'],
                           100*branches['mirrored_RF_mapping']['peak_over_spectral_median'])
        self.assertIn('NOT_format_verification',result['status'])
        with self.assertRaises(ValueError):compare_logged_burst(vals.tobytes(),relative_time_s=10,
            estimated_burst_frequency_hz=1000300000,assumed_tuner_center_hz=1000000000,
            assumed_sample_rate_hz=fs)


if __name__ == "__main__":unittest.main()
