"""Isolate Family 1 failure causes with the existing prediction and RF harness."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import warnings

import numpy as np
from scipy.stats import chi2
from run_family1_monte_carlo import (
    ROOT, MOUNT, Rotation, Parameters, NominalState, ProcessNoise, NoiseDensity,
    ACCEL_UNIT, GYRO_UNIT, ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT, ImuSample,
    inertial_fixture, quaternion, predict_with_covariance, rotation_matrix,
    encode, digest, prepare_geometry, trajectory_inputs, synthetic_world, run,
)
from honeywell_nav.measurement_update import correct, NisGate, Measurement, MeasurementPrediction

CASES = ("ideal", "gyro_noise", "gyro_bias", "transfer_mismatch", "accel_noise",
         "accel_bias", "initial_attitude", "combined_old_prior", "combined_matched_prior",
         "combined_no_transfer", "combined_small_attitude")
CONTEXT = None
SCALES = np.r_[[100.]*3,[1.]*3,[.1]*3,[.01]*3,[.001]*3]


def supported_score(error, covariance):
    """Quadratic score in the numerically supported subspace."""
    p = covariance / np.outer(SCALES, SCALES)
    values, vectors = np.linalg.eigh(p)
    keep = values > max(values[-1]*1e-10,1e-20)
    projected = vectors.T @ (error/SCALES)
    score = float(np.sum(projected[keep]**2/values[keep]))
    return dict(nees=score, dof=int(keep.sum()),
                null_error_scaled=float(np.linalg.norm(projected[~keep])),
                min_scaled_eigenvalue=float(values[0]))


def safe_inertial(task):
    try:
        return inertial(task)
    except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        return dict(case=task[0],dt_s=task[1],seed=task[2],failure=str(exc),history=[],warning_counts={},worst_warning_eigenvalue=0.)

def initialize(context):
    global CONTEXT
    CONTEXT = context


def inertial(task):
    case, dt, seed = task
    r,v,rot,force,rate = CONTEXT["fixtures"][dt]
    candidate, fit = CONTEXT["candidate"], CONTEXT["fit"]
    common = fit + np.eye(3)*7.292115e-5**2
    combined = case.startswith("combined")
    rng = np.random.default_rng(seed)
    gyro_noise = 1e-4 if case=="gyro_noise" or combined else 0.
    accel_noise = .01 if case=="accel_noise" or combined else 0.
    attitude_sigma = np.deg2rad(.5 if case!="combined_small_attitude" else .05) if case=="initial_attitude" or combined else 0.
    accel_bias_sigma = .02 if case=="accel_bias" or combined else 0.
    pos_sigma, vel_sigma = (1.,.05) if combined else (0.,0.)
    initial_sig = np.r_[[pos_sigma]*3,[vel_sigma]*3,[attitude_sigma]*3,[accel_bias_sigma]*3]
    e = rng.normal(size=12)*initial_sig
    bias = np.zeros(3)
    true_cov = np.zeros((3,3))
    nominal_bias = np.zeros(3)
    if case=="gyro_bias":
        bias = MOUNT@candidate
        # Deterministic known injection, deliberately zero estimated mean.
        true_cov = np.outer(bias,bias)
    elif case=="transfer_mismatch":
        true_cov = np.eye(3)*.0009**2
        bias = rng.multivariate_normal(np.zeros(3),true_cov)
    elif combined:
        transfer = 0. if case=="combined_no_transfer" else .0009
        true_cov = MOUNT@(common+np.eye(3)*transfer**2)@MOUNT.T
        bias = rng.multivariate_normal(MOUNT@candidate,true_cov)
    estimated_cov = true_cov.copy()
    if combined and case=="combined_old_prior":
        estimated_cov = np.eye(3)*.0003**2
    elif combined:
        # A zero-mean baseline prior needs the actual bias second moment.
        estimated_cov += np.outer(MOUNT@candidate,MOUNT@candidate)
    acceleration = force + rng.normal(size=force.shape)*accel_noise/np.sqrt(dt)
    angular = rate+bias+rng.normal(size=rate.shape)*gyro_noise/np.sqrt(dt)
    state = NominalState(r[0]+e[:3],v[0]+e[3:6],
                         quaternion(rot[0]@Rotation.from_rotvec(e[6:9]).as_matrix()),
                         e[9:12],nominal_bias)
    covariance = np.diag(np.r_[initial_sig**2,np.zeros(3)])
    covariance[12:,12:] = estimated_cov
    noise = ProcessNoise(*[NoiseDensity(x,u) for x,u in zip(
        (accel_noise,gyro_noise,0.,0.),(ACCEL_UNIT,GYRO_UNIT,ACCEL_BIAS_UNIT,GYRO_BIAS_UNIT))])
    history=[]
    warning_counts=Counter()
    worst=0.
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always",RuntimeWarning)
        for i,(a,g) in enumerate(zip(acceleration,angular),1):
            prediction=predict_with_covariance(state,covariance,ImuSample(a,g),dt,noise,max_step_s=dt)
            state,covariance=prediction.state,prediction.covariance
            if np.isclose(i*dt,round(i*dt/5)*5):
                angle=Rotation.from_matrix(rotation_matrix(state.quaternion_eb).T@rot[i]).as_rotvec()
                error=np.r_[r[i]-state.position_e,v[i]-state.velocity_e,angle,
                            -state.accel_bias_b,bias-state.gyro_bias_b]
                row=dict(time_s=i*dt,error=error,covariance=covariance,**supported_score(error,covariance))
                row["quaternion_norm_error"]=abs(np.linalg.norm(state.quaternion_eb)-1)
                row["symmetry_error"]=np.max(np.abs(covariance-covariance.T))
                history.append(row)
    for warning in messages:
        msg=str(warning.message)
        warning_counts[msg.split(" has roundoff-scale")[0]]+=1
        if "roundoff-scale negative eigenvalue" in msg:
            worst=min(worst,float(msg.split("eigenvalue ")[1].split(";")[0]))
    return dict(case=case,dt_s=dt,seed=seed,history=history,
                warning_counts=warning_counts,worst_warning_eigenvalue=worst)


def gating_diagnostic():
    """Known-geometry conditional acquisition with a held-out satellite check.

    This probes offset initialization and fault discrimination using the
    production correction gate, while preserving the production filter.
    """
    p,geometry,inputs=CONTEXT["rf"]
    carrier=p.synthetic_carrier_hz
    ids=np.flatnonzero(inputs.rf_visible[1])
    n=len(ids)
    h=np.zeros((n,17));h[:,15]=-carrier
    # Geometry uncertainty is separately propagated by full-harness trials.
    results=[]
    gate=NisGate(confidence=.99)
    from honeywell_nav.state import OscillatorState
    nav=NominalState(inputs.position[0],inputs.velocity[0],quaternion(inputs.rotation[0]))
    for fault in ("clean","one_track_200hz","common_800hz"):
        innovation=np.full(n,-carrier*500e-9)
        if fault=="one_track_200hz":
            innovation[0]+=200.
        elif fault=="common_800hz":
            innovation+=800.
        for method,sd in (("narrow",5),("broad_assumed",200),("first_acquisition_bound",500),
                          ("coarse_split",5),("bounded_retry",5)):
            values=innovation.copy()
            state=OscillatorState.from_navigation(nav,0.,0.)
            covariance=np.diag(np.r_[np.ones(15)*1e-8,(sd*1e-9)**2,(1e-9)**2])
            estimate=0.
            eligible=True
            if method in ("coarse_split","bounded_retry"):
                # At least three independent tracks and a fixed search bound.
                # Fit on all but the last track, then validate on the last.
                estimate=-np.mean(values[:-1])/carrier
                residual=values+carrier*estimate
                eligible=n>=3 and abs(estimate)<=1000e-9 and np.max(np.abs(residual))<=5.
                if method=="coarse_split" and eligible:
                    state=OscillatorState.from_navigation(nav,estimate,0.)
                    covariance[15,15]=(2e-9)**2
                elif method=="bounded_retry" and eligible:
                    covariance[15,15]=(500e-9)**2
            prediction=lambda s: MeasurementPrediction(np.full(n,-carrier*s.frequency_offset),h,("Hz",)*n)
            measurement=Measurement(values,np.eye(n)*(1.+(carrier*.2e-9)**2),("Hz",)*n,
                                    fault+method,0.)
            result=correct(state,covariance,measurement,prediction,state_time_s=0.,gate=gate)
            residual=values-prediction(state).value
            s=h@covariance@h.T+measurement.covariance
            results.append(dict(fault=fault,strategy=method,eligible=eligible,
                                accepted=bool(result.accepted and eligible),
                                gate_accepted=result.accepted,innovation_hz=residual,
                                innovation_covariance_hz2=s,nis=result.nis,threshold=result.gate_threshold,
                                coarse_estimate_ppb=estimate*1e9,
                                posterior_offset_ppb=result.state.frequency_offset*1e9,
                                dof=n))
    return results


def oscillator(task):
    strategy,seed=task
    p,geometry,inputs=CONTEXT["rf"]
    sd={"narrow":5.,"broad":200.,"first_acquisition":500.}[strategy]
    p=replace(p,oscillator_sigma_fractional=sd*1e-9)
    world=synthetic_world(p,inputs,geometry,seed=seed,profile="baseline")
    dd=2e-9-world["d"][0]
    dy=500e-9-world["y"][0]+dd*inputs.times
    idx=np.rint(geometry["times_s"]/p.dt_s).astype(int)
    world["y"]+=dy;world["d"]+=dd
    world["rf"]-=p.synthetic_carrier_hz*dy[idx,None]
    rng=np.random.default_rng(np.random.SeedSequence([seed,55]))
    sigma=np.r_[[100.]*3,[.5]*3,np.deg2rad([2,2,5]),[.015]*3,[.00015]*3,sd*1e-9,1e-9]
    initial=rng.normal(size=17)*sigma
    initial[15:]=[-500e-9,-2e-9]
    result=run(p,geometry,world,configuration="full",initial_horizontal_error_m=0.,
               initial_error_vector=initial,initial_prior_covariance=np.diag(sigma**2),diagnostics=True)
    rf=[x for x in result["innovations"] if x["sensor"]=="doppler"]
    return dict(strategy=strategy,seed=seed,failure=result["summary"]["failure"],
                first=rf[0],accepted=sum(x["accepted"] for x in rf),attempted=len(rf),
                last_offset_error_ppb=result["history"][-1]["clock_offset_error"]*1e9,
                last_drift_error_ppb_s=result["history"][-1]["clock_drift_error_per_s"]*1e9,
                final_nees_17=result["history"][-1]["nees_17"],
                innovations=rf)


def context():
    old=json.loads((ROOT/"docs/family1_ekf_validation/results.json").read_text())
    first=old["v5"][0]
    p=Parameters(duration_s=20.,dt_s=.5,synthetic_carrier_hz=1_625_800_000.)
    geom=prepare_geometry(p,ROOT/"tests/data/orbits")
    return dict(candidate=np.array(first["estimate_radps"]),
                fit=np.array(first["groups"]["training"]["mean_covariance_rad2ps2"]["5"]),
                fixtures={dt:inertial_fixture("combined",120,dt) for dt in (1.,.5,.25)},
                rf=(p,geom,trajectory_inputs(p,"moving",geom)))


def launch():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--trials",type=int,default=32)
    parser.add_argument("--workers",type=int,default=8)
    parser.add_argument("--mesh-only",action="store_true")
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    c=context()
    initialize(c)
    jobs=[(case,dt,base+i) for dt,base,count in ((1.,800000,args.trials),(.5,900000,8),(.25,1000000,4))
          for case in CASES for i in range(count)]
    rfjobs=[(strategy,1100000+i) for strategy in ("narrow","broad","first_acquisition") for i in range(args.trials)]
    if args.mesh_only:
        jobs=[(case,dt,1200000+i) for dt in (1.,.5,.25) for case in ("ideal","transfer_mismatch","combined_old_prior","combined_matched_prior") for i in range(args.trials)]
        rfjobs=[]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize,initargs=(c,)) as pool:
        for file,fn,tasks in (("inertial_trials.jsonl",safe_inertial,jobs),("rf_trials.jsonl",oscillator,rfjobs)):
            with (args.output/file).open("x",encoding="utf-8") as stream:
                for k,result in enumerate(pool.map(fn,tasks,chunksize=2),1):
                    stream.write(json.dumps(result,default=encode,allow_nan=False)+"\n")
                    if k%32==0:
                        stream.flush()
                        print(file,k,"/",len(tasks),flush=True)
    diagnostics=gating_diagnostic()
    (args.output/"gating.json").write_text(json.dumps(diagnostics,default=encode,indent=2),encoding="utf-8")
    (args.output/"manifest.json").write_text(json.dumps(dict(trials=args.trials,cases=CASES,
        seed_sets=dict(holdout=800000,development=900000,refinement=1000000,rf=1100000),
        covariance_floor=0,source_sha256=digest(Path(__file__)),
        preceding_results_sha256=digest(ROOT/"docs/family1_monte_carlo/results.json")),indent=2),encoding="utf-8")


if __name__=="__main__":
    launch()


