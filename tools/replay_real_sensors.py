"""Offline file-bound replay CLI. Never opens serial or synthesizes RF.

Without independent evidence/configuration it emits a refusal, not a guessed
navigation solution. See REAL_SENSOR_INTEGRATION.md for the configuration API.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from honeywell_nav.recorded_sensors import load_csv,adapt,SensorContract,UnverifiedRecording,sha256
from honeywell_nav.sensor_replay import ReplaySeed,replay,initialize_static
from honeywell_nav.state import OscillatorState
from honeywell_nav.process_noise import ProcessNoise,NoiseDensity
from honeywell_nav.oscillator import FrequencyNoise
from honeywell_nav.attitude_initialization import AttitudeInitializer,InitializationPolicy
from honeywell_nav.sensor_measurements.magnetic import MagnetometerModel,LocalMagneticReference,MagneticCalibration,MagneticChecks
from honeywell_nav.sensor_measurements.barometric import BarometerModel,PressureReference,PressureChecks


def run_recording(csv_path,contract_path=None,configuration_path=None):
    rec=load_csv(csv_path)
    try:
        data=adapt(rec,None if contract_path is None else SensorContract.from_json(contract_path))
    except (ValueError,TypeError) as exc:
        return dict(status='refused',dataset_sha256=rec.sha256,reasons=list(exc.reasons) if isinstance(exc,UnverifiedRecording) else [str(exc)],
            history=[],innovations=[],RF_used=False,absolute_horizontal_accuracy_validated=False)
    if configuration_path is None:
        return dict(status='refused',dataset_sha256=rec.sha256,reasons=['independent_initial_state_and_calibrated_noise_configuration_missing'],
            history=[],innovations=[],RF_used=False,absolute_horizontal_accuracy_validated=False)
    config=json.loads(Path(configuration_path).read_text())
    try:
        if config['dataset_sha256']!=rec.sha256:raise ValueError('replay_configuration_hash_mismatch')
        if config['scenario_kind'] not in ('real','synthetic_test_fixture'):raise ValueError('explicit scenario kind required')
        noise=config['noise'];nav=ProcessNoise(**{k:NoiseDensity(**noise[k]) for k in ('accelerometer','gyroscope','accel_bias_rw','gyro_bias_rw')})
        process=FrequencyNoise(nav,**config['clock_diffusion'])
        mag=None;baro=None
        if config.get('magnetic') is not None:
            spec=config['magnetic']
            mag=MagnetometerModel(LocalMagneticReference(**spec['reference']),MagneticCalibration(**spec['calibration']),MagneticChecks(**spec['checks']))
        if config.get('barometric') is not None:
            spec=config['barometric'];baro=BarometerModel(PressureReference(**spec['reference']),PressureChecks(**spec['checks']))
        initial=config['initialization'];state=OscillatorState.from_vector(initial['state'])
        if initial['method']=='external':
            seed=ReplaySeed(state,initial['joint_covariance'],initial['time_s'],initial['provenance'],
                frozenset(initial['consumed_ids']),initial.get('reference_pressure_pa'),initial.get('barometric_bias_m'))
        elif initial['method']=='stage72_static':
            if mag is None:raise ValueError('Stage 7.2 requires an independently calibrated magnetic reference')
            result,seed=initialize_static(data,prior_state=state,prior_joint_covariance=initial['joint_covariance'],
                initializer=AttitudeInitializer(InitializationPolicy(**initial['policy'])),
                window_start_s=initial['window_start_s'],window_end_s=initial['window_end_s'],
                imu_window_covariance=initial['imu_window_covariance'],magnetic_model=mag,
                magnetic_covariance_t2=config['magnetic']['covariance_sensor_t2'],
                independent_rest_evidence=initial['independent_rest_evidence'],
                prior_observation_ids=frozenset(initial['consumed_ids']),
                reference_pressure_pa=initial.get('reference_pressure_pa'),barometric_bias_m=initial.get('barometric_bias_m'))
            if seed is None:
                return dict(status='initialization_refused',reasons=[result['reason']],history=[],innovations=[],RF_used=False,
                    dataset_sha256=rec.sha256,absolute_horizontal_accuracy_validated=False)
            if baro is not None:
                # Acquisition may shift nuisance means through prior cross terms.
                baro=replace(baro,reference=replace(baro.reference,pressure_pa=seed.reference_pressure_pa,
                    variance_pa2=seed.joint_covariance[17,17]))
        else:raise ValueError('unsupported initialization method')
        result=replay(data,seed,process_noise=process,noise_evidence=config['noise_evidence'],max_step_s=config['max_step_s'],
            magnetic_model=mag,magnetic_covariance_t2=None if mag is None else config['magnetic']['covariance_sensor_t2'],
            barometer_model=baro,pressure_variance_pa2=None if baro is None else config['barometric']['variance_pa2'],
            barometric_bias_rw_m_per_sqrt_s=None if baro is None else config['barometric']['bias_rw_m_per_sqrt_s'])
        result.update(scenario_kind=config['scenario_kind'],contract_sha256=sha256(contract_path),configuration_sha256=sha256(configuration_path))
        return result
    except (ValueError,TypeError,KeyError,np.linalg.LinAlgError) as exc:
        return dict(status='refused',dataset_sha256=rec.sha256,reasons=[type(exc).__name__+': '+str(exc)],
            history=[],innovations=[],RF_used=False,absolute_horizontal_accuracy_validated=False)


def plot_replay(result,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from scipy.spatial.transform import Rotation
    history=result['history']
    if not history:return
    t=np.array([r['time_s'] for r in history]);x=np.array([r['state'] for r in history]);p=np.array([r['covariance'] for r in history])
    fig,axes=plt.subplots(3,2,figsize=(12,10),layout='constrained')
    title='SYNTHETIC TEST FIXTURE — not hardware' if result.get('scenario_kind')=='synthetic_test_fixture' else 'Verified recorded sensor replay — no horizontal ground truth'
    fig.suptitle(title)
    for ax,offset,err,title,unit in [(axes[0,0],0,0,'ECEF displacement from initial prior','m'),
            (axes[0,1],3,3,'ECEF velocity','m/s'),(axes[1,0],10,9,'Body accelerometer bias','m/s²'),
            (axes[1,1],13,12,'Body gyroscope bias','rad/s')]:
        for k in range(3):
            v=x[:,offset+k]-(x[0,offset+k] if offset==0 else 0)
            line=ax.plot(t,v,label='xyz'[k])[0];sd=np.sqrt(p[:,err+k,err+k])
            ax.fill_between(t,v-1.96*sd,v+1.96*sd,color=line.get_color(),alpha=.12)
        ax.set(title=title,ylabel=unit);ax.legend(ncol=3)
    rotations=Rotation.from_quat(x[:,[7,8,9,6]])
    angles=(rotations[0].inv()*rotations).as_rotvec()
    for k in range(3):axes[2,0].plot(t,np.rad2deg(angles[:,k]),label='xyz'[k])
    axes[2,0].set(title='Right rotation relative to initial attitude',ylabel='degrees');axes[2,0].legend(ncol=3)
    for kind in ('magnetic','pressure'):
        rows=[r for r in result['innovations'] if r['sensor']==kind and r['nis'] is not None]
        if rows:axes[2,1].plot([r['time_s'] for r in rows],[r['nis']/len(r['innovation']) for r in rows],'.',label=kind)
    axes[2,1].set(title='All computed innovations, including gate rejects',ylabel='NIS / dimension');axes[2,1].legend()
    for ax in axes.flat:ax.set_xlabel('Verified device epoch (s)');ax.grid(alpha=.2)
    fig.savefig(out/'navigation_bias_innovations.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(2,3,figsize=(12,6),layout='constrained')
    fig.suptitle(title+' — model-conditional 1σ uncertainty')
    for ax,sl,title in zip(axes.flat,[slice(0,3),slice(3,6),slice(6,9),slice(9,12),slice(12,15),slice(15,17)],
                          ['Position (m)','Velocity (m/s)','Right attitude (rad)','Accel bias (m/s²)','Gyro bias (rad/s)','Clock offset/drift (SI)']):
        ax.plot(t,np.sqrt(np.diagonal(p,axis1=1,axis2=2)[:,sl]));ax.set(title=title,xlabel='Device epoch (s)');ax.grid(alpha=.2)
    fig.savefig(out/'uncertainty.png',dpi=150);plt.close(fig)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('csv');parser.add_argument('--contract');parser.add_argument('--configuration');parser.add_argument('--output',required=True)
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    result=run_recording(args.csv,args.contract,args.configuration)
    with (out/'replay.json').open('x') as f:json.dump(result,f,indent=2,allow_nan=False)
    plot_replay(result,out);print(result['status'],result.get('failure') or result.get('reasons') or '',flush=True)


if __name__=='__main__':main()
