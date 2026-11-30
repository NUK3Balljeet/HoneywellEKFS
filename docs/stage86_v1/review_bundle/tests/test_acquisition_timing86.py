import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from benchmark_timing86 import compile_simulator
from honeywell_nav.acquisition_hwa2 import FIELDS,PHYSICAL,frame,parse,Recorder2,PressureTracker,reexport
from honeywell_nav.acquisition_protocol import parse as parse_hwa1,SequenceTracker


class Timing86Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.base=Path(cls.tmp.name);cls.exe=compile_simulator(cls.base/'build')
        cls.wire={};cls.results={};cls.packets={}
        for mode in ['healthy','faults','badpressure','noready']:
            dest=cls.base/(mode+'.bin');cls.results[mode]=json.loads(subprocess.check_output([str(cls.exe),str(dest),mode],text=True))
            cls.wire[mode]=dest.read_bytes();cls.packets[mode]=[parse(x) for x in cls.wire[mode].splitlines(keepends=True)]
        cls.first=next(p for p in cls.packets['healthy'] if p.kind=='D' and p.fields['health_ok']=='1' and p.fields['dps_new']=='1')
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def changed(self,**updates):
        f=self.first.fields;f.update(updates);return frame('D',0,self.first.sequence,self.first.device_us,[f[k] for k in FIELDS])
    def record(self,raw,label):
        dest=self.base/label
        with Recorder2(dest,asset='SYNTHETIC',session=label) as r:
            for i in range(0,len(raw),113):r.consume(raw[i:i+113],host_utc='2001-01-01T00:00:00+00:00',host_monotonic_ns=i)
        return dest
    def test_actual_sketch_default_has_no_status_pause(self):
        data=[p for p in self.packets['healthy'] if p.kind=='D'];self.assertEqual(len(data),600)
        starts=[int(p.fields['bno_start_us']) for p in data]
        self.assertLess(max(b-a for a,b in zip(starts,starts[1:])),51000)
        self.assertEqual(self.results['healthy']['tx_drops'],0)
    def test_protocol_version_separate_from_HWA1(self):
        with self.assertRaises(ValueError):parse_hwa1(self.changed())
        self.assertEqual(parse(self.changed()).fields['bno_mask'],'7')
    def test_crc_failure_preserves_original_bytes(self):
        raw=bytearray(self.changed());raw[10]^=1;dest=self.record(bytes(raw),'crc')
        self.assertEqual((dest/'telemetry.bin').read_bytes(),raw)
        m=json.loads((dest/'manifest.json').read_text());self.assertEqual(m['counts']['corrupt_or_semantic_errors'],1)
    def test_missing_failed_vector_not_fabricated(self):
        p=parse(self.changed(bno_mask='6',ax_count='NA',ay_count='NA',az_count='NA'));self.assertEqual(p.fields['ax_count'],'NA')
        with self.assertRaises(ValueError):parse(self.changed(bno_mask='6'))
    def test_observation_offsets_not_physical_timestamps(self):
        with self.assertRaises(ValueError):parse(self.changed(mag_offset_us='0'))
        dest=self.record(self.wire['healthy'],'physical')
        with (dest/'telemetry.csv').open() as f:rows=list(csv.DictReader(f))
        self.assertTrue(all(all(row[k]=='' for k in PHYSICAL) for row in rows))
    def test_core_rollover(self):self.assertEqual(subprocess.run([str(self.exe),'unused','core_clock']).returncode,0)
    def test_core_irregular_schedule_no_catchup_burst(self):self.assertEqual(subprocess.run([str(self.exe),'unused','core_scheduler']).returncode,0)
    def test_core_frame_overflow_is_atomic(self):self.assertEqual(subprocess.run([str(self.exe),'unused','core_buffer']).returncode,0)
    def test_real_sketch_rollover_extension(self):
        tracker=SequenceTracker();flags=[]
        for p in self.packets['healthy']:flags+=tracker.check(p)[1]
        self.assertIn('micros_rollover_extended_by_firmware',flags)
    def test_sensor_dropouts_are_explicit(self):
        data=[p.fields for p in self.packets['faults'] if p.kind=='D'];self.assertTrue(any(f['bno_mask']!='7' for f in data))
        self.assertGreater(self.results['faults']['io_errors'],0);self.assertGreaterEqual(self.results['faults']['timeouts'],2)
    def test_serial_backpressure_and_irregular_stall_counted(self):
        self.assertGreaterEqual(self.results['faults']['tx_drops'],19)
        self.assertGreater(self.results['faults']['missed_polls'],0)
    def test_missing_conversion_disables_DPS_without_fake_new_values(self):
        self.assertEqual(self.results['noready']['dps_enabled'],0)
        self.assertEqual(self.results['noready']['io_errors'],0)
        self.assertEqual(self.results['noready']['timeouts'],1)
        last=[p.fields for p in self.packets['noready'] if p.kind=='D'][-1]
        self.assertEqual(last['dps_new'],'0')
    def test_delayed_health_is_flagged(self):
        dest=self.record(self.wire['faults'],'health')
        with (dest/'telemetry.csv').open() as f:rows=list(csv.DictReader(f))
        self.assertTrue(any('health_invalid_or_stale' in r['flags'] for r in rows))
    def test_cached_bounds_remain_bound_to_cached_values(self):
        tracker=PressureTracker()
        for p in self.packets['healthy']:
            if p.kind=='D':tracker.check(p.fields)
        f=self.first.fields;tracker=PressureTracker();tracker.check(f);f['dps_new']='0';f['p_cmd_us']=str(int(f['p_cmd_us'])+1)
        with self.assertRaises(ValueError):tracker.check(f)
    def test_repeated_DPS_completion_refused(self):
        f=self.first.fields;t=PressureTracker();t.check(f)
        with self.assertRaises(ValueError):t.check(f)
    def test_raw_receipt_stamps_reexport_reproducible(self):
        dest=self.record(self.wire['healthy'],'roundtrip');new=self.base/'reexport';reexport(dest,new)
        for name in ['telemetry.bin','telemetry.csv','events.jsonl','receipts.jsonl']:self.assertEqual((dest/name).read_bytes(),(new/name).read_bytes())
        manifest=json.loads((dest/'manifest.json').read_text());self.assertEqual(manifest['logger_version'],'8.6.0-draft')
        manifest['logger_source_sha256']='0'*64;(dest/'manifest.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,'Restore exact'):reexport(dest,self.base/'wrong_version')
    def test_repeated_packet_not_second_observation(self):
        raw=self.changed();dest=self.record(raw+raw,'repeat');m=json.loads((dest/'manifest.json').read_text())
        self.assertEqual(m['counts']['data_rows'],1);self.assertEqual(m['counts']['repeated_messages'],1)
    def test_oversized_and_incomplete_serial_preserved(self):
        raw=b'x'*700+b'\npartial';dest=self.record(raw,'oversized');self.assertEqual((dest/'telemetry.bin').read_bytes(),raw)
        self.assertIn('incomplete_tail_retained',(dest/'events.jsonl').read_text())
    def test_health_failure_cannot_have_fake_registers(self):
        with self.assertRaises(ValueError):parse(self.changed(health_ok='0'))
    def test_new_pressure_requires_commanded_pair_bounds(self):
        with self.assertRaises(ValueError):parse(self.changed(p_ready_us='0'))
    def test_lost_startup_metadata_is_not_complete(self):
        raw=b''.join(line for line in self.wire['healthy'].splitlines(keepends=True) if not(parse(line).kind=='M' and 'build' in parse(line).fields))
        dest=self.record(raw,'missing_build')
        with (dest/'telemetry.csv').open() as f:rows=list(csv.DictReader(f))
        self.assertTrue(all(r['metadata_complete']=='0' for r in rows))
    def test_reset_conflict_latches_refusal_even_after_clock_catches_up(self):
        original=self.changed();reset=frame('M',0,0,5,['firmware','synthetic_reset'])
        f=self.first.fields;f['dps_new']='0';later=frame('D',0,self.first.sequence+100,self.first.device_us+10000000,[f[k] for k in FIELDS])
        dest=self.record(original+reset+later,'epoch_lock');m=json.loads((dest/'manifest.json').read_text())
        self.assertTrue(m['epoch_locked']);self.assertEqual(m['counts']['data_rows'],1)
    def test_existing_navigation_admission_still_refuses_HWA2(self):
        from honeywell_nav.recorded_sensors import load_csv,adapt,UnverifiedRecording
        dest=self.record(self.wire['healthy'],'admission')
        with self.assertRaises(UnverifiedRecording):adapt(load_csv(dest/'telemetry.csv'))
    def test_host_serial_exception_and_partial_bytes_remain_reproducible(self):
        dest=self.base/'host_exception'
        with self.assertRaises(OSError):
            with Recorder2(dest,session='host-exception') as r:
                r.consume(b'partial',host_utc='2001-01-01T00:00:00+00:00',host_monotonic_ns=1)
                raise OSError('synthetic serial disconnect')
        new=self.base/'host_exception_copy';reexport(dest,new)
        self.assertEqual((dest/'events.jsonl').read_bytes(),(new/'events.jsonl').read_bytes())
        self.assertEqual((dest/'telemetry.bin').read_bytes(),b'partial')
    def test_failed_compensation_does_not_overwrite_cached_pair(self):
        tracker=PressureTracker()
        for p in self.packets['badpressure']:
            if p.kind=='D':tracker.check(p.fields)
        last=[p.fields for p in self.packets['badpressure'] if p.kind=='D'][-1]
        self.assertEqual(last['dps_enabled'],'0');self.assertEqual(float(last['pressure_pa']),100000)
    def test_health_register_byte_limits(self):
        with self.assertRaises(ValueError):parse(self.changed(calibration='1000'))
    def test_equal_BNO_vectors_are_not_claimed_fresh_or_cached(self):
        f=self.first.fields;f['dps_new']='0'
        second=frame('D',0,self.first.sequence+1,self.first.device_us+50000,[f[k] for k in FIELDS])
        dest=self.record(self.changed()+second,'same_vectors');m=json.loads((dest/'manifest.json').read_text())
        self.assertEqual(m['counts']['numerically_repeated_accel_vectors'],1)
        self.assertFalse(m['navigation_admitted'])
