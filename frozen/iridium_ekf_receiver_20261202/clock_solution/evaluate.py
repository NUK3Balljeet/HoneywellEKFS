"""Reproduce measured and synthetic tables from the three challenge recordings."""
import argparse
import copy
import json
from pathlib import Path

import numpy as np

from clock import (C, ERA, PERIOD, Run, cross_ranges, design, fit_tones, geometry, navigate,
                   groups, local_scale, paging, stable_start, wrap, xyz)

# These two constants are used by the simulator and scorekeeper only.
ROOF = np.array([44.971789,-93.220045])
KEYS = {'1125':-.276,'1129':-.180,'1130':.537}
SHIFTS = [-.6,-.3,0.,.3,.6]
INJECT = [-1.,-.6,-.3,-.1,-.05,0.,.05,.1,.3,.6,1.]


def distance(a,b):
    return float(np.linalg.norm(xyz(a)-xyz(b)))


def json_value(v):
    if isinstance(v,np.ndarray):
        return v.tolist()
    if isinstance(v,np.generic):
        return v.item()
    raise TypeError(str(type(v)))


def real(run,day):
    t,_ = run.phases()
    cut = stable_start(run)
    clockmask = t >= cut
    imask = run.it>=cut
    q = paging(run,mask=clockmask)
    pos = cross_ranges(run,q['b'],mask=imask,details=True)
    ll = pos['ll']
    pfirst = paging(run,mask=t<t.min()+4.32)
    shifts = []
    for delta in SHIFTS:
        b = paging(run,delta,mask=clockmask)['b']
        shifted,*_ = cross_ranges(run,b,shift=delta,mask=imask)
        shifts.append(dict(delta=delta,b=b,change=b-q['b'],move=distance(shifted,ll)))
    # Delete one contiguous superframe from BOTH instruments. Preserve the
    # satellites and their common orbit errors within each retained data set.
    jack = []
    for block in np.unique(((t[clockmask]-cut)//PERIOD).astype(int)):
        use = clockmask & (((t-cut)//PERIOD)!=block)
        keep = imask & (((run.it-cut)//PERIOD)!=block)
        try:
            qb = paging(run,mask=use)
            p = cross_ranges(run,qb['b'],mask=keep,details=True)
            if p['condition']>1e5:
                continue
            jack.append([qb['b'],(p['ll'][0]-ll[0])*local_scale(ll)[0],
                         (p['ll'][1]-ll[1])*local_scale(ll)[1]])
        except (ValueError,RuntimeError,np.linalg.LinAlgError):
            continue
    vals = np.array(jack)
    nepoch=len(np.unique(((t[clockmask]-cut)//PERIOD).astype(int)))
    cov = None
    if len(vals)==nepoch and nepoch>2:
        cov=(nepoch-1)**2/nepoch*np.cov(vals.T,ddof=1)
    # No truth position is passed to the fits above. Score only here.
    return dict(paging=q,startup_first_group=pfirst,cut=cut,ll=ll,
                distance_m=None if day=='1125' else distance(ll,ROOF),
                sigma_repeat=None if cov is None else np.sqrt(cov[0,0]),
                corr_repeat=None if cov is None else cov[0,1]/np.sqrt(cov[0,0]*cov[1,1]),
                jack_completed=len(vals),jack_attempted=nepoch,
                north_repeat=None if cov is None else np.sqrt(cov[1,1]),
                east_repeat=None if cov is None else np.sqrt(cov[2,2]),
                pairs=pos['pairs'],contrasts=pos['count'],sats=pos['satellites'],
                span=pos['span'],condition=pos['condition'],
                median_abs_us=np.median(abs(pos['residual']))/C*1e6,
                residual95_us=np.percentile(abs(pos['residual']),95)/C*1e6,shifts=shifts,
                key=KEYS[day])


def synthetic_data(r,seed,hz):
    """Simulate three observables. The estimator never sees these nuisance draws."""
    rng = np.random.default_rng(seed)
    out=copy.copy(r)
    x=design(r.dk,r.dt)
    y=-r.carrier/C*geometry(r.orbits,r.dt,r.dk,ROOF)[1]
    y+=x@rng.normal(0,2000,x.shape[1])+rng.normal(0,hz,len(y))
    # Independent 2-us arrival noise; IRA transmitters share a frame phase.
    ep=wrap(r.zero-ERA,.09)
    tx=r.it-wrap(ep+r.it,.09)
    out.it=tx+geometry(r.orbits,tx,r.ik,ROOF)[0]/C+rng.normal(0,2e-6,len(tx))
    # IMS has no decoded spacecraft ID. For synthetic path delays select the
    # nearest visible recorded spacecraft at each actual acquisition header.
    t,raw=r.phases()
    tx=t-raw
    ranges=np.stack([geometry(r.orbits,tx,np.full(len(tx),k),ROOF)[0]
                     for k in r.orbits])
    chosen=np.argmin(ranges,axis=0)
    delay=rng.uniform(0,.02032,len(r.orbits))[chosen]
    arrival=tx+ranges.min(axis=0)/C+delay+rng.normal(0,2e-6,len(tx))
    out.ims=[dict(row,time_s=str(tm)) for row,tm in zip(r.ims,arrival)]
    out.ims_sat=np.asarray(list(r.orbits))[chosen]
    return out,y


def synthetic(run):
    seedpos=ROOF+np.array([-5000.,0.])/local_scale(ROOF)
    r,y=synthetic_data(run,20261201,20)
    q=paging(r)
    cases=[]
    base=cross_ranges(r,q['b'],seed=seedpos)[0]
    for delta in INJECT:
        dop=fit_tones(r,y=y,shift=delta,seed=seedpos,noise=20)
        page=paging(r,delta)
        b=page['b']+PERIOD*round((dop['b']-page['b'])/PERIOD)
        p=cross_ranges(r,b,shift=delta,seed=seedpos)[0]
        off=cross_ranges(r,0.,shift=delta,seed=seedpos)[0]
        cases.append(dict(injected=delta,b=b,error=b-delta,position_m=distance(p,ROOF),
                          relative_m=distance(p,base),off_north_m=(off[0]-ROOF[0])*local_scale(ROOF)[0],
                          doppler_b=dop['b'],doppler_sigma=dop['sigma'],doppler_corr=dop['corr'],
                          doppler_pos=distance(dop['ll'],ROOF)))
    sat=42811
    f=fit_tones(r,y=y,mask=r.dk==sat,seed=seedpos,noise=20)
    single=dict(sat=sat,n=f['n'],b=f['b'],sigma=f['sigma'],corr=f['corr'],
                north_sigma_m=np.sqrt(f['cov'][0,0]),position_fix_issued=False)
    # Independent receiver/noise/slot-delay realizations, same real geometry.
    # Only the blindly estimated paging bias and position enter this covariance.
    samples=[]
    for seed in range(64):
        s,_=synthetic_data(run,110000+seed,20)
        b=paging(s)['b']
        p=cross_ranges(s,b,seed=seedpos)[0]
        samples.append([b,(p[0]-ROOF[0])*local_scale(ROOF)[0],distance(p,ROOF)])
    arr=np.array(samples)
    sens=[]
    for hz in (10,20,30):
        f=fit_tones(r,y=y,seed=seedpos,noise=hz)
        sens.append([hz,f['sigma']])
    return dict(cases=cases, single=single, phase=q, repeats=len(samples),
                mc_sigma=np.std(arr[:,0],ddof=1),mc_mean=np.mean(arr[:,0]),
                mc_rms=np.sqrt(np.mean(arr[:,0]**2)),
                mc_corr=np.corrcoef(arr[:,:2].T)[0,1],
                mc_max_clock_error=max(abs(arr[:,0])),mc_pos_p95=np.percentile(arr[:,2],95),
                gaussian_noise_sensitivity=sens)


def geometry_prefixes(run):
    out=[]
    pt,_=run.phases()
    for minute in range(1,41):
        use=run.it<=minute*60
        if not np.any(pt<=minute*60) or not use.any():
            continue
        q=paging(run,mask=pt<=minute*60)
        sub=np.concatenate([run.orbits[k].path(run.it[use][m]) for k,m in groups(run.ik[use])])
        x,y,z=np.median(sub,axis=0)
        seed=np.degrees([np.arctan2(z,np.hypot(x,y)),np.arctan2(y,x)])
        try:
            d=cross_ranges(run,q['b'],mask=use,seed=seed,details=True)
        except (ValueError,RuntimeError,np.linalg.LinAlgError):
            continue
        row=dict(minute=minute,sats=d['satellites'],contrasts=d['count'],
                 condition=d['condition'],roof_m=distance(d['ll'],ROOF))
        # A satellite needs at least two carrier samples to contribute any
        # position information after fitting its own unknown RF offset.
        effective=[k for k,m in groups(run.ik[use]) if len(m)>=2]
        row['rf_ids']=effective
        if len(effective)>=2:
            try:
                p=navigate(run,clock_mask=pt<=minute*60,tone_mask=use,seed=seed)
                row['rf_roof_m']=distance(p['ll'],ROOF)
            except (ValueError,RuntimeError,np.linalg.LinAlgError):
                row['rf_roof_m']=None
        out.append(row)
    return out


def rf_real(r,day):
    pt,_=r.phases()
    cut=stable_start(r)
    cm,tm=pt>=cut,r.it>=cut
    q=navigate(r,clock_mask=cm,tone_mask=tm)
    d=cross_ranges(r,None,mask=tm,details=True)
    loo=[]
    for k in d['satellites']:
        try:
            v=cross_ranges(r,None,mask=tm&(r.ik!=k),details=True)
            loo.append([int(k),v['b'],*v['ll']])
        except (ValueError,RuntimeError,np.linalg.LinAlgError):
            pass
    blocks=np.unique(((pt[cm]-cut)//PERIOD).astype(int))
    jack,gj=[],[]
    for block in blocks:
        clock=cm & (((pt-cut)//PERIOD)!=block)
        tones=tm & (((r.it-cut)//PERIOD)!=block)
        v=navigate(r,clock_mask=clock,tone_mask=tones)
        jack.append([v['b'],(v['ll'][0]-q['ll'][0])*local_scale(q['ll'])[0]])
        try:
            cv=cross_ranges(r,None,mask=tones,details=True)
            gj.append([cv['b'],(cv['ll'][0]-d['ll'][0])*local_scale(d['ll'])[0]])
        except (ValueError,RuntimeError,np.linalg.LinAlgError):
            pass
    def stats(a):
        if len(a)!=len(blocks):
            return dict(n=len(a),sigma=None,corr=None)
        arr=np.array(a)
        return dict(n=len(a),sigma=np.std(arr[:,0],ddof=1)*(len(arr)-1)/np.sqrt(len(arr)),
                    corr=np.corrcoef(arr.T)[0,1])
    shifts=[]
    for delta in SHIFTS:
        v=navigate(r,delta,cm,tm)
        c=cross_ranges(r,None,shift=delta,mask=tm,details=True)
        shifts.append(dict(shift=delta,b=v['b'],move=distance(q['ll'],v['ll']),
                           crossing_b=c['b'],crossing_move=distance(c['ll'],d['ll'])))
    delayfit=cross_ranges(r,q['b'],mask=tm,free_delays=True,details=True)
    return dict(ll=q['ll'],mad=q['mad_hz'],sats=len(np.unique(r.ik[tm])),
                n=int(tm.sum()),b=q['b'],score=None if day=='1125' else distance(q['ll'],ROOF),
                jack=stats(jack),shifts=shifts,crossing=dict(b=d['b'],ll=d['ll'],jack=stats(gj),
                score=None if day=='1125' else distance(d['ll'],ROOF),loo=loo),
                free_delays_ll=delayfit['ll'],free_delays_roof_m=None if day=='1125' else distance(delayfit['ll'],ROOF))


def rf_synthetic(run):
    seedpos=ROOF+np.array([-5000.,0.])/local_scale(ROOF)
    r,y=synthetic_data(run,20261201,20)
    base=navigate(r,seed=seedpos,noise=20,channel3=(r,y))
    rows=[]
    for delta in INJECT:
        q=navigate(r,delta,seed=seedpos,noise=20,channel3=(r,y))
        off=fit_tones(r,y=y,shift=delta,seed=seedpos,noise=20,fixed_b=0,drift=True)
        rows.append(dict(b=delta,hat=q['b'],score=distance(q['ll'],ROOF),
                         move=distance(q['ll'],base['ll']),
                         off_N=(off['ll'][0]-ROOF[0])*local_scale(ROOF)[0]))
    mc=[]
    for i in range(64):
        r,y=synthetic_data(run,110000+i,20)
        q=navigate(r,seed=seedpos,noise=20,channel3=(r,y))
        mc.append([q['b'],(q['ll'][0]-ROOF[0])*local_scale(ROOF)[0],distance(q['ll'],ROOF)])
    mc=np.array(mc)
    r,y=synthetic_data(run,20261201,20)
    single=navigate(r,clock_mask=r.ims_sat==42811,tone_mask=r.dk==42811,
                    seed=seedpos,noise=20,channel3=(r,y))
    return dict(cases=rows,mc_sigma=mc[:,0].std(ddof=1),mc_corr=np.corrcoef(mc[:,:2].T)[0,1],
                mc_position_p95=np.percentile(mc[:,2],95),single_status=single['status'],
                single_sigma=single['geometry_sigma'],single_corr=single['geometry_corr'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    local=Path(__file__).parent
    result={'real':{},'rf':{}}
    for day in ('1125','1129','1130'):
        r=Run(args.bundle,day,local/'tle11_30_26.csv' if day=='1130' else None)
        result['real'][day]=real(r,day)
        result['rf'][day]=rf_real(r,day)
        print(day,'real completed',flush=True)
    result['synthetic']=synthetic(r)
    result['rf_synthetic']=rf_synthetic(r)
    result['prefix']=geometry_prefixes(r)
    result['raan']=r.raan
    previous=Run(args.bundle,'1130')
    q=paging(previous)
    alt=cross_ranges(previous,q['b'])[0]
    a=navigate(previous)
    c=cross_ranges(previous,None,details=True)
    result['previous_orbits']=dict(b=q['b'],ll=alt,roof_m=distance(alt,ROOF),
                                   rf_ll=a['ll'],rf_roof_m=distance(a['ll'],ROOF),
                                   closure_b=c['b'],closure_ll=c['ll'],closure_m=distance(c['ll'],ROOF))
    args.output.write_text(json.dumps(result,indent=2,default=json_value)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
