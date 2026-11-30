"""Receiver-free timing/nominal-sample-clock analysis using on-air SV headers."""
import argparse
import csv
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from stage97_common import *
from scipy.optimize import least_squares


def timing_prediction(m,rr,p,duration):
    # ppm is Fs_actual/Fs_nom-1; q is extra timing curvature at recording end.
    t=np.array([r['relative_s'] for r in rr]);times=t/(1+p[1]*1e-6)+p[0]+p[2]*(t/duration)**2
    out=np.array([m.pos[r['internal_id']](tt) for r,tt in zip(rr,times)])
    return out


def run(args):
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    coords=[json.loads(s) for s in (ROOT/'docs/stage96_identity_release/coordinate_records.jsonl').read_text().splitlines()]
    timing={};epoch_rows=[]
    for session in SOURCES:
        rows,t,rf,train=data(session);m=model(session,rows);duration=300 if session=='five_minute' else 600
        rr=sorted([r for r in coords if r['session']==session and r['raw_header_BCH_and_parity_valid'] and r['diagnostic_position_type']=='spacecraft_candidate'],key=lambda r:r['relative_s'])
        tr=np.array([r['relative_s']<=max(t[train]) for r in rr]);xyz=np.array([[r['ecef_'+a+'_km']*1000 for a in 'xyz'] for r in rr])
        models=[];initial=42.4 if session=='five_minute' else 6.2
        for kind,active in [('constant_shift',[0]),('affine_sample_clock',[0,1]),('quadratic_timing_diagnostic',[0,1,2])]:
            def unpack(z):
                p=np.zeros(3);p[active]=z;return p
            def residual(z):return ((timing_prediction(m,rr,unpack(z),duration)-xyz)[tr]/1000).ravel()
            lo=np.array([-60,-5000,-2]);hi=np.array([60,5000,2])
            fit=least_squares(residual,np.array([initial,0,0])[active],bounds=(lo[active],hi[active]),
                x_scale=np.array([30,1000,1])[active],diff_step=1e-4,ftol=1e-11,xtol=1e-11,gtol=1e-9)
            p=unpack(fit.x);pred=timing_prediction(m,rr,p,duration);error=np.linalg.norm(pred-xyz,axis=1)/1000
            record=dict(model=kind,shift_s=float(p[0]),conditional_sample_rate_error_ppm=float(p[1]),end_curvature_s=float(p[2]),
                training_headers=int(sum(tr)),heldout_headers=int(sum(~tr)),train_3D_RMS_km=float(np.sqrt(np.mean(error[tr]**2))),
                heldout_3D_RMS_km=float(np.sqrt(np.mean(error[~tr]**2))),
                timing_and_sample_rate_independently_verified=False,actual_sample_rate_hz=None,
                **complexity(float(np.sum((pred[tr]-xyz[tr])**2)),int(3*sum(tr)),len(active)))
            models.append(record)
            if kind=='constant_shift':
                for r,pp,xx,valid in zip(rr,pred,xyz,tr):
                    v=m.vel[r['internal_id']](r['relative_s']+p[0]);dt=float((xx-pp)@v/(v@v))
                    epoch_rows.append(dict(session=session,internal_id=r['internal_id'],relative_s=r['relative_s'],
                        split='train' if valid else 'heldout',local_coordinate_timing_residual_s=dt,
                        inferred_local_shift_s=float(p[0]+dt),coordinate_difference_km=float(np.linalg.norm(xx-pp)/1000)))
        timing[session]=dict(models=models,nominal_sample_rate_hz=FS,actual_sample_rate_hz=None,
            nominal_sample_time_reconstruction_max_error_s=float(max(abs(t-np.array([r['relative_time_hypothesis_s'] for r in rows])))),
            packet_absolute_UTC=False,SDR_temperature_record=None,
            sample_clock_scenarios=[dict(actual_rate_error_ppm=q,end_elapsed_time_error_s=float(duration/(1+q*1e-6)-duration),
                maximum_nominal_IF_frequency_correction_hz=float(max(abs(q*1e-6*(rf-TUNER))))) for q in [-100,-10,-1,1,10,100]])
    table(out/'coordinate_timing_residuals.csv',epoch_rows);save(out/'timing_models.json',timing)
    # Inventory names, timestamps and original note text without treating receiver
    # coordinates or file/export timestamps as a timing measurement.
    audit=ROOT/'docs/stage96/archive_audit'
    with (audit/'archive_member_metadata.csv').open(newline='') as f:inventory=list(csv.DictReader(f))
    sidecars=[r for r in inventory if Path(r['member']).suffix.lower() in ('.sigmf-meta','.grc','.meta','.yaml','.yml')]
    metadata=dict(capture_timing_sidecars_found=sidecars,independent_UTC_anchor_found=False,
        nominal_Fs_documented_hz=FS,Fs_measured_hz=None,
        five_minute_start_note='2026-10-30 about18:59 America/Chicago ->23:59UTC, minute precision',
        ten_minute_start_note='2026-10-30 about19:41 America/Chicago ->2026-10-31 00:41UTC',
        analyst_chosen_ten_minute_UTC='2026-10-31T00:41:06.203Z; note says I used this time to get results',
        timestamps_not_used_as_acquisition=['filesystem creation/modification','ZIP export timestamp','PDF creation time','orbit-fitted shift','decoder-generated u-recording token'],
        current_SDR_identity_or_reference_configuration_not_bound=True,temperature_log_not_found=True)
    save(out/'capture_metadata_evidence.json',metadata)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(11,8),layout='constrained')
    for ax,session in zip(axes,SOURCES):
        for sid in sorted({r['internal_id'] for r in epoch_rows if r['session']==session}):
            rr=[r for r in epoch_rows if r['session']==session and r['internal_id']==sid]
            ax.scatter([r['relative_s'] for r in rr],[r['local_coordinate_timing_residual_s'] for r in rr],s=18,label='ID '+str(sid))
        ax.set(title=session+' — spacecraft-position timing residual, not hardware clock error',xlabel='Nominal sample seconds',ylabel='Along-track equivalent seconds');ax.legend();ax.grid(alpha=.2)
    fig.savefig(out/'timing_residuals.png',dpi=150);plt.close(fig)
    save(out/'summary.json',dict(status='completed',actual_sample_rate_hz=None,independent_UTC=False,
        source_coordinate_sha256=digest(ROOT/'docs/stage96_identity_release/coordinate_records.jsonl'),script_sha256=digest(Path(__file__))))
    print(json.dumps(timing,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args())
