import csv
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from analyze_v3_diagnostic import COLUMNS,analyze


class V3DiagnosticTests(unittest.TestCase):
    def analyze_rows(self, updates):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'test.csv'
            with path.open('w',newline='') as f:
                writer=csv.writer(f);writer.writerow(COLUMNS)
                for update in updates:
                    row=dict.fromkeys(COLUMNS,0);row.update(pressure_hpa=993.7,temperature_c=23,az=9.64)
                    row.update(update);writer.writerow([row[k] for k in COLUMNS])
            before=path.read_bytes();result=analyze(path,'stationary')
            self.assertEqual(path.read_bytes(),before)
            return result

    def test_nominal_units_and_no_admission(self):
        r=self.analyze_rows([{'time_ms':0},{'time_ms':100}])
        self.assertAlmostEqual(r['pressure']['nominal_pa']['mean'],99370)
        self.assertEqual(r['timing']['nominal_logged_rate_hz'],10)
        self.assertFalse(r['navigation_admitted']);self.assertFalse(r['physical_verification'])

    def test_clock_boundaries_are_flagged_not_unwrapped(self):
        r=self.analyze_rows([{'time_ms':100},{'time_ms':100},{'time_ms':0},{'time_ms':1000}])
        self.assertEqual(r['timing']['nonpositive_adjacent_indices'],[1,2])

    def test_missing_and_invalid_pressure(self):
        r=self.analyze_rows([{'pressure_hpa':'nan'},{'pressure_hpa':200},{'temperature_c':100}])
        self.assertEqual(r['pressure']['invalid_or_dashboard_blanked_row_indices'],[0,1,2])
        self.assertEqual(r['pressure']['nominal_pa']['n'],0)

    def test_calibration_all_states_checked(self):
        r=self.analyze_rows([{'cal_sys':float('nan'),'cal_gyro':4,'cal_accel':1.5,'cal_mag':3}])
        for k in ('cal_sys','cal_gyro','cal_accel'):self.assertEqual(r['calibration'][k]['invalid'],1)
        self.assertEqual(r['calibration']['cal_mag']['counts']['3'],1)

    def test_repeated_and_changing_vectors_are_descriptive(self):
        r=self.analyze_rows([{'time_ms':0},{'time_ms':100},{'time_ms':200,'ax':1}])
        self.assertEqual(r['vectors']['accel']['identical_adjacent_vectors'],1)
        self.assertEqual(r['vectors']['accel']['axes']['ax']['maximum'],1)

    def test_unsupported_header_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.csv';p.write_text('time_ms,ax\n1,2\n')
            with self.assertRaises(ValueError):analyze(p,'motion')
