"""Paired simulation of the IRA / anonymous Channel 3 waveform-clock receiver.

Only the generator knows the perturbed SGP4 paths, true clock, roof and hidden
transmitters. Detector input CSVs contain fresh unlabelled RF and timing. The
receiver must associate candidates and learn measurement variances itself.
"""
import argparse
import csv
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile

from assess_convergence import (C, DEFAULT_DIR, PERIOD, ROOT, SEED, Simulator,
                                geometry, np, pooled, replay, summarize, wrap, write_csv)
from analysis.stationary_pilots import PilotInputs
from analysis.stationary_tones import AugmentedInputs, CHANNEL3, CHANNEL7, FRAME
from analysis.slot_clock import UW_CENTER_S


class GeneratedInputs(PilotInputs):
    """Use generated decoded IRA and IMS instead of the recorded packet CSVs."""
    full_slot_clock = True

    def _ira(self):
        yield from self.ira_events

    def _paging(self):
        yield from self.paging_events


def signal(paths, ids, tx, rx_ll, carrier, stamp, fractional_offsets, rng):
    arrival = tx.copy()
    for _ in range(3):
        distance, _ = geometry(paths, arrival, ids, rx_ll)
        arrival = tx + distance/C
    _, rate = geometry(paths, arrival, ids, rx_ll)
    warm = 300.*np.clip(arrival/480.,0.,1.)
    hz = -carrier*rate/C + carrier*fractional_offsets + carrier/CHANNEL7*warm
    return (stamp(arrival)+rng.normal(0.,2.e-6,len(tx)), hz+rng.normal(0.,20.,len(tx)))


class WaveformSimulator(Simulator):
    def __init__(self):
        super().__init__()
        real = AugmentedInputs(ROOT,'1130')
        # Keep only integer slots with a hardware pilot + UW opportunity. Discard
        # recorded frequencies, fractional phases and any proposed satellite IDs.
        self.slots = np.unique([round((e.time_s+self.frame_epoch)/FRAME) for e in real._candidates()])
        source = np.argsort(self.ira_times)
        times, ids = self.ira_times[source], self.ids[source]
        anchors = self.slots*FRAME-self.frame_epoch
        right = np.searchsorted(times, anchors).clip(1,len(times)-1)
        nearest = np.where(abs(times[right]-anchors)<abs(times[right-1]-anchors), right,right-1)
        self.tone_ids = ids[nearest]
        # Simulator-only source assignment from nearest labelled IRA. These are
        # synthetic emitters, not verified transmitter identities for this capture.
        # Magnitudes used to form durations/latencies must not carry RF phase.
        self.ira_pilot = self.ira_pilot_classes()
        self.tone_schedule = anchors

    def ira_pilot_classes(self):
        # Preserve the actual pilot-presence pattern for the labelled bursts.
        # Retain only the Boolean; old carrier and fractional timestamps are never
        # passed to this generator's receiver.
        ids = {(e.sat,e.time_s) for e in PilotInputs(ROOT,'1130').events()
               if e.kind=='ira' and e.has_pilot}
        return np.array([(e.sat,e.time_s) in ids for e in self.ira])

    def make(self, seed, orbit_bound_m, independent, folder):
        rng = np.random.default_rng(seed)
        offsets = rng.uniform(-1.,1.,len(self.unique))*orbit_bound_m
        paths = self.true_paths(offsets)
        tx7 = rng.normal(0.,500.,len(self.unique))/CHANNEL7
        tx3_independent = rng.normal(0.,500.,len(self.unique))/CHANNEL3
        tx3 = tx3_independent if independent else tx7
        b = rng.uniform(-.7,.7)
        def stamp(t):
            early = np.clip(t,0.,480.)
            integral = 150.*early**2/480. + 300.*np.maximum(t-480.,0.)
            return t + b - integral/CHANNEL7

        # A common unknown displacement inside a 40-us symbol tests the
        # absolute-marker hypothesis without reproducing the estimator mean.
        marker = UW_CENTER_S + rng.uniform(-20e-6,20e-6)
        # The unverified/non-pilot IRA packets retain the same marker law in
        # this nominal case. Real short-burst timing is not independently known.
        i_tx = self.ira_times - wrap(self.frame_epoch+self.ira_times, FRAME) + marker
        ix = np.searchsorted(self.unique, self.ids)
        time, hz = signal(paths,self.ids,i_tx,self.ref,self.carriers,stamp,tx7[ix],rng)
        quantized = np.empty((len(time),3))
        for k in self.unique:
            m = self.ids==k
            quantized[m] = 4000.*np.rint(paths[k].path(i_tx[m])/4000.)
        ira=[]
        for i,e in enumerate(self.ira):
            location = tuple(quantized[i]) if e.xyz_m is not None else None
            ira.append(replace(e,time_s=time[i],available_s=time[i]+e.available_s-e.time_s,
                               hz=hz[i],xyz_m=location))

        ptx = self.paging_times-self.phases
        ranges = np.stack([np.linalg.norm(paths[k].path(ptx)-self.rx,axis=1) for k in self.unique])
        near = np.argmin(ranges,axis=0)
        slot_delays = rng.uniform(0.,.02032,len(self.unique))
        arrival = stamp(ptx+ranges.min(axis=0)/C+slot_delays[near])+rng.normal(0.,2e-6,len(ptx))
        phase = wrap(self.phases+arrival-self.paging_times,PERIOD)
        paging = [replace(e,time_s=t,available_s=t+(e.available_s-e.time_s),phase_s=ph)
                  for e,t,ph in zip(self.paging,arrival,phase)]

        # A 64-symbol pilot precedes the UW. Its center precedes the first UW
        # symbol center by 32.5 symbols at 40 us/symbol. Test the actual decoder
        # with independently noisy pilot carrier and detected UW coarse carrier.
        pilot_to_uw = 32.5 * 40.e-6
        tx = self.tone_schedule+marker
        it = np.searchsorted(self.unique,self.tone_ids)
        uw, coarse = signal(paths,self.tone_ids,tx,self.ref,CHANNEL3,stamp,tx3[it],rng)
        pilot_t, rf = signal(paths,self.tone_ids,tx-pilot_to_uw,self.ref,CHANNEL3,stamp,tx3[it],rng)
        # Solver sees a pair of CSVs without any NORAD field. An explicit random
        # 10% unsupported candidate population tests false acceptance. Off-grid
        # phases and frequencies are generated independently, not tied to a roof.
        nfalse = len(tx)//10
        ct = rng.uniform(.5,self.end-.2,nfalse)
        cf = rng.uniform(-45_000.,45_000.,nfalse)
        uw = np.r_[uw, ct]
        coarse = np.r_[coarse, cf+rng.normal(0.,20.,nfalse)]
        pilot_t = np.r_[pilot_t, ct-pilot_to_uw]
        rf = np.r_[rf,cf]
        owners = np.r_[self.tone_ids,np.zeros(nfalse,dtype=int)]
        # IDs are unrelated to truth and used only after receiver association.
        keys = rng.permutation(len(uw))
        truth = {f'c{k}':int(sat) for k,sat in zip(keys,owners)}
        frames, pilots = [], []
        for t,f,pt,prf,key in zip(uw,coarse,pilot_t,rf,keys):
            frames.append(dict(direction='DL',access_code_ok='1',
                               packet_result='UNSUPPORTED_TYPE_OR_IRA_DECODE_FAILED',recording_end_truncated='0',
                               time_s=t,frequency_hz=CHANNEL3+f,demod_id=f'u{key}',
                               burst_stop_sample=int(np.ceil((t+.02032)*self.inputs.rate))))
            pilots.append(dict(quality_flag='PASS_TONE_COHERENCE',time_s=pt,rf_frequency_hz=CHANNEL3+prf,
                               available_s=pt+.02032,candidate_id=f'c{key}'))
        indices = np.flatnonzero(self.ira_pilot)
        pt,pf = signal(paths,self.ids[indices],i_tx[indices]-pilot_to_uw,self.ref,CHANNEL7,
                       stamp,tx7[ix[indices]],rng)
        for j,t,f in zip(indices,pt,pf):
            pilots.append(dict(quality_flag='PASS_TONE_COHERENCE',time_s=t,rf_frequency_hz=CHANNEL7+f,
                               available_s=t+.02032,candidate_id=f'i{j}'))
        frames.sort(key=lambda row:row['burst_stop_sample'])
        pilots.sort(key=lambda row:row['available_s'])
        write_csv(folder/'all_demodulated_frames.csv',frames)
        write_csv(folder/'channel3_measurements.csv',pilots)
        inputs = GeneratedInputs(ROOT,'1130')
        inputs.folder = folder
        inputs.ira_events = sorted(ira,key=lambda e:e.available_s)
        inputs.paging_events = sorted(paging,key=lambda e:e.available_s)
        return inputs, truth, len(tx), nfalse


_SIM = None


def simulate_trial(job):
    global _SIM
    if _SIM is None:
        _SIM=WaveformSimulator()
    seed,bound,independent,integrity,ordered = job
    with tempfile.TemporaryDirectory(prefix='iridium-raw-') as tmp:
        inputs, truth, valid, clutter = _SIM.make(seed,bound,independent,Path(tmp))
        events = list(inputs.events())
        ids = [e for e in events if e.kind=='tone']
        correct = sum(e.sat==truth[e.candidate_id] for e in ids)
        false = sum(truth[e.candidate_id]==0 for e in ids)
        metadata=dict(seed=seed,orbit_bound_m=bound,carrier_model='independent' if independent else 'common_fractional',
                      offered_valid=valid,offered_clutter=clutter,identified_correct=correct,
                      assigned_wrong_transmitter=len(ids)-correct-false,accepted_clutter=false)
        rows=[]
        for enabled in (False,True):
            state,metrics = replay(inputs,events=(e for e in events if enabled or e.kind!='tone'),
                                   integrity=integrity, ordered=ordered)
            timing={k:v for k,v in metrics.items() if k.endswith('_max_ms') or 'saturat' in k}
            rows.append(dict(**metadata,channel3=enabled,integrity=integrity,ordered=ordered,**timing,
                             **summarize(state,_SIM.ref,inputs.start_s,_SIM.end)))
        return rows


def verified_integrity_rows(source, output, workers):
    """Use exact covariance containment for draws with complete prior coverage.

    In SatelliteIntegrity.output the conditional covariance envelope dominates
    the original conditional covariance. The static epoch has no process noise
    and measurement conditioning can only decrease its variance. Restoring the
    prior epoch variance therefore dominates the original marginal covariance.
    The receiver trajectory and detector outputs are unchanged in this mode.
    """
    with source.open(newline='') as stream:
        original=list(csv.DictReader(stream))
    def key(r):
        return int(r['seed']),int(r['orbit_bound_m']),r['carrier_model'],str(r['channel3'])=='True'
    def typed(c,v):
        if c in ('channel3','final_inside','under500_all','under200_all'): return v=='True'
        if c=='carrier_model': return v
        if c in ('seed','orbit_bound_m','offered_valid','offered_clutter','identified_correct','assigned_wrong_transmitter','accepted_clutter','window_n'): return int(v)
        return float(v) if v else None
    jobs={(int(r['seed']),int(r['orbit_bound_m']),r['carrier_model']=='independent',True,False)
          for r in original if float(r['ellipse_fraction'])<1. or r['final_inside']!='True'}
    jobs.add((SEED,0,False,True,False))
    checkpoints=output/'direct_integrity.csv'
    direct={}
    for group in pooled(simulate_trial,sorted(jobs),workers):
        for row in group:
            direct[key(row)]=row
        write_csv(checkpoints,direct.values())
    rows=[]
    for row in original:
        item={k:typed(k,v) for k,v in row.items()}
        check=direct.get(key(row))
        item.update(integrity=True, ordered=False, coverage_method='covariance_containment')
        if check is not None:
            for c in ('final_m','max_m','median_m','stays500_capture_s','stays200_capture_s',
                      'identified_correct','assigned_wrong_transmitter','accepted_clutter'):
                if item[c]!=check[c] and not (isinstance(item[c],float) and np.isclose(item[c],check[c],rtol=0,atol=1e-6)):
                    raise AssertionError(f'Fixed mean or ID changed for {key(row)} in {c}')
            item.update(ellipse_fraction=check['ellipse_fraction'], final_inside=check['final_inside'],
                        coverage_method='direct_integrity_replay')
        elif item['ellipse_fraction']!=1. or not item['final_inside']:
            raise AssertionError(f'Containment insufficient for {key(row)}')
        rows.append(item)
    if len(original)!=len({key(r) for r in original}) or len(rows)!=204:
        raise AssertionError('Expected 204 unique paired cases from the frozen 50-draw cohort')
    proof=dict(source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
               directly_replayed_rows=len(direct),derived_rows=len(rows)-len(direct),
               direct_seeds=sorted({k[0] for k in direct}),
               method='Point estimates and association are unchanged. The whitened eigenvalue envelope dominates the baseline conditional covariance. The epoch state is static and its posterior variance never exceeds its prior. Restoring the prior contribution yields a marginal covariance that dominates the original, including after transformation to east/north. Every previously covered point remains covered. Both draws with any uncovered tick and a zero-orbit sanity draw were replayed with and without Channel 3.')
    (output/'integrity_provenance.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf-8')
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--draws',type=int,default=50)
    parser.add_argument('--workers',type=int,default=6)
    parser.add_argument('--integrity',action='store_true')
    parser.add_argument('--ordered',action='store_true')
    parser.add_argument('--verify-from',type=Path,help='Exact unordered integrity coverage from the matching frozen 204-case waveform CSV')
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    subdir='waveform'+('_integrity' if args.integrity else '')+('_ordered' if args.ordered else '')
    args.out=args.out or DEFAULT_DIR/subdir
    args.out.mkdir(parents=True,exist_ok=True)
    jobs=[(SEED,0,different) for different in (False,True)]
    jobs.extend((SEED+i,1000,different) for i in range(args.draws) for different in (False,True))
    if args.verify_from:
        if not args.integrity or args.ordered or args.draws!=50:
            parser.error('--verify-from requires unordered --integrity and the standard 50 draws')
        rows=verified_integrity_rows(args.verify_from,args.out,args.workers)
    else:
        groups=pooled(simulate_trial,[(*job,args.integrity,args.ordered) for job in jobs],args.workers)
        rows=[r for group in groups for r in group]
    write_csv(args.out/'waveform_draws.csv',rows)
    table=[]
    for bound in (0,1000):
        for model in ('common_fractional','independent'):
            for enabled in (False,True):
                g=[r for r in rows if r['orbit_bound_m']==bound and r['carrier_model']==model and r['channel3']==enabled]
                table.append(dict(orbit_bound_m=bound,carrier_model=model,channel3=enabled,n=len(g),
                                  under500=sum(r['under500_all'] for r in g),under200=sum(r['under200_all'] for r in g),
                                  final_covered=sum(r['final_inside'] for r in g),
                                  mean_window_coverage=float(np.mean([r['ellipse_fraction'] for r in g])),
                                  median_peak_m=float(np.median([r['max_m'] for r in g])),worst_peak_m=max(r['max_m'] for r in g),
                                  correct=sum(r['identified_correct'] for r in g),wrong=sum(r['assigned_wrong_transmitter'] for r in g),
                                  false_accepts=sum(r['accepted_clutter'] for r in g),offered_valid=sum(r['offered_valid'] for r in g),
                                  offered_clutter=sum(r['offered_clutter'] for r in g)))
    (args.out/'waveform_summary.json').write_text(json.dumps(table,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
