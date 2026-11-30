"""Summaries and figures for the bounded failure-isolation suite."""
import json
from pathlib import Path
import sys
import numpy as np
from scipy.stats import chi2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from isolate_family1_failures import encode, CASES
from summarize_family1_monte_carlo import bootstrap_ratio, wilson

def summarize(folder):
    trials=[json.loads(s) for s in (folder/"completed_experiments/inertial_trials.jsonl").read_text().splitlines()]
    rf=[json.loads(s) for s in (folder/"completed_experiments/rf_trials.jsonl").read_text().splitlines()]
    summaries={}
    for dt in (1.,.5,.25):
        summaries[str(dt)]={}
        for case in CASES:
            attempted=[r for r in trials if r["case"]==case and r["dt_s"]==dt]
            group=[r for r in attempted if "failure" not in r]
            if not group:
                summaries[str(dt)][case]=dict(trials=0,failures=[r["failure"] for r in attempted],history=[])
                continue
            rows=[]
            for k,time in enumerate(range(5,121,5)):
                samples=[r["history"][k] for r in group]
                errors=np.array([r["error"] for r in samples])
                cov=np.mean([r["covariance"] for r in samples],axis=0)
                scores=np.array([r["nees"] for r in samples])
                dof=np.array([r["dof"] for r in samples])
                cover=sum(r["nees"]<=chi2.ppf(.95,r["dof"]) for r in samples if r["dof"])
                rows.append(dict(time_s=time,rmse_position_m=np.sqrt(np.mean(np.sum(errors[:,:3]**2,axis=1))),
                    rmse_velocity_mps=np.sqrt(np.mean(np.sum(errors[:,3:6]**2,axis=1))),
                    rmse_attitude_deg=np.rad2deg(np.sqrt(np.mean(np.sum(errors[:,6:9]**2,axis=1)))),
                    empirical_covariance=np.cov(errors,rowvar=False),mean_predicted_covariance=cov,
                    mean_error=errors.mean(0),support_ranks=sorted(set(dof.tolist())),
                    normalized_nees=scores.sum()/dof.sum() if dof.sum() else None,
                    nees_cluster_ci=bootstrap_ratio(scores,dof) if dof.sum() else None,
                    ideal_normalized_nees_band=chi2.ppf([.025,.975],dof.sum())/dof.sum() if dof.sum() else None,
                    support_95_coverage=cover/len(samples) if dof.sum() else None,
                    max_unmodeled_null_error=max(r["null_error_scaled"] for r in samples)))
            summaries[str(dt)][case]=dict(trials=len(group),failures=[r["failure"] for r in attempted if "failure" in r],history=rows)
    rfsummary={}
    for strategy in ("narrow","broad","first_acquisition"):
        group=[r for r in rf if r["strategy"]==strategy]
        rfsummary[strategy]=dict(trials=len(group),failed=sum(r["failure"] is not None for r in group),
            accepted=sum(r["accepted"] for r in group),attempted=sum(r["attempted"] for r in group),
            zero_acceptance_trials=sum(r["accepted"]==0 for r in group),
            offset_rmse_ppb=np.sqrt(np.mean([r["last_offset_error_ppb"]**2 for r in group])),
            drift_rmse_ppb_s=np.sqrt(np.mean([r["last_drift_error_ppb_s"]**2 for r in group])),
            first_nis_mean=np.mean([r["first"]["nis"] for r in group]),
            
            first_dof=sorted(set(r["first"]["dof"] for r in group)),
            first_threshold=group[0]["first"]["threshold"] if "threshold" in group[0]["first"] else group[0]["first"].get("gate_threshold"),
            final_nees_17=np.mean([r["final_nees_17"] for r in group]))
    fig,axes=plt.subplots(1,3,figsize=(14,5),layout="constrained")
    for case,group in summaries["1.0"].items():
        if case.startswith("combined"):continue
        h=group["history"]
        if not h:continue
        for ax,key,unit in zip(axes,("rmse_attitude_deg","rmse_velocity_mps","rmse_position_m"),("Attitude RMSE (deg)","Velocity RMSE (m/s)","Position RMSE (m)")):
            ax.semilogy([r["time_s"] for r in h],np.maximum([r[key] for r in h],1e-8),label=case)
            ax.set(xlabel="Synthetic time (s)",ylabel=unit)
    axes[0].legend(fontsize=8)
    fig.savefig(folder/"inertial_error_sources.png",dpi=140);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout="constrained")
    for case in ("combined_old_prior","combined_matched_prior","combined_no_transfer","combined_small_attitude"):
        h=summaries["1.0"][case]["history"]
        axes[0].plot([r["time_s"] for r in h],[r["normalized_nees"] for r in h],label=case)
        axes[1].plot([r["time_s"] for r in h],[r["support_95_coverage"] for r in h],label=case)
    axes[0].set(yscale="log",ylabel="NEES / supported DOF",xlabel="Time (s)")
    axes[1].set(ylabel="95% supported-subspace coverage",xlabel="Time (s)")
    axes[0].axhline(1,color="gray",ls=":");axes[1].axhline(.95,color="gray",ls=":")
    axes[0].legend(fontsize=8)
    fig.savefig(folder/"covariance_consistency.png",dpi=140);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,5),layout="constrained")
    for case in ("ideal","gyro_noise","transfer_mismatch","combined_old_prior"):
        ax.plot([1.,.5,.25],[summaries[str(dt)][case]["history"][-1]["rmse_position_m"] if summaries[str(dt)][case]["history"] else np.nan for dt in (1.,.5,.25)],"o-",label=case)
    ax.set(xscale="log",yscale="log",xlabel="IMU hold/integration step (s)",ylabel="120 s position RMSE (m)")
    ax.legend()
    fig.savefig(folder/"time_step_sensitivity.png",dpi=140);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout="constrained")
    for strategy in rfsummary:
        g=[r for r in rf if r["strategy"]==strategy]
        for ax,key in zip(axes,("nis","accepted")):
            if key=="nis":
                ax.plot([r["time_s"] for r in g[0]["innovations"]],[r["nis"]/r["dof"] for r in g[0]["innovations"]],label=strategy)
            else:ax.bar(strategy,rfsummary[strategy]["accepted"]/rfsummary[strategy]["attempted"])
    axes[0].set(yscale="log",xlabel="Time (s)",ylabel="Example holdout NIS / DOF")
    axes[1].set(ylabel="Doppler acceptance fraction")
    axes[0].legend()
    fig.savefig(folder/"oscillator_gating.png",dpi=140);plt.close(fig)
    warnings={}
    for r in trials:
        for name,count in r["warning_counts"].items():warnings[name]=warnings.get(name,0)+count
    narrow={r["seed"]:r for r in rf if r["strategy"]=="narrow"}
    buffered=[]
    for trial in rf:
        if trial["strategy"]!="first_acquisition":
            continue
        seed=trial["seed"]
        prior=narrow[seed]
        triggered=len(prior["innovations"])>=3 and all(not row["accepted"] for row in prior["innovations"][:3])
        selected=trial if triggered else prior
        buffered.append(dict(seed=seed,triggered=triggered,replay_from_start=triggered,
                             accepted=selected["accepted"],attempted=selected["attempted"],
                             last_offset_error_ppb=selected["last_offset_error_ppb"]))
    old=Path(__file__).resolve().parents[1]/"docs/family1_monte_carlo"
    seeds={}
    for label in ("development","holdout"):
        seeds[label]={json.loads(line)["seed"] for line in (old/label/"trials.jsonl").read_text().splitlines()}
    audit=dict(old_seed_intersection=sorted(seeds["development"]&seeds["holdout"]),
               inertial_initial_attitude_sign="estimate = truth Exp(e); true local error = -e",
               old_combined_bias_sd_radps=.0009,old_assumed_bias_sd_radps=.0003,
               white_noise_convention="density divided by sqrt(held interval); independent Gaussian draws",
               estimator_initial_bias="random initial estimate about true bias in RF; true bias remains shared in measurements",
               central_chi_square_limit="Requires centered Gaussian initial error and correctly specified dynamic/measurement covariance",
               trajectory_mesh_limit="Changing dt changes held-input approximation AND sampled white-noise path. Fine ensembles have fewer independent draws.")
    mesh_trials=[json.loads(line) for line in (folder/"matched_mesh/inertial_trials.jsonl").read_text().splitlines()]
    mesh={}
    for case in ("ideal","transfer_mismatch","combined_old_prior","combined_matched_prior"):
        mesh[case]={}
        for dt in (1.,.5,.25):
            rows=[r for r in mesh_trials if r["case"]==case and r["dt_s"]==dt and "failure" not in r]
            last=[r["history"][-1] for r in rows]
            errors=np.array([r["error"] for r in last])
            mesh[case][str(dt)]=dict(trials=len(rows),seeds=[r["seed"] for r in rows],
                final_position_rmse_m=np.sqrt(np.mean(np.sum(errors[:,:3]**2,axis=1))),
                final_nees_per_dof=sum(r["nees"] for r in last)/sum(r["dof"] for r in last) if sum(r["dof"] for r in last) else None)
    fig,axes=plt.subplots(1,2,figsize=(12,5),layout="constrained")
    for case,values in mesh.items():
        axes[0].plot([1.,.5,.25],[values[str(dt)]["final_position_rmse_m"] for dt in (1.,.5,.25)],"o-",label=case)
        if case!="ideal":
            axes[1].plot([1.,.5,.25],[values[str(dt)]["final_nees_per_dof"] for dt in (1.,.5,.25)],"o-",label=case)
    for ax in axes:
        ax.set(xscale="log",yscale="log",xlabel="Held input / integration step (s)")
        ax.legend(fontsize=8)
    axes[0].set(ylabel="120 s position RMSE (m)")
    axes[1].set(ylabel="NEES / supported DOF")
    fig.savefig(folder/"matched_time_step.png",dpi=140);plt.close(fig)
    payload=dict(matched_mesh=mesh,audit=audit,buffered_retry=buffered,inertial=summaries,oscillator=rfsummary,gating=json.loads((folder/"completed_experiments/gating.json").read_text()),
        warning_counts=warnings,worst_warning_eigenvalue=min(r["worst_warning_eigenvalue"] for r in trials),
        maximum_quaternion_error=max(row["quaternion_norm_error"] for r in trials for row in r["history"]),
        maximum_symmetry_error=max(row["symmetry_error"] for r in trials for row in r["history"]),
        inertial_worlds=len(trials),rf_worlds=len(rf))
    (folder/"results.json").write_text(json.dumps(payload,default=encode,indent=2,allow_nan=False),encoding="utf-8")

if __name__=="__main__":summarize(Path(sys.argv[1]))




