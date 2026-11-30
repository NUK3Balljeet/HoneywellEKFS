import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from controlled_calibration import diagonal_candidate,discover,load_capture,block_summary,sha,gyro_capture,accel_manifest
from analyze_v3_diagnostic import COLUMNS


class CalibrationWorkflowTests(unittest.TestCase):
    def test_six_face_candidate_recovers_diagonal_synthetic_parameters(self):
        b=np.array([.1,-.2,.3]);s=np.array([.98,1.02,1.01]);g=9.8;means={};var={}
        for i,k in enumerate('XYZ'):
            for sign in [-1,1]:
                x=np.zeros(3);x[i]=sign*g
                label=('+' if sign==1 else '-')+k;means[label]=b+s*x;var[label]=np.ones(3)*.001
        r=diagonal_candidate(means,var,g,.01)
        np.testing.assert_allclose(r['offset_nominal_mps2'],b);np.testing.assert_allclose(r['measured_per_true_scale'],s)
        self.assertFalse(r['navigation_admitted'])
        self.assertGreater(r['shared_scale_covariance_from_gravity'][0][1],0)

    def test_sign_mismatch_and_missing_gravity_refused(self):
        means={s+k:np.zeros(3) for s in '+-' for k in 'XYZ'};v={k:np.ones(3) for k in means}
        with self.assertRaises(ValueError):diagonal_candidate(means,v,9.8,.01)
        with self.assertRaises(ValueError):diagonal_candidate(means,v,float('nan'),.01)

    def test_discover_does_not_create_a_capture(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(discover(d),[])
            self.assertEqual(list(Path(d).iterdir()),[])

    def test_hash_bound_selection_and_operator_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'HoneywellDashboard_actual.csv'
            with p.open('w',newline='') as f:
                w=csv.writer(f);w.writerow(COLUMNS)
                for i in range(301):
                    row=dict.fromkeys(COLUMNS,0);row.update(time_ms=i*100,az=9.8,pressure_hpa=1000,temperature_c=20)
                    w.writerow([row[k] for k in COLUMNS])
            record=dict(csv=p.name,sha256=sha(p),start_ms=0,end_ms=30000,pose='+Z',role='fit',physical_mounting='synthetic test fixture',operator_rest_observation='synthetic fixture',start_wall_time='synthetic',stop_wall_time='synthetic',configuration='synthetic')
            data,_=load_capture(record,d);summary=block_summary(data,['ax','ay','az']);self.assertEqual(summary['blocks'],6)
            r=gyro_capture(p,'Z',0,10000);np.testing.assert_allclose(r['integrated_logged_deg'],[0,0,0])
            with self.assertRaises(ValueError):gyro_capture(p,'Z',0,None)
            manifest=Path(d)/'request.json';manifest.write_text(json.dumps({'captures':[record,dict(record,role='holdout')]}))
            with self.assertRaisesRegex(ValueError,'Overlapping'):accel_manifest(manifest)
            record['sha256']='0'*64
            with self.assertRaises(ValueError):load_capture(record,d)


class NativePressureGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();folder=Path(cls.tmp.name)
        vcvars=Path('C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Auxiliary/Build/vcvars64.bat')
        if not vcvars.exists():raise unittest.SkipTest('Native MSVC unavailable; native guard test requires compiler')
        shell='call "'+str(vcvars)+'" >nul && set'
        environment=subprocess.check_output(shell,shell=True,text=True,errors='replace')
        env=os.environ.copy()
        for line in environment.splitlines():
            if '=' in line and not line.startswith('='):
                k,v=line.split('=',1);env[k]=v
        cpp=folder/'guard.cpp';cls.exe=folder/'guard.exe'
        cpp.write_text('#include "'+str(ROOT/'firmware/ENOCH_V3_ReferenceGuard/PressureReference.h').replace('\\','/')+'"\n'+r'''
#include <stdlib.h>
int main(int argc, char** argv) {
  int test=atoi(argv[1]); PressureReference r;
  if(test==0) {r.observe(1393.7f,23,0,true);r.observe(NAN,23,1,true);return r.ready()||r.rejected!=2;}
  if(test==1) {for(int i=0;i<120;i++)r.observe(1000,23,i*100,true);return !r.ready()||fabs(r.reference-1000)>.001||fabs(r.altitude(1000,23))>.01;}
  if(test==2) {for(int i=0;i<200;i++)r.observe(1000,23,i*100,false);return r.ready()||r.count;}
  if(test==3) {for(int i=0;i<120;i++)r.observe(1000,23,i*100,true);float old=r.reference;r.observe(1400,23,13000,true);return !isnan(r.altitude(1400,23))||r.reference!=old||r.rejected!=1;}
  if(test==4) {for(int i=0;i<200;i++)r.observe(1000+(i%2?1:-1),23,i*100,true);return r.ready();}
  if(test==5) {for(uint32_t i=0;i<120;i++)r.observe(1000,23,(uint32_t)(0xFFFFFFFFUL-2000+i*100),true);return !r.ready();}
  return 9;
}
''')
        compiler=Path('C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Tools/MSVC/14.51.36231/bin/Hostx64/x64/cl.exe')
        result=subprocess.run([str(compiler),'/nologo','/EHsc','/std:c++14',str(cpp),'/Fe:'+str(cls.exe),'/Fo:'+str(folder/'guard.obj')],env=env,capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stdout+result.stderr)

    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def check_case(self,case):self.assertEqual(subprocess.run([str(self.exe),str(case)]).returncode,0)
    def test_impossible_startup_rejected(self):self.check_case(0)
    def test_settled_reference_and_zero_altitude(self):self.check_case(1)
    def test_cached_no_update_cannot_fill_window(self):self.check_case(2)
    def test_bad_current_does_not_rezero_reference(self):self.check_case(3)
    def test_unstable_window_never_forced_ready(self):self.check_case(4)
    def test_warmup_crosses_unsigned_clock_rollover(self):self.check_case(5)
