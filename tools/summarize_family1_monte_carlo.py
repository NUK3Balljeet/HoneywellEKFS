"""Summarize the Family 1 holdout and evaluate actual Doppler Jacobians."""
import argparse
from collections import Counter
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import chi2

from run_family1_monte_carlo import (
    ROOT, RF, OBS, Rotation, ImuSample, NominalState, OscillatorState,
    ProcessNoise, NoiseDensity, FrequencyNoise, ACCEL_UNIT, GYRO_UNIT,
    ACCEL_BIAS_UNIT, GYRO_BIAS_UNIT, DopplerModel, SatelliteState,
    analyze, build_context, digest, encode, predict_with_covariance, quaternion, trajectory_inputs,
)


def chi_mean_expectation(dof):
    """Ideal central 95% interval for pooled normalized quadratic scores."""
    return chi2.ppf([.025,.975], dof)/dof


def bootstrap_ratio(numerator, denominator):
    """Independent runs as clusters, retaining all within-run dependence."""
    a, b = np.asarray(numerator), np.asarray(denominator)
    rng = np.random.default_rng(703)
    i = rng.integers(len(a), size=(2000,len(a)))
    denom = b[i].sum(axis=1)
    return np.quantile(a[i].sum(axis=1)[denom>0]/denom[denom>0], [.025,.975]) if np.any(denom>0) else None


def stats(rows, dim):
    e = np.array([r["error"] for r in rows])
    p = np.mean([r["covariance"] for r in rows], axis=0)
    empirical = np.cov(e, rowvar=False)
    nees = np.array([r["nees"] for r in rows])
    coverage = int((nees <= chi2.ppf(.95,dim)).sum())
    return dict(completed=len(rows), state_dimension=dim,
                final_position_percentiles_m=np.percentile(np.linalg.norm(e[:,:3],axis=1),[5,50,95,100]),
                final_attitude_rmse_deg=np.rad2deg(np.sqrt(np.mean(np.sum(e[:,6:9]**2,axis=1)))),
                final_velocity_rmse_mps=np.sqrt(np.mean(np.sum(e[:,3:6]**2,axis=1))),
                final_position_rmse_m=np.sqrt(np.mean(np.sum(e[:,:3]**2,axis=1))),
                gyro_bias_rmse_radps=np.sqrt(np.mean(np.sum(e[:,12:15]**2,axis=1))),
                position_within_500m_count=int((np.linalg.norm(e[:,:3],axis=1) <= 500).sum()),
                gyro_bias_mean_error_radps=e[:,12:15].mean(axis=0),
                mean_error=e.mean(axis=0), empirical_covariance=empirical, mean_predicted_covariance=p,
                empirical_to_predicted_variance_ratio=np.diag(empirical)/np.diag(p),
                raw_mean_nees=nees.mean(), normalized_mean_nees=nees.mean()/dim,
                normalized_nees_bootstrap_ci=bootstrap_ratio(nees, np.full(len(nees),dim)),
                normalized_nees_ideal_band=chi_mean_expectation(len(rows)*dim),
                joint_95_coverage=coverage/len(rows),
                joint_95_coverage_wilson=wilson(coverage,len(rows)),
                max_covariance_asymmetry=max(r["symmetry_max_abs"] for r in rows),
                min_scaled_covariance_eigenvalue=min(r["scaled_min_eigenvalue"] for r in rows),
                max_quaternion_norm_error=max(r["quaternion_norm_error"] for r in rows))


def wilson(k,n):
    z=1.959963984540054
    p=k/n
    midpoint=(p+z*z/(2*n))/(1+z*z/n)
    half=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return [max(0.,midpoint-half),min(1.,midpoint+half)]


def aggregate(manifest, trials):
    output = {}
    for scenario in (*manifest["inertial"], *manifest["rf"]):
        subset = [r for r in trials if r["scenario"]==scenario]
        good = [r for r in subset if "failure" not in r]
        if len(subset) != manifest["trials_per_scenario"] or len({r["seed"] for r in subset}) != len(subset):
            raise ValueError(f"Incomplete or duplicated trial set for {scenario}")
        warnings = Counter()
        for r in subset:
            warnings.update(r["external_warning_counts"])
            warnings.update(r.get("warning_counts", {}))
        report = dict(attempted=len(subset), completed=len(good),
                      failures=Counter(r["failure"] for r in subset if "failure" in r),
                      warning_counts=warnings,
                      unexpected_warnings=sorted({s for r in subset for s in r.get("unexpected_warnings", [])}),
                      warning_examples=sorted({s for r in subset for s in r["warning_examples"]})[:10],
                      min_reported_roundoff_eigenvalue=min(min(r["external_minimum_reported_eigenvalue"],
                         r.get("minimum_reported_scaled_negative_eigenvalue",0.)) for r in subset))
        output[scenario] = report
        if len(good)<2:
            continue
        if scenario in manifest["inertial"]:
            report["cases"] = {}
            for name in "ABCD":
                rows = [r["cases"][name] for r in good]
                summary = stats(rows,15)
                time_rmse = np.sqrt(np.mean([r["time_mse"] for r in rows],axis=0))
                time_rmse[0] = np.rad2deg(time_rmse[0])
                summary["trajectory_rmse_deg_mps_m"] = time_rmse
                report["cases"][name] = summary
            report["max_B_D_navigation_difference"] = max(r["max_B_D_navigation_difference"] for r in good)
            report["max_B_D_covariance_difference"] = max(r["max_B_D_covariance_difference"] for r in good)
            report["aiding_derived_rank"] = 0
            continue
        trials_stats = [r["stats"] for r in good]
        report.update(stats(trials_stats,17))
        errs = np.array([r["error"][15:] for r in trials_stats])*1e9
        first = np.array([r["first_nis_dof"] for r in good if r["first_nis_dof"] is not None])
        total_nis, dof = (np.array([r[k] for r in good]) for k in ("nis_total","dof_total"))
        accepted = sum(r["accepted_epochs"] for r in good)
        available = sum(r["available_epochs"] for r in good)
        report.update(clock_rmse_ppb_ppb_s=np.sqrt(np.mean(errs**2,axis=0)),
                      clock_5_50_95_error_ppb_ppb_s=np.percentile(errs,[5,50,95],axis=0),
                      available_epochs=available, accepted_epochs=accepted,
                      missing_epochs=int(RF[scenario][0])*len(good)-available,
                      rejection_fraction=(available-accepted)/available if available else None,
                      zero_acceptance_trials=sum(r["accepted_epochs"]==0 for r in good),
                      prefit_innovation_rms_hz=np.sqrt(sum(r["innovation_sum_sq"] for r in good)/dof.sum()) if dof.sum() else None,
                      pooled_nis_per_dof=total_nis.sum()/dof.sum() if dof.sum() else None,
                      clustered_nis_ci=bootstrap_ratio(total_nis,dof),
                      first_available_nis_per_dof=first[:,0].sum()/first[:,1].sum() if len(first) else None,
                      first_dof=int(first[:,1].sum()) if len(first) else 0,
                      first_nis_bootstrap_ci=bootstrap_ratio(first[:,0],first[:,1]) if len(first) else None,
                      first_nis_ideal_band=chi_mean_expectation(first[:,1].sum()) if len(first) else None)
    return output


def observability(context):
    p, geometry, moving = context["rf"]
    stationary = trajectory_inputs(p,"stationary",geometry)
    n = len(geometry["norad_ids"])
    nav_scales = np.r_[[1000.]*3,[1.]*3,[.1]*3,[.01]*3,[.0001]*3,1e-7,1e-9]
    noise = FrequencyNoise(ProcessNoise(NoiseDensity(0.,ACCEL_UNIT),NoiseDensity(0.,GYRO_UNIT),
                             NoiseDensity(0.,ACCEL_BIAS_UNIT),NoiseDensity(0.,GYRO_BIAS_UNIT)),
                           0.,0.,"1/sqrt(s)","1/s/sqrt(s)")
    result = {}
    for scenario in OBS:
        path = stationary if scenario=="stationary" else moving
        state = OscillatorState.from_navigation(
            NominalState(path.position[0],path.velocity[0],quaternion(path.rotation[0])),0.,0.)
        t0_to_now = np.eye(17)
        h_history, transitions, covariances = [],[],[]
        extra = n if scenario=="constants" else 2*n if scenario=="trends" else 0
        for i,t in enumerate(path.times[1:],1):
            pred = predict_with_covariance(state,np.eye(17),ImuSample(path.accel_averaged[i-1],path.gyro_averaged[i-1]),
                                           p.dt_s,noise,max_step_s=p.dt_s)
            state = pred.state
            t0_to_now = pred.phi @ t0_to_now
            if not np.isclose(t,round(t)) or (scenario=="intermittent" and round(t)%3):
                continue
            k = round(t)
            visible = np.flatnonzero(path.rf_visible[k])
            if scenario=="single":
                visible = visible[visible==np.flatnonzero(path.rf_visible[0])[0]]
            if not len(visible):
                continue
            keys = [str(j) for j in range(n)]
            sats = [SatelliteState(str(geometry["norad_ids"][j]),"synthetic",geometry["position_m"][k,j],
                     geometry["velocity_mps"][k,j],p.synthetic_carrier_hz,0.,keys[j],t,
                     "archived November geometry, synthetic frequency") for j in visible]
            model = DopplerModel(sats,timestamp_s=t,lever_arm_b_m=np.zeros(3))
            h = model.predict(state).jacobian
            ht = model.transmitter_jacobian(keys)
            if extra:
                h = np.column_stack((h,ht)) if extra==n else np.column_stack((h,ht,t*ht))
            phi = np.eye(17+extra)
            phi[:17,:17] = t0_to_now
            h_history.append(h)
            transitions.append(phi)
            covariances.append(np.eye(len(h)))
        scales = np.r_[nav_scales,np.full(extra,1e-7)]
        if scenario=="trends":
            scales[-n:] = 1e-9
        normal = analyze(h_history,transitions,covariances,scales,relative_tolerance=1e-7)
        alt_scales = scales.copy()
        alt_scales[[0,1,2,15,16]] *= [.1,.1,.1,10,10]
        alt = analyze(h_history,transitions,covariances,alt_scales,relative_tolerance=1e-7)
        gauge = {}
        if extra:
            common = np.zeros(len(scales))
            common[15] = 1.
            common[17:17+n] = 1.
            gauge["constant_max_abs_hz_per_ppb"] = np.max(np.abs(normal.matrix@(common/scales)))*1e-9
        if scenario=="trends":
            common[:] = 0
            common[16] = 1.
            common[17+n:] = 1.
            gauge["drift_max_abs_hz_per_ppb_per_s"] = np.max(np.abs(normal.matrix@(common/scales)))*1e-9
        result[scenario] = dict(dimension=len(scales), rows=len(normal.matrix), scales=scales,
            alternative_scales=alt_scales, singular_values=normal.singular_values,
            alternative_singular_values=alt.singular_values, nullspace_scaled=normal.nullspace,
            ranks={str(tol):int(np.sum(normal.singular_values>normal.singular_values[0]*tol)) for tol in (1e-5,1e-7,1e-9)},
            alternative_rank_at_1e_7=alt.rank,
            retained_condition_number=normal.singular_values[0]/normal.singular_values[normal.rank-1],
            full_column_condition_number=(normal.singular_values[0]/normal.singular_values[-1]
                                          if normal.rank==len(scales) else None),
            gauges=gauge)
    return result


def plots(out, trials, summary, obs):
    fig, axes = plt.subplots(2,3,figsize=(13,8),layout="constrained")
    for ax, scenario in zip(axes.flat,[s for s in summary if "cases" in summary[s]]):
        data = [r for r in trials if r["scenario"]==scenario and "failure" not in r]
        ax.boxplot([[r["cases"][k]["position_error_m"] for r in data] for k in "ABCD"],tick_labels=list("ABCD"))
        ax.set(title=scenario.replace("_"," "),ylabel="Final position error (m)")
    fig.suptitle("Synthetic 15-state position error distributions")
    fig.savefig(out/"inertial_distributions.png",dpi=140)
    plt.close(fig)
    fig, axes = plt.subplots(1,2,figsize=(13,5),layout="constrained")
    labels, values, bounds = [],[],[]
    for key,r in summary.items():
        for mode,table in r.get("cases",{"RF":r}).items():
            labels.append(key.replace("_"," ")+" "+mode)
            values.append(table["normalized_mean_nees"])
            bounds.append(table["normalized_nees_bootstrap_ci"])
    axes[0].scatter(range(len(values)),values,s=14)
    for i,(lo,hi) in enumerate(bounds):
        axes[0].vlines(i,lo,hi)
    axes[0].set(yscale="log",ylabel="Mean NEES / state DOF",xticks=range(len(values)),xticklabels=labels)
    axes[0].tick_params(axis="x",rotation=90,labelsize=7)
    axes[0].axhline(1,color="gray",ls=":")
    for i,key in enumerate(RF):
        r = summary[key]
        axes[1].scatter(i,r["pooled_nis_per_dof"])
        axes[1].vlines(i,*r["clustered_nis_ci"])
        axes[1].scatter(i,r["first_available_nis_per_dof"],marker="x",color="black")
    axes[1].set(yscale="log",ylabel="Doppler NIS / measurement DOF",xticks=range(len(RF)),
                xticklabels=[k.replace("_"," ") for k in RF])
    axes[1].tick_params(axis="x",rotation=25)
    axes[1].axhline(1,color="gray",ls=":")
    axes[1].set_title("Crosses show first available epoch")
    fig.savefig(out/"consistency.png",dpi=140)
    plt.close(fig)
    fig,axes = plt.subplots(1,3,figsize=(13,5),layout="constrained")
    for j,key in enumerate(RF):
        rows = [r for r in trials if r["scenario"]==key and "failure" not in r]
        for i,ax in enumerate(axes[:2]):
            ax.scatter(np.full(len(rows),j)+np.linspace(-.12,.12,len(rows)),
                       [r["stats"]["error"][15+i]*1e9 for r in rows],s=7,alpha=.4)
        axes[2].bar(j,summary[key]["rejection_fraction"])
    for ax,label in zip(axes,["Final offset error (ppb)","Final drift error (ppb/s)","Doppler rejection fraction"]):
        ax.set(ylabel=label,xticks=range(len(RF)),xticklabels=[k.replace("_"," ") for k in RF])
        ax.tick_params(axis="x",rotation=35)
    fig.savefig(out/"oscillator_sensitivity.png",dpi=140)
    plt.close(fig)
    fig,ax = plt.subplots(figsize=(10,6),layout="constrained")
    for key,r in obs.items():
        s=r["singular_values"]
        ax.semilogy(np.arange(1,len(s)+1),np.maximum(s/s[0],1e-18),"o-",ms=3,
                    label=f'{key} ({r["ranks"]["1e-07"]}/{r["dimension"]})')
    ax.axhline(1e-7,color="black",ls=":")
    ax.set(xlabel="Singular index",ylabel="Singular value / largest",title="Accumulated production Doppler Jacobians")
    ax.legend()
    fig.savefig(out/"observability.png",dpi=140)
    plt.close(fig)


def read_set(folder):
    manifest = json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    trials = [json.loads(s) for s in (folder/"trials.jsonl").read_text(encoding="utf-8").splitlines()]
    return manifest,trials


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path,help="Directory containing holdout and development subdirectories")
    args = parser.parse_args()
    manifest,trials=read_set(args.output/"holdout")
    dev,dev_trials=read_set(args.output/"development")
    if manifest["development"] or not dev["development"] or {r["seed"] for r in trials}&{r["seed"] for r in dev_trials}:
        raise ValueError("Development and holdout streams must be distinct")
    context,_=build_context(ROOT,manifest["dt_s"])
    obs=observability(context)
    summary=aggregate(manifest,trials)
    plots(args.output,trials,summary,obs)
    payload=dict(schema_version=1, holdout_manifest=manifest, development_manifest=dev,
                 holdout_realizations=len(trials),development_realizations=len(dev_trials),
                 holdout_scenarios=summary,development_scenarios=aggregate(dev,dev_trials),observability=obs,
                 holdout_trials_sha256=digest(args.output/"holdout/trials.jsonl"),
                 development_trials_sha256=digest(args.output/"development/trials.jsonl"),
                 real_navigation_validated=False)
    with (args.output/"results.json").open("x",encoding="utf-8") as file:
        json.dump(payload,file,default=encode,allow_nan=False,indent=2)


if __name__=="__main__":
    main()
