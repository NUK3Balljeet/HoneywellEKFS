"""SYNTHETIC CPU-only timing of existing 17-state prediction. No real replay."""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from honeywell_nav.earth import EarthModel
from honeywell_nav.state import OscillatorState
from honeywell_nav.ins import ImuSample
from honeywell_nav.covariance import predict_with_covariance
from honeywell_nav.process_noise import NoiseDensity,ProcessNoise,ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT
from honeywell_nav.oscillator import FrequencyNoise


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);args=p.parse_args()
    earth=EarthModel();state=OscillatorState([6378137,0,0],[0,0,0],[1,0,0,0])
    imu=ImuSample(-earth.effective_gravity(state.position_e),earth.omega_e)
    # Explicit numerical workload only: NOT hardware calibration or a real prior.
    nav=ProcessNoise(*[NoiseDensity(v,u) for v,u in zip([.003,.0001,.00001,.0000001],[ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT])])
    noise=FrequencyNoise(nav,1e-9,1e-11,'1/sqrt(s)','1/s/sqrt(s)');cov=np.eye(17)
    times=[]
    for i in range(55):
        begin=time.perf_counter_ns();result=predict_with_covariance(state,cov,imu,.05,noise,max_step_s=.01)
        elapsed=time.perf_counter_ns()-begin
        if i>=5:times.append(elapsed/1e6)
    assert result.covariance.shape==(17,17) and np.all(np.isfinite(result.covariance))
    result=dict(source='SYNTHETIC_CPU_BENCHMARK_NO_REAL_RECORDING',samples=50,warmups=5,state_dimension=17,
        input_interval_s=.05,internal_max_step_s=.01,mean_runtime_ms=float(np.mean(times)),median_runtime_ms=float(np.median(times)),p95_runtime_ms=float(np.percentile(times,95)),maximum_runtime_ms=float(max(times)),
        hardware_noise_parameters=False,synthetic_noise_amplitudes=[.003,.0001,.00001,.0000001,1e-9,1e-11],synthetic_covariance='identity17 for workload only, not a navigation prior',
        physical_sensor_to_navigation_latency_measured=False,navigation_admitted=False,limitation='Existing nominal+covariance prediction only, no initialization/corrections/IO, single host workload; not an end-to-end real-time guarantee.')
    with Path(args.output).open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
