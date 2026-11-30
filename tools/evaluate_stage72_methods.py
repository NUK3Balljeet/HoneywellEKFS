"""Independent method comparison and multi-pose calibration ensemble."""
from pathlib import Path
import json
import sys
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.stats import chi2
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'tools'))
from evaluate_stage72_initialization import fixture,POLICY
from honeywell_nav.attitude_initialization import AttitudeInitializer,calibrate_accelerometer
from honeywell_nav.quaternion import rotation_matrix
from honeywell_nav.simulation.consistency import nees

def main():
    methods=[]
    for k in range(50):
        s,p,w,model,m,_,_=fixture(721000+k,'large')
        a=AttitudeInitializer(POLICY).initialize(s,p,w,model,m,multistart=False)
        b=AttitudeInitializer(POLICY).initialize(s,p,w,model,m,multistart=True)
        row=dict(seed=721000+k,single_accepted=a['accepted'],multi_accepted=b['accepted'])
        if a['accepted'] and b['accepted']:
            row['rotation_difference_rad']=float(np.linalg.norm(Rotation.from_matrix(
                rotation_matrix(a['state'].quaternion_eb).T@rotation_matrix(b['state'].quaternion_eb)).as_rotvec()))
            row['fit_statistic_difference']=float(a['fit_statistic']-b['fit_statistic'])
        methods.append(row)
    calibration=[]
    for k in range(100):
        rng=np.random.default_rng(740000+k)
        directions=rng.normal(size=(24,3));directions/=np.linalg.norm(directions,axis=1)[:,None]
        bias=rng.normal(size=3)*.1
        measurements=9.8*directions+bias+rng.normal(size=(24,3))*.002
        r=calibrate_accelerometer(measurements,np.eye(72)*.002**2,9.8,provenance='synthetic independent 24-pose additive-bias MC')
        e=bias-r['bias_b_mps2'];score=nees(e,r['covariance'])
        calibration.append(dict(seed=740000+k,accepted=r['accepted'],error_mps2=float(np.linalg.norm(e)),
                               nees3=score,covered95=bool(score<chi2.ppf(.95,3))))
    output=dict(methods=methods,calibration=calibration,summary=dict(
        single_accepted=sum(r['single_accepted'] for r in methods),multi_accepted=sum(r['multi_accepted'] for r in methods),
        max_rotation_difference_rad=max(r.get('rotation_difference_rad',0) for r in methods),
        calibration_accepted=sum(r['accepted'] for r in calibration),
        calibration_mean_error_mps2=float(np.mean([r['error_mps2'] for r in calibration])),
        calibration_mean_nees3=float(np.mean([r['nees3'] for r in calibration])),
        calibration_coverage95=float(np.mean([r['covered95'] for r in calibration])),
        calibration_nees_mean_reference95=(chi2.ppf([.025,.975],300)/100).tolist()))
    with (ROOT/'docs/stage72_methods.json').open('x') as f:json.dump(output,f,indent=2,allow_nan=False)
    print(json.dumps(output['summary'],indent=2))

if __name__=='__main__':main()
