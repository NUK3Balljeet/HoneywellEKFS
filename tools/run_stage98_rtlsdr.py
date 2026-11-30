"""Read-only IQ/metadata audit and exact Stage9.7 correction-admissibility replay."""
import argparse
import hashlib
import re
from zipfile import ZipFile
from stage97_common import *
from run_stage97_static import geometry

FIVE_ARCHIVE=ROOT/'Honeywell 2026 Fall -20261115T004107Z-1-003.zip'
FIVE_MEMBER='Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq'
EXPECTED={'five_minute':'d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1',
          'ten_minute':'48ff29015620003be79ddeab95d328bec38853bbff1a7c4bfcd6d95f4e85e6ae'}

def scan_iq(stream,fs=FS,block_bytes=2*1024*1024):
    if block_bytes%2:raise ValueError('complex samples require even block size')
    rows=[];h=hashlib.sha256();offset=0;last=None;prev=None;hist=np.zeros(256,dtype=np.int64)
    while raw:=stream.read(block_bytes):
        h.update(raw)
        if len(raw)%2:raise ValueError('unpaired final IQ byte')
        a=np.frombuffer(raw,dtype=np.uint8).reshape(-1,2);v=a.astype(float)-127.5
        counts=np.bincount(a.ravel(),minlength=256);hist+=counts;bh=hashlib.sha256(raw).hexdigest()
        rows.append(dict(start_complex_sample=offset//2,complex_samples=len(a),relative_s=offset/(2*fs),
            I_mean=float(v[:,0].mean()),Q_mean=float(v[:,1].mean()),power_counts2=float(np.mean(np.sum(v*v,axis=1))),
            rail_component_fraction=float((counts[0]+counts[255])/a.size),
            constant_complex_block=bool(np.all(a==a[0])),identical_to_previous_block=bool(prev==bh),
            block_boundary_jump_counts=None if last is None else float(np.linalg.norm(a[0].astype(float)-last)),
            within_block_jump_RMS_counts=float(np.sqrt(np.mean(np.sum(np.diff(v,axis=0)**2,axis=1)))) if len(a)>1 else None))
        offset+=len(raw);last=a[-1].astype(float);prev=bh
    if not offset:raise ValueError('empty IQ stream')
    return rows,dict(bytes=offset,complex_samples=offset//2,nominal_duration_s=offset/(2*fs),sha256=h.hexdigest(),
        constant_blocks=sum(r['constant_complex_block'] for r in rows),repeated_adjacent_blocks=sum(r['identical_to_previous_block'] for r in rows),
        rail_component_fraction=float((hist[0]+hist[255])/offset),histogram=hist.tolist(),
        sample_loss_count=None,continuity_verified=False,interpretation='Block integrity indicators cannot identify arbitrary missing samples from noise IQ without counters/markers')

def software_inventory(out):
    pattern=re.compile(r'\b(rtl_sdr|rtl_test|rtlsdr|osmosdr)\b|1625800000|2\.4e6',re.I);hits=[];configs=[];checked=0
    suffixes={'.py','.grc','.bat','.ps1','.sh','.txt','.md','.sigmf-meta','.meta','.yaml','.yml'}
    for zpath in sorted(ROOT.glob('*.zip')):
        with ZipFile(zpath) as z:
            for info in z.infolist():
                if info.file_size>2000000 or Path(info.filename).suffix.lower() not in suffixes:continue
                checked+=1;raw=z.read(info);lines=raw.decode('utf-8','replace').splitlines();match=[dict(line=i+1,text=v[:500]) for i,v in enumerate(lines) if pattern.search(v)]
                if Path(info.filename).suffix.lower() in {'.grc','.sigmf-meta','.meta'}:configs.append(dict(archive=zpath.name,member=info.filename))
                if match:hits.append(dict(archive=zpath.name,member=info.filename,sha256=hashlib.sha256(raw).hexdigest(),matches=match[:20]))
    save(out/'archive_software_search.json',dict(archives_checked=[p.name for p in sorted(ROOT.glob('*.zip'))],small_text_members_checked=checked,hits=hits,capture_configuration_sidecars=configs,
        October_capture_software_version=None,October_driver_ppm=None,October_buffer_settings=None,hardware_model='RTL-SDR Blog V3, user confirmed',serial_or_unit_calibration=None))

def step_diagnostics(out):
    with (ROOT/'docs/stage97_timing/coordinate_timing_residuals.csv').open() as f:rr=list(csv.DictReader(f))
    result={}
    for session in SOURCES:
        r=[v for v in rr if v['session']==session];t=np.array([float(v['relative_s']) for v in r]);y=np.array([float(v['local_coordinate_timing_residual_s']) for v in r]);tr=np.array([v['split']=='train' for v in r]);candidates=[]
        for kind in ['constant','linear','single_step']:
            breaks=[None] if kind!='single_step' else [(a+b)/2 for a,b in zip(t[tr][3:-4],t[tr][4:-3])]
            for boundary in breaks:
                a=np.ones((len(t),1))
                if kind=='linear':a=np.column_stack((a,t-t[tr].mean()))
                if kind=='single_step':a=np.column_stack((a,(t>boundary).astype(float)))
                coef=np.linalg.lstsq(a[tr],y[tr],rcond=None)[0];e=y-a@coef;k=a.shape[1]+int(kind=='single_step')
                candidates.append(dict(model=kind,step_nominal_s=boundary,coefficients=coef.tolist(),train_RMS_s=float(np.sqrt(np.mean(e[tr]**2))),heldout_RMS_s=float(np.sqrt(np.mean(e[~tr]**2))),**complexity(float(e[tr]@e[tr]),int(sum(tr)),k)))
        result[session]=dict(candidates=candidates,selection=min(candidates,key=lambda x:x['BIC']),actual_sample_loss_inferred=False,
            warning='Projected coordinate residual, not independent clock measurement; step location is a training-only diagnostic')
    save(out/'coordinate_clock_step_diagnostics.json',result)

def run(out):
    out.mkdir(parents=True,exist_ok=False);software_inventory(out);summaries={};blocks={}
    with ZipFile(FIVE_ARCHIVE) as z:
        with z.open(FIVE_MEMBER) as f:blocks['five_minute'],summaries['five_minute']=scan_iq(f)
    print('five-minute IQ scanned',flush=True)
    with (ROOT/'capture_ira_10min-002.iq').open('rb') as f:blocks['ten_minute'],summaries['ten_minute']=scan_iq(f)
    print('ten-minute IQ scanned',flush=True)
    for s,x in summaries.items():
        if x['sha256']!=EXPECTED[s]:raise ValueError('original IQ hash mismatch: '+s)
        table(out/(s+'_IQ_blocks.csv'),blocks[s])
    save(out/'IQ_integrity.json',summaries);step_diagnostics(out)
    blind=json.loads((ROOT/'docs/stage97_static_release/blind_results.json').read_text());frozen=digest(ROOT/'docs/stage97_static_release/blind_results.json');comparisons=[];obs={};scenarios=[]
    for session,b in blind.items():
        rows,t,rf,tr=data(session);m=model(session,rows);obs[session]={}
        # No independent calibration exists: identity is the only admitted correction.
        for mode,r in b['models'].items():
            f=FrequencyFit(m,t,rf-F0,tr,mode=mode);p=parameters(r);pred=m.predict(t,p,exact=True)[0];total,_,_=f.linear_fit(pred);e=rf-F0-total
            train=float(np.sqrt(np.mean(e[tr]**2)));held=float(np.sqrt(np.mean(e[~tr]**2)))
            comparisons.append(dict(session=session,model=mode,uncorrected_train_RMS_hz=train,corrected_train_RMS_hz=train,
                uncorrected_heldout_RMS_hz=held,corrected_heldout_RMS_hz=held,correction='identity: no independent calibration',position_reoptimized=False))
            obs[session][mode]=geometry(f,r,t,rf)
        r=b['primary'];initial=parameters(r)
        for ppm in [-2,-1,-.5,.5,1,2]:
            # Shared-reference hypothesis only: LO and ADC both scale.
            tp,if_only=correct_sample_clock(t,rf,ppm);full=if_only+TUNER*ppm*1e-6
            f=FrequencyFit(m,tp,full-F0,tr,mode=r['model']);trial=f.solve(initial);exact_check(f,trial)
            trial.update(scenario='hypothetical_shared_TC XO'.replace(' ',''),assumed_ppm=ppm,independent_calibration=False,initialization='Local sensitivity at frozen blind candidate; not global search')
            scenarios.append(dict(session=session,**trial))
    table(out/'correction_comparison.csv',comparisons);save(out/'recomputed_observability.json',obs);table_union(out/'shared_clock_sensitivity.csv',scenarios)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(12,7),layout='constrained')
    for i,s in enumerate(SOURCES):
        rr=blocks[s];axes[i,0].plot([r['relative_s'] for r in rr],[r['power_counts2'] for r in rr]);axes[i,0].set(title=s+' raw IQ blocks',xlabel='Nominal seconds',ylabel='Mean I²+Q² ADC counts²')
        r=[v for v in scenarios if v['session']==s];axes[i,1].plot([v['assumed_ppm'] for v in r],[v['exact_heldout_rms_hz'] for v in r],'o-');axes[i,1].set(title='Unverified common TCXO hypothesis',xlabel='Assumed physical ppm',ylabel='Heldout RMS Hz')
    fig.savefig(out/'IQ_and_clock_sensitivity.png',dpi=150);plt.close(fig)
    old=json.loads((ROOT/'docs/stage95_release/summary.json').read_text())['input_and_navigation_module_sha256'];bad=[]
    for name,h in old.items():
        p=Path(name);p=p if p.is_absolute() else ROOT/p
        if not p.exists() or digest(p)!=h:bad.append(name)
    assert not bad and digest(ROOT/'docs/stage97_static_release/blind_results.json')==frozen
    save(out/'summary.json',dict(assessment='500M_NOT_DEMONSTRATED',hardware='RTL-SDR Blog V3, user confirmed',independent_calibration_available=False,
        admitted_frequency_corrections=0,admitted_UTC_corrections=0,production_admitted=0,blind_results_sha256=frozen,original_preservation_checks=len(old),preservation_mismatches=bad,
        primary_global_reoptimization='NOT_RUN: no independently justified input correction; exact unchanged fits replayed and geometry recalculated',
        source_sha256={str(p.relative_to(ROOT)):digest(p) for p in [Path(__file__),ROOT/'tools/rtlsdr_v3_calibration.py']},IQ_hashes_verified=True))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
