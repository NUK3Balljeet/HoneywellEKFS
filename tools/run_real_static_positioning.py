"""Offline blind single-pass static Doppler experiment; never admits EKF data.

Position/timing are nonlinear; common receiver-minus-transmitter frequency and
optional drift are eliminated on TRAINING data only. Reuses CoarseProblem.model
without its mandatory local position/height priors. No reference location enters
the blind functions. Unit-Hz weighting is a numerical objective, not calibrated R.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import os
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for name in ('src', '.audit_dependencies', 'tools'):
    sys.path.insert(0, str(ROOT/name))
for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(key, '1')
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.linalg import solve_triangular
from scipy.optimize import least_squares
from honeywell_nav.coarse_initialization import CoarseProblem, clock_covariance
from honeywell_nav.covariance import checked_covariance
from honeywell_nav.frames import geodetic_to_ecef, ned_to_ecef, WGS84_A, WGS84_F
from honeywell_nav.observability import analyze
from honeywell_nav.orbits.tle import load_tles, select_tle
from honeywell_nav.orbits.propagation import OrbitPropagator
from honeywell_nav.orbits.time_frames import ArchivedTimeFrames
from compare_real_iridium_orbit import F0, epoch, SOURCE

RF = ROOT/'docs/independent_iridium/assessment_v3/frequency_observations.jsonl'
RF_HASH = '3c7fb14d66dc051c4a523760e193927cbb19258926b41264badaec5b01e3dcaf'
TLE_HASH = 'f4aa2fe91736ad90e5af51ef5649115adc533aacef9422df9847fff58a540e7f'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def table(path, rows):
    with path.open('x', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def load_observations(path=RF):
    if digest(path) != RF_HASH:
        raise ValueError('frozen independent RF hash mismatch')
    raw = [json.loads(s) for s in Path(path).read_text().splitlines()]
    rows = sorted([r for r in raw if r['protocol_identity_validated'] and r['internal_satellite_id']==67
                   and r['valid_frequency_consistency'] and r['autocorrelation_crosscheck_pass']],
                  key=lambda r:r['relative_time_hypothesis_s'])
    if len(rows)!=35 or len({r['observation_id'] for r in rows})!=35:
        raise ValueError('expected 35 unique preselected ID67 integrations')
    return rows


class StaticCoarseModel(CoarseProblem):
    """Static, prior-free view of the EXISTING coarse measurement kernel.

    Only model() is inherited/called. The production constructor/solve requires
    local position, measured heights and calibrated noise absent from these data.
    No fictitious BatchData heights or CoarsePrior are manufactured here.
    """
    def __init__(self, t, r, v):
        self.data = SimpleNamespace(times_s=np.asarray(t), positions_sat_e_m=np.asarray(r)[:, None],
            velocities_sat_e_mps=np.asarray(v)[:, None], carriers_hz=np.array([F0]))
        self.prior = None; self.order = 2; self.n = 14; self.clock = 9; self.tx = 13

    def static(self, receiver):
        x = np.zeros(self.n); x[:3] = receiver
        return self.model(x, np.column_stack((np.arange(len(self.data.times_s)),
                                              np.zeros(len(self.data.times_s), dtype=int))))


class PassModel:
    def __init__(self, tle):
        if digest(tle)!=TLE_HASH:
            raise ValueError('expected the preserved Space-Track October 43931 export')
        data = ROOT/'tests/data/orbits'
        self.frames = ArchivedTimeFrames(data/'finals2000A.all', data/'Leap_Second.dat',
            allow_predictive_eop=True, provenance='Stage9.5 conditional offline diagnostic; predictive EOP allowed')
        self.service = OrbitPropagator(self.frames, maximum_tle_age_days=3)
        self.records = load_tles(tle, source=SOURCE)
        self.record = select_tle(self.records, 43931, epoch(-60), self.frames)
        grid = np.arange(-65, 365.001, .5)
        states = [self.service.propagate(self.record, epoch(s)) for s in grid]
        self.position = CubicSpline(grid, [s.position_e_m for s in states], extrapolate=False)
        self.velocity = CubicSpline(grid, [s.velocity_e_mps for s in states], extrapolate=False)

    def states(self, t, lag, exact=False):
        if exact:
            s = [self.service.propagate(self.record, epoch(v+lag)) for v in t]
            return np.array([x.position_e_m for x in s]), np.array([x.velocity_e_mps for x in s])
        return self.position(t+lag), self.velocity(t+lag)

    def predict(self, t, params, exact=False):
        lat, lon, h_km, lag = params
        receiver = geodetic_to_ecef(*np.deg2rad([lat, lon]), h_km*1000)
        r, v = self.states(t, lag, exact)
        value, jac = StaticCoarseModel(t, r, v).static(receiver)
        return value, jac[:, :3], r, v, receiver


def global_seeds(count):
    """Deterministic equal-area globe; never reads location or RF residuals."""
    for i in range(count):
        lat = np.degrees(np.arcsin(1-2*(i+.5)/count))
        lon = (i*137.50776405003785+180)%360-180
        for lag in (-50., 0., 50.):
            yield np.array([lat, lon, 0., lag])


def geodetic_jacobian(params):
    lat, lon = np.deg2rad(params[:2]); h = params[2]*1000
    e2 = WGS84_F*(2-WGS84_F); w = 1-e2*np.sin(lat)**2
    n = WGS84_A/np.sqrt(w); m = WGS84_A*(1-e2)/w**1.5
    ned = ned_to_ecef(lat, lon)
    return np.column_stack((ned[:,0]*(m+h)*np.pi/180,
                            ned[:,1]*(n+h)*np.cos(lat)*np.pi/180, -ned[:,2]*1000))


class Fit:
    def __init__(self, model, t, y, train, *, drift=True, fixed=None, bounds=None,
                 offset=None, covariance=None):
        self.model, self.t, self.y, self.train = model, np.array(t), np.array(y), np.array(train, bool)
        self.drift = drift; self.fixed = dict(fixed or {}); self.offset = offset
        self.active = [i for i in range(4) if i not in self.fixed]
        self.bounds = bounds or ([-89.999, -180, -1, -60], [89.999, 180, 10, 60])
        self.center = float(np.mean(self.t[self.train]))
        self.design = np.column_stack([np.ones(len(t)), self.t-self.center]) if drift else np.ones((len(t),1))
        # Fixed offset scenario fixes the combined constant, leaves optional drift.
        self.design_fit = self.design[:, 1:] if offset is not None else self.design
        r = np.eye(sum(self.train)) if covariance is None else covariance[np.ix_(self.train, self.train)]
        self.chol = np.linalg.cholesky(checked_covariance(r, sum(self.train)))
        self.whitened_design = solve_triangular(self.chol, self.design_fit[self.train], lower=True)

    def unpack(self, z):
        p = np.zeros(4); p[self.active] = z
        for i, v in self.fixed.items(): p[i] = v
        return p

    def linear_fit(self, prediction):
        target = self.y-prediction-(0 if self.offset is None else self.offset)
        w = solve_triangular(self.chol, target[self.train], lower=True)
        coef = np.linalg.lstsq(self.whitened_design, w, rcond=None)[0]
        total = prediction+self.design_fit@coef+(0 if self.offset is None else self.offset)
        b = float(coef[0]) if self.offset is None else float(self.offset)
        d = float(coef[-1]) if self.drift else 0.
        return total, b, d

    def residual(self, z):
        pred = self.model.predict(self.t, self.unpack(z))[0]
        total, _, _ = self.linear_fit(pred)
        return solve_triangular(self.chol, (total-self.y)[self.train], lower=True)

    def jacobian(self, z):
        p = self.unpack(z); pred, hr, r, v, receiver = self.model.predict(self.t, p)
        line = r-receiver; rho = np.linalg.norm(line, axis=1); u = line/rho[:,None]
        pdot = self.model.position(self.t+p[3], 1); vdot = self.model.velocity(self.t+p[3], 1)
        derivative = -F0/299792458*(np.sum(u*vdot, axis=1)+
            np.sum((v-u*np.sum(u*v,axis=1)[:,None])*pdot, axis=1)/rho)
        j = np.column_stack((hr@geodetic_jacobian(p), derivative))[:, self.active]
        j = solve_triangular(self.chol, j[self.train], lower=True)
        return j-self.whitened_design@np.linalg.lstsq(self.whitened_design, j, rcond=None)[0]

    def solve(self, initial):
        start = np.asarray(initial, float).copy()
        lo, hi = np.array(self.bounds[0]), np.array(self.bounds[1])
        start = np.clip(start, lo+1e-8, hi-1e-8)
        result = least_squares(self.residual, start[self.active], jac=self.jacobian,
            bounds=(lo[self.active], hi[self.active]), x_scale=np.array([20,30,10,30])[self.active],
            max_nfev=700, ftol=1e-11, xtol=1e-11, gtol=1e-8)
        p = self.unpack(result.x); pred, _, r, _, receiver = self.model.predict(self.t, p)
        total, b, d = self.linear_fit(pred); residual = self.y-total
        up = -ned_to_ecef(*np.deg2rad(p[:2]))[:, 2]
        elevation = np.degrees(np.arcsin(np.clip((r-receiver)@up/np.linalg.norm(r-receiver,axis=1), -1, 1)))
        return dict(latitude_deg=float(p[0]), longitude_deg=float(p[1]), altitude_m=float(p[2]*1000),
            lag_s=float(p[3]), common_offset_at_train_center_hz=b, common_drift_hz_per_s=d,
            clock_center_relative_s=self.center, train_rms_hz=float(np.sqrt(np.mean(residual[self.train]**2))),
            heldout_rms_hz=float(np.sqrt(np.mean(residual[~self.train]**2))),
            minimum_train_elevation_deg=float(min(elevation[self.train])),
            minimum_heldout_elevation_deg=float(min(elevation[~self.train])),
            success=bool(result.success), nfev=int(result.nfev), optimality=float(result.optimality),
            initial_latitude_deg=float(initial[0]), initial_longitude_deg=float(initial[1]), initial_lag_s=float(initial[3]),
            altitude_on_bound=bool(abs(p[2]-lo[2])<1e-4 or abs(p[2]-hi[2])<1e-4),
            lag_on_bound=bool(abs(p[3]-lo[3])<1e-4 or abs(p[3]-hi[3])<1e-4))


def parameters(row):
    return np.array([row['latitude_deg'], row['longitude_deg'], row['altitude_m']/1000, row['lag_s']])


def choose(rows):
    feasible = [r for r in rows if r['success'] and r['minimum_train_elevation_deg'] >= 0]
    if not feasible:
        raise ValueError('no converged training-visible candidate; no location reported')
    return min(feasible, key=lambda r:r['train_rms_hz'])


def multistart(fit, seeds):
    rows = []
    for i, start in enumerate(seeds):
        row = fit.solve(start); row['start_index'] = i; rows.append(row)
    return rows


def exact_check(fit, row):
    """Validate final predictions with the unchanged exact-epoch SGP4 service."""
    exact=fit.model.predict(fit.t,parameters(row),exact=True)[0]
    fast=fit.model.predict(fit.t,parameters(row))[0]
    total,_,_=fit.linear_fit(exact); residual=fit.y-total
    row.update(exact_train_rms_hz=float(np.sqrt(np.mean(residual[fit.train]**2))),
               exact_heldout_rms_hz=float(np.sqrt(np.mean(residual[~fit.train]**2))),
               exact_SGP4_vs_spline_max_hz=float(np.max(abs(exact-fast))))


def observability(model, t, p, train):
    value, hr, _, _, _ = model.predict(t, p, exact=True)
    eps = .02
    ht = (model.predict(t, p+[0,0,0,eps], exact=True)[0]-
          model.predict(t, p-[0,0,0,eps], exact=True)[0])/(2*eps)
    tau = t-np.mean(t[train])
    # Physical columns: ECEF m, shift s, receiver Hz, transmitter Hz, drift Hz/s.
    j = np.column_stack((hr, ht, -np.ones(len(t)), np.ones(len(t)), tau))
    scales = np.array([1000,1000,1000,1,10,10,.1])
    report = analyze([j[train]], [np.eye(7)], [np.eye(sum(train))], scales, relative_tolerance=1e-7)
    merged = np.column_stack((hr, ht, np.ones(len(t)), tau))
    sv = np.linalg.svd(merged[train]*np.array([1000,1000,1000,1,10,.1]), compute_uv=False)
    nuisance = merged[train, 3:]
    projected = hr[train]-nuisance@np.linalg.lstsq(nuisance, hr[train], rcond=None)[0]
    pos_sv = np.linalg.svd(projected*1000, compute_uv=False)
    local = ned_to_ecef(*np.deg2rad(p[:2])); hp = hr[train]@local[:,:2]
    surface = hp-nuisance@np.linalg.lstsq(nuisance, hp, rcond=None)[0]
    position_scenarios = []
    for label, indices in [('known_UTC_and_frequency', []), ('known_UTC_constant_frequency_unknown', [4]),
                           ('known_UTC_offset_and_drift_unknown', [4,5]),
                           ('unknown_UTC_offset_unknown_drift_fixed', [3,4]),
                           ('unknown_UTC_offset_and_drift', [3,4,5])]:
        n = merged[train][:, indices]
        projected_h = hr[train]-n@np.linalg.lstsq(n,hr[train],rcond=None)[0] if indices else hr[train]
        position_scenarios.append(dict(assumption=label,
            position_singular_values_hz_per_km=np.linalg.svd(projected_h*1000,compute_uv=False).tolist(),
            independently_established=False))
    _, _, vt = np.linalg.svd(merged[train]*np.array([1000,1000,1000,1,10,.1]),full_matrices=False)
    weak = vt[-1]*np.array([1000,1000,1000,1,10,.1])
    los = model.predict(t,p,exact=True)[2]-model.predict(t,p,exact=True)[4]
    los /= np.linalg.norm(los,axis=1)[:,None]
    covariance_scenarios = []
    for sigma, q_hz in [(1,0), (10,0), (10,1)]:
        tr = t-t[0]
        cov = checked_covariance(np.eye(len(t))*sigma**2 +
            F0**2*clock_covariance(tr,tr,(q_hz/F0)**2,0), len(t))
        l = np.linalg.cholesky(cov[np.ix_(train,train)])
        a = solve_triangular(l, merged[train]*np.array([1000,1000,1000,1,10,.1]), lower=True)
        covariance_scenarios.append(dict(assumed_white_sigma_hz=sigma, assumed_common_frequency_rw_hz_per_sqrt_s=q_hz,
            singular_values=np.linalg.svd(a,compute_uv=False).tolist(), calibrated=False))
    return dict(columns=['x_m','y_m','z_m','UTC_shift_s','receiver_frequency_hz','transmitter_frequency_hz','common_drift_hz_per_s'],
        scales=scales.tolist(), expanded_singular_values=report.singular_values.tolist(),
        expanded_rank_at_1e7=report.rank, expanded_dimension=7,
        merged_singular_values=sv.tolist(), merged_rank_by_relative_threshold={str(q):int(sum(sv>sv[0]*q)) for q in [1e-5,1e-7,1e-9,1e-11]},
        position_after_projecting_time_offset_drift_hz_per_km=pos_sv.tolist(),
        fixed_altitude_horizontal_profile_hz_per_km=np.linalg.svd(surface*1000,compute_uv=False).tolist(),
        position_nuisance_scenarios=position_scenarios,
        weakest_scaled_direction_ECEF_m_shift_s_offset_hz_drift_hz_per_s=weak.tolist(),
        weakest_direction_position_NED_m=(local.T@weak[:3]).tolist(),
        LOS_training_singular_values=np.linalg.svd(los[train],compute_uv=False).tolist(),
        observation_span_s=float(t[-1]-t[0]), training_span_s=float(t[train][-1]-t[train][0]),
        hypothetical_covariance_scenarios=covariance_scenarios, position_confidence_region=None,
        interpretation='Local scaled sensitivities only; no calibrated noise, no positioning confidence interval. Exact receiver/transmitter constant-frequency null direction.')


def evaluate_reference(model, t, y, train, candidates, reference_path):
    """The ONLY reference reader; called after blind output is frozen to disk."""
    reference = json.loads(Path(reference_path).read_text())
    lat, lon = reference['receiver_lat_deg'], reference['receiver_lon_deg']
    # Reference height is unknown: horizontal distance only; no 3D truth claim.
    target = geodetic_to_ecef(*np.deg2rad([lat,lon]), 0)
    scores = []
    for r in candidates:
        est = geodetic_to_ecef(*np.deg2rad([r['latitude_deg'],r['longitude_deg']]),0)
        angle = np.arctan2(np.linalg.norm(np.cross(est/np.linalg.norm(est),target/np.linalg.norm(target))),
                           est@target/(np.linalg.norm(est)*np.linalg.norm(target)))
        scores.append(dict(latitude_deg=r['latitude_deg'],longitude_deg=r['longitude_deg'],
            horizontal_surface_distance_approx_m=float(WGS84_A*angle), altitude_error_m=None))
    # Position-conditioned baseline is fitted separately; its timing is never fed back.
    baseline_fit = Fit(model,t,y,train,drift=False,fixed={0:lat,1:lon,2:0})
    baseline = choose(multistart(baseline_fit, [np.array([lat,lon,0,s]) for s in (-50,0,50)]))
    exact_check(baseline_fit,baseline)
    drift_fit=Fit(model,t,y,train,drift=True,fixed={0:lat,1:lon,2:0})
    drift_baseline=choose(multistart(drift_fit,[np.array([lat,lon,0,s]) for s in (-50,0,50)]))
    exact_check(drift_fit,drift_baseline)
    return dict(reference_latitude_deg=lat, reference_longitude_deg=lon, reference_height_m=None,
        reference_horizontal_uncertainty_m=None, approximate_distance_method='WGS84_A times geocentric central angle; descriptive, not geodesic precision',
        candidate_errors=scores, position_conditioned_baseline=baseline,
        position_conditioned_offset_and_drift_baseline=drift_baseline)


def run(args):
    out = args.output; out.mkdir(parents=True, exist_ok=False)
    rows = load_observations(); t = np.array([r['relative_time_hypothesis_s'] for r in rows])
    y = np.array([r['received_rf_hypothesis_hz']-F0 for r in rows]); train = np.arange(len(t))<23
    preserved = [RF,args.tle,*sorted((ROOT/'src/honeywell_nav').rglob('*.py')),
                 ROOT/'tests/data/orbits/finals2000A.all', ROOT/'tests/data/orbits/Leap_Second.dat',
                 *sorted(p for p in (ROOT/'firmware').rglob('*') if p.suffix in ('.ino','.h','.cpp'))]
    original = {str(p):digest(p) for p in preserved}
    policy = dict(blind=True, reference_access='only after blind_results.json is frozen',
        train_indices=np.flatnonzero(train).tolist(), heldout_indices=np.flatnonzero(~train).tolist(),
        globe_seed_points=args.globe_seeds, seed_lags_s=[-50,0,50], selection='smallest training RMS among converged training-visible candidates; no heldout or reference selection',
        latitude_bounds_deg=[-89.999,89.999],longitude_bounds_deg=[-180,180],
        primary_altitude_envelope_m=[-1000,10000], primary_time_envelope_s=[-60,60],
        altitude_evidence=None, altitude_interpretation='Generic terrestrial envelope only; fixed heights below are hypothetical, not measured.',
        timing_interpretation='Whole-minute capture-note hypothesis; +/-60 s exploration is not a calibrated prior.',
        nuisance='Unconstrained combined frequency offset and linear drift. Separate receiver/transmitter constants are exactly degenerate.',
        weighting='Identity numerical weights in Hz; NOT calibrated total frequency covariance',
        production_admission=False, satellites='Single conditional candidate NORAD43931, protocol ID67; dated association unverified')
    save(out/'policy.json',policy)
    model = PassModel(args.tle); seeds = list(global_seeds(args.globe_seeds))
    fit = Fit(model,t,y,train)
    print('Blind global search...',flush=True)
    trials = multistart(fit,seeds); best = dict(choose(trials))
    exact_check(fit,best)
    table(out/'multistart.csv',trials)
    print('Primary best training RMS',best['train_rms_hz'],flush=True)
    nodrift = Fit(model,t,y,train,drift=False)
    nodrift_trials = multistart(nodrift,seeds); no_drift_best=dict(choose(nodrift_trials))
    exact_check(nodrift,no_drift_best)
    table(out/'constant_frequency_multistart.csv',nodrift_trials)
    starts = sorted([r for r in trials if r['success'] and r['minimum_train_elevation_deg']>=0],key=lambda r:r['train_rms_hz'])
    distinct = []
    for candidate in starts:
        rc = geodetic_to_ecef(*np.deg2rad(parameters(candidate)[:2]),candidate['altitude_m'])
        if all(np.linalg.norm(rc-geodetic_to_ecef(*np.deg2rad(parameters(d)[:2]),d['altitude_m']))>10000 for d in distinct):
            distinct.append(candidate)
    # Fixed-lag profiles expose families that free optimization may slide along.
    profile = []
    profile_seeds = [parameters(r) for r in (starts[:4]+sorted(starts,key=lambda r:r['longitude_deg'])[::max(1,len(starts)//6)])]
    for lag in np.linspace(-60,60,13):
        f = Fit(model,t,y,train,fixed={3:float(lag)})
        rr = choose(multistart(f,profile_seeds)); exact_check(f,rr); rr['scenario']='fixed_UTC_shift'; profile.append(rr)
    for h in [-1,0,1,3,10]:
        f = Fit(model,t,y,train,fixed={2:h})
        rr = choose(multistart(f,profile_seeds)); exact_check(f,rr); rr['scenario']='hypothetical_fixed_altitude'; profile.append(rr)
    for offset in [-10000,-1000,0,1000,10000]:
        f=Fit(model,t,y,train,offset=offset)
        rr=choose(multistart(f,profile_seeds));exact_check(f,rr);rr['scenario']='hypothetical_fixed_combined_offset';profile.append(rr)
    for drift in [False,True]:
        f=Fit(model,t,y,train,drift=drift,bounds=([-89.999,-180,-100,-60],[89.999,180,1000,60]))
        rr=choose(multistart(f,profile_seeds));exact_check(f,rr);rr['scenario']='relaxed_altitude_'+str(drift);profile.append(rr)
    table(out/'sensitivity.csv',profile)
    obs=observability(model,t,parameters(best),train)
    save(out/'observability.json',obs)
    exact=model.predict(t,parameters(best),exact=True)[0]
    interpolated=model.predict(t,parameters(best))[0]
    total,b,d=fit.linear_fit(exact); residual=y-total
    frozen=dict(primary=best, constant_frequency_diagnostic=no_drift_best, distinct_candidates=distinct,
        sensitivity=profile, observability=obs, position_identified=False, position_estimate=None,
        numerical_candidate_only=best, exact_SGP4_vs_spline_max_hz=float(max(abs(exact-interpolated))),
        exact_train_rms_hz=float(np.sqrt(np.mean(residual[train]**2))),
        exact_heldout_rms_hz=float(np.sqrt(np.mean(residual[~train]**2))))
    save(out/'blind_results.json',frozen); blind_hash=digest(out/'blind_results.json')
    # Ground truth first enters HERE, after all blind fits, profiles and SVDs.
    evaluation=evaluate_reference(model,t,y,train,[best,no_drift_best,*distinct,*profile],args.reference)
    save(out/'evaluation.json',evaluation)
    baseline=evaluation['position_conditioned_baseline']
    baseline_prediction=model.predict(t,parameters(baseline),exact=True)[0]+baseline['common_offset_at_train_center_hz']
    table(out/'observations.csv',[dict(observation_id=r['observation_id'],relative_s=float(s),split='train' if tr else 'heldout',
        observed_hz=float(v), blind_prediction_hz=float(p), blind_residual_hz=float(e),
        known_location_baseline_hz=float(bp), navigation_admissible=False)
        for r,s,tr,v,p,e,bp in zip(rows,t,train,y,total,residual,baseline_prediction)])
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(11,8),sharex=True,layout='constrained')
    for mask,label in [(train,'training'),(~train,'chronological heldout')]:
        axes[0].scatter(t[mask],y[mask],s=18,label=label)
        axes[1].scatter(t[mask],residual[mask],s=18,label=label)
    axes[0].plot(t,total,label='blind candidate');axes[0].plot(t,baseline_prediction,'--',label='known-location diagnostic')
    axes[0].set(ylabel='Received minus nominal (Hz)',title='Real RF / candidate orbit; position NOT uniquely established')
    axes[1].axhline(0,color='gray');axes[1].set(xlabel='Seconds from provisional recording start',ylabel='Blind residual (Hz)')
    for ax in axes:ax.legend();ax.grid(alpha=.2)
    fig.savefig(out/'doppler_fit.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(15,4),layout='constrained')
    visible=[r for r in trials if r['minimum_train_elevation_deg']>=0]
    scatter=axes[0].scatter([r['longitude_deg'] for r in visible],[r['latitude_deg'] for r in visible],
        c=[r['train_rms_hz'] for r in visible],s=20);fig.colorbar(scatter,ax=axes[0],label='Training RMS Hz')
    axes[0].scatter([evaluation['reference_longitude_deg']],[evaluation['reference_latitude_deg']],marker='x',color='red',label='withheld reference');axes[0].legend()
    axes[0].set(xlabel='Longitude (deg)',ylabel='Latitude (deg)',title='Global multistart outcomes')
    pr=[r for r in profile if r['scenario']=='fixed_UTC_shift']
    axes[1].plot([r['lag_s'] for r in pr],[r['train_rms_hz'] for r in pr],'.-',label='train')
    axes[1].plot([r['lag_s'] for r in pr],[r['heldout_rms_hz'] for r in pr],'.-',label='holdout');axes[1].legend()
    axes[1].set(xlabel='Fixed UTC shift (s)',ylabel='Profile RMS (Hz)',title='Position and clock re-fitted')
    axes[2].semilogy(np.arange(1,8),np.maximum(obs['expanded_singular_values'],1e-15),'o-')
    axes[2].set(xlabel='Singular index',ylabel='Scaled sensitivity (unit-Hz weights)',title='Includes exact RX/TX null direction')
    fig.savefig(out/'ambiguity_observability.png',dpi=150);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4),layout='constrained')
    axes[0].plot([r['lag_s'] for r in pr],[r['latitude_deg'] for r in pr],'o-')
    axes[0].set(xlabel='Fixed UTC shift (s)',ylabel='Fitted latitude (deg)',title='Timing / position family; no reference prior')
    for field,label in [('exact_train_rms_hz','training'),('exact_heldout_rms_hz','holdout')]:
        vals=np.array([r[field] for r in pr]); axes[1].plot([r['lag_s'] for r in pr],vals-vals.min(),'o-',label=label)
    axes[1].set(xlabel='Fixed UTC shift (s)',ylabel='RMS minus profile minimum (Hz)',title='Exact SGP4 validation of final profile points');axes[1].legend()
    fig.savefig(out/'timing_position_family.png',dpi=150);plt.close(fig)
    if any(digest(Path(p))!=h for p,h in original.items()):raise RuntimeError('original input/module changed')
    if digest(out/'blind_results.json')!=blind_hash:raise RuntimeError('blind result mutated after evaluation')
    summary=dict(assessment='INCONCLUSIVE', unique_position_recovery='NOT DEMONSTRATED',
        navigation_admissible=False, estimated_position=None, position_covariance=None,
        primary_candidate=best, reference_evaluation=evaluation['candidate_errors'][0],
        exact_train_rms_hz=frozen['exact_train_rms_hz'],exact_heldout_rms_hz=frozen['exact_heldout_rms_hz'],
        independently_justified_altitude_constraint=None, independent_UTC_calibration=None,
        number_distinct_10km_candidates=len(distinct), primary_starts=len(trials),
        minimum_additional_evidence='Independent absolute UTC and calibrated RX/measurement covariance plus dated NORAD association; independent height helps but is absent. Add a pass or satellite with a materially different orbit-plane/LOS history and supported transmitter priors, then demonstrate nuisance-projected position rank and reject alternative solutions. No universal satellite count guarantees recovery.',
        frozen_blind_results_sha256=blind_hash, input_and_navigation_module_sha256=original,
        script_sha256=digest(Path(__file__)), all_original_hashes_preserved=True,
        selected_tle_sha256=model.record.sha256,predictive_EOP=True,
        eop_sha256=model.frames.eop_sha256,leap_sha256=model.frames.leap_sha256)
    save(out/'summary.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k!='input_and_navigation_module_sha256'},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tle',type=Path,default=Path('C:/Users/vardh/Downloads/norad_43931_oct29_31_2026.txt'))
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--globe-seeds',type=int,default=48)
    p.add_argument('--reference',type=Path,default=ROOT/'docs/real_iridium_orbit_comparison/run_v2/summary.json')
    a=p.parse_args()
    if a.globe_seeds<12:p.error('at least 12 globe seeds required')
    run(a)
