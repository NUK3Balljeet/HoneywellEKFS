"""Build unfilled operator templates, plots and final preservation manifest."""
import argparse
from stage97_common import *

def run(out):
    if not out.is_dir():raise ValueError('completed Stage9.8 result directory required')
    save(out/'tone_windows_TEMPLATE.json',dict(nominal_fs_hz=2400000,center_hz=1625800000,window_samples=240000,
        start_complex_samples=[i*2400000 for i in range(0,1800,60)],reference_rf_hz=[1625400000,1626200000],search_hz=10000,
        warning='Proposed future CW windows and nominal frequencies, not measured data; adjust to actual reference and file duration'))
    save(out/'reference_manifest_TEMPLATE.json',dict(independent_reference=False,reference_evidence='',capture_sha256=None,
        center_hz=1625800000,nominal_fs_hz=2400000,driver_ppm_setting=0,sample_continuity_verified=False,
        warning='UNFILLED TEMPLATE: do not declare evidence without independent measurements'))
    save(out/'marker_anchors_TEMPLATE.json',dict(sample_indices=[],elapsed_reference_s=[],sigma_s=[],nominal_fs_hz=2400000,absolute_UTC_origin=None,
        warning='Supply decoded independent marker epochs, calibrated latency and uncertainty; never use USB delivery times'))
    (out/'reference_observations_TEMPLATE.csv').write_text('relative_s,nominal_if_hz,reference_rf_hz,sigma_hz,split\n',encoding='utf-8')
    integrity=json.loads((out/'IQ_integrity.json').read_text());amplitude={}
    for session,r in integrity.items():
        h=np.asarray(r['histogram']);n=int(h.sum());cdf=np.cumsum(h)/n;bins=np.arange(256)
        amplitude[session]=dict(component_count=n,component_RMS_about_127_5_counts=float(np.sqrt(np.sum(h*(bins-127.5)**2)/n)),
            fraction_at_127_or_128=float(np.sum(h[127:129])/n),fraction_126_through_129=float(np.sum(h[126:130])/n),
            minimum_component_code=int(np.flatnonzero(h)[0]),maximum_component_code=int(np.flatnonzero(h)[-1]),
            interpretation='Stored cu8 code distribution only; ADC gain vs software scaling cannot be separated without capture chain evidence')
    save(out/'stored_amplitude_statistics.json',amplitude)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    with (ROOT/'docs/stage97_timing/coordinate_timing_residuals.csv').open() as f:timing=list(csv.DictReader(f))
    steps=json.loads((out/'coordinate_clock_step_diagnostics.json').read_text())
    fig,axes=plt.subplots(2,1,figsize=(11,7),layout='constrained')
    for ax,session in zip(axes,SOURCES):
        rr=[r for r in timing if r['session']==session];t=np.array([float(r['relative_s']) for r in rr]);train=np.array([r['split']=='train' for r in rr]);y=np.array([float(r['local_coordinate_timing_residual_s']) for r in rr])
        for sid in sorted(set(r['internal_id'] for r in rr)):
            mask=np.array([r['internal_id']==sid for r in rr]);ax.scatter(t[mask],y[mask],label='Protocol ID'+sid)
        chosen=steps[session]['selection'];c=chosen['coefficients'];p=np.full(len(t),c[0])
        if chosen['model']=='linear':p+=c[1]*(t-t[train].mean())
        if chosen['model']=='single_step':
            boundary=chosen['step_nominal_s'];ax.plot([min(t),boundary,boundary,max(t)],[c[0],c[0],c[0]+c[1],c[0]+c[1]],label='Training BIC single_step')
        else:ax.plot(t,p,label='Training BIC '+chosen['model'])
        ax.axvline((t[train][-1]+t[~train][0])/2,color='gray',linestyle='--',label='SV-header split')
        ax.set(title=session+' coordinate diagnostic, not measured clock error',xlabel='Nominal sample seconds',ylabel='Projected coordinate timing residual s');ax.legend(fontsize=8)
    fig.savefig(out/'coordinate_timing_diagnostics.png',dpi=150);plt.close(fig)
    with (out/'correction_comparison.csv').open() as f:comparison=list(csv.DictReader(f))
    fig,axes=plt.subplots(1,2,figsize=(10,4),layout='constrained')
    for ax,s in zip(axes,SOURCES):
        rr=[r for r in comparison if r['session']==s];x=np.arange(len(rr));ax.bar(x-.15,[float(r['uncorrected_heldout_RMS_hz']) for r in rr],width=.3,label='Original');ax.bar(x+.15,[float(r['corrected_heldout_RMS_hz']) for r in rr],width=.3,label='Admissible identity correction')
        ax.set_xticks(x,[r['model'] for r in rr]);ax.set(title=s,ylabel='Chronological heldout RMS Hz');ax.legend(fontsize=7)
    fig.savefig(out/'frequency_correction_comparison.png',dpi=150);plt.close(fig)
    previous=json.loads((ROOT/'docs/stage97_frequency/release_sha256.json').read_text());mismatch=[]
    for name,expected in previous.items():
        p=Path(name);p=p if p.is_absolute() else ROOT/p
        if not p.exists() or digest(p)!=expected:mismatch.append(name)
    if mismatch:raise RuntimeError('Stage9.7 preservation mismatch: '+str(mismatch))
    files=[*ROOT.glob('STAGE98_*.md'),ROOT/'tools/run_stage98_rtlsdr.py',ROOT/'tools/rtlsdr_v3_calibration.py',Path(__file__),ROOT/'tests/test_stage98_calibration.py']
    save(out/'release_manifest.json',dict(previous_stage_manifest_sha256=digest(ROOT/'docs/stage97_frequency/release_sha256.json'),previous_stage_files_verified=len(previous),previous_stage_mismatches=mismatch,
        original_preservation=json.loads((out/'summary.json').read_text()),regression_log_sha256=digest(out/'regression_tests.txt'),
        source_and_report_sha256={str(p.relative_to(ROOT)):digest(p) for p in files},
        hardware_operations=0,COM8_access=False,EKF_modified=False,physical_calibration_measurements=0))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
