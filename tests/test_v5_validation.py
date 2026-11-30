from pathlib import Path
import sys
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from validate_v5_recording import unwrap_observation,pressure_flag_checks
from honeywell_nav.recorded_sensors import Recording,historical_blockers
from validate_v5_recording import HEADER


class V5ValidationTests(unittest.TestCase):
    def test_supported_modulo_wrap_keeps_host_separate(self):
        raw=[2**32-60000,2**32-20000,20000,60000];host=np.array([0,.041,.081,.122]);copy=host.copy()
        unwrapped,events=unwrap_observation(raw,[1,2,3,4],host)
        self.assertEqual(events,[2]);np.testing.assert_array_equal(np.diff(unwrapped),[40000]*3)
        np.testing.assert_array_equal(host,copy)

    def test_reset_not_conflated_with_rollover(self):
        with self.assertRaises(ValueError):unwrap_observation([50000,10],[100,1],[0,.04])
        with self.assertRaises(ValueError):unwrap_observation([50000,10],[100,101],[0,.04])

    def test_host_disagreement_refuses_ambiguous_wrap(self):
        with self.assertRaises(ValueError):unwrap_observation([2**32-20000,20000],[1,2],[0,10])

    def test_duplicate_or_fractional_timestamp_refused(self):
        with self.assertRaises(ValueError):unwrap_observation([10,10],[1,2],[0,.04])
        with self.assertRaises(ValueError):unwrap_observation(['10.5','20'],[1,2],[0,.04])

    def test_missing_sequences_remain_missing(self):
        result,events=unwrap_observation([10,40010,160010],[1,2,5],[0,.04,.16])
        self.assertEqual(len(result),3);self.assertEqual(result[-1]-result[-2],120000);self.assertEqual(events,[])

    def test_baro_flag_distinguishes_cache_and_equal_new_numbers(self):
        r=pressure_flag_checks([1000,1000,1000,1001],[20]*4,[1,0,1,0])
        self.assertEqual(r['cached_pairs_changed'],1);self.assertEqual(r['new_pairs_identical'],1)
        with self.assertRaises(ValueError):pressure_flag_checks([1,2],[20,20],[0,2])

    def test_extended_V5_does_not_bypass_existing_schema_guard(self):
        record=Recording('synthetic-test','0'*64,HEADER,({'seq':'1'},),())
        self.assertEqual(record.schema,'unrecognized')
        self.assertIn('unrecognized_schema_requires_explicit_mapping_and_provenance',historical_blockers(record))
