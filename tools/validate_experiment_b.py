"""Run the read-only Experiment B replay and write diagnostics to --output."""
import argparse
import csv
import json
from pathlib import Path

from stage97_common import ROOT, TLE, FS, F0, TUNER, SOURCES, FULL, FrequencyFit
from stage97_common import data, digest, estimator_alternatives, model, parameters
from run_stage98_rtlsdr import EXPECTED, FIVE_ARCHIVE, FIVE_MEMBER
from honeywell_nav.frames import geodetic_to_ecef
from scipy.interpolate import CubicSpline
import numpy as np

C = 299792458
CATALOG = ROOT / 'docs/stage96_constellation'


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def scores(residual, train):
    return {part: dict(n=int(mask.sum()), rms_hz=rms(residual[mask]),
                       mean_hz=float(np.mean(residual[mask])))
            for part, mask in [('train', train), ('holdout', ~train)] if mask.any()}


def signed_doppler(position, velocity, receiver, carrier=F0):
    delta = position - receiver
    los = delta / np.linalg.norm(delta, axis=-1, keepdims=True)
    return -carrier / C * np.sum(los * velocity, axis=-1)


def nuisance(t, residual, train, slope=False):
    design = np.ones((len(t), 1))
    if slope:
        design = np.column_stack((design, t - np.mean(t[train])))
    coef = np.linalg.lstsq(design[train], residual[train], rcond=None)[0]
    return residual - design @ coef


def covariance_diagnostic(t, residual, train):
    # Fixed shape grid. Fit only marginal scale on training and score the
    # held-out joint marginal without updating the fit or conditioning on it.
    if train.sum() < 5 or (~train).sum() < 2:
        return None
    distances = np.abs(t[:, None] - t)
    candidates = []
    for tau in [0, 2, 10, 30, 90]:
        corr = np.eye(len(t)) if not tau else .25 * np.eye(len(t)) + .75 * np.exp(-distances / tau)
        r = residual[train]
        train_corr = corr[np.ix_(train, train)]
        scale = float(r @ np.linalg.solve(train_corr, r) / len(r))
        if scale <= 0:
            continue
        row = dict(tau_s=tau, marginal_sigma_hz=np.sqrt(scale))
        for label, mask in [('train', train), ('holdout', ~train)]:
            cov = scale * corr[np.ix_(mask, mask)]
            e = residual[mask]
            row[label + '_nll_per_packet'] = float(
                (.5 * (len(e) * np.log(2 * np.pi) + np.linalg.slogdet(cov)[1]
                        + e @ np.linalg.solve(cov, e))) / len(e))
        candidates.append(row)
    return dict(candidates=candidates, chosen=min(candidates, key=lambda x: x['train_nll_per_packet'])['tau_s']) if candidates else None


def lag_summary(t, e):
    pairs = []
    for lo, hi in [(0, 5), (5, 20), (20, 60), (60, 150), (150, 600)]:
        i, j = np.triu_indices(len(t), 1)
        keep = (t[j] - t[i] >= lo) & (t[j] - t[i] < hi)
        a, b = e[i[keep]], e[j[keep]]
        corr = float(np.corrcoef(a, b)[0, 1]) if len(a) >= 4 and np.std(a) and np.std(b) else None
        pairs.append(dict(lag_s=[lo, hi], pairs=len(a), correlation=corr))
    return pairs


def association(grid, t, y, train, p, receiver, up):
    ids, pos, vel = grid
    output = []
    # Shared epochs for all candidates. The frozen RF epoch is a separate
    # diagnostic scenario, alongside the nominal minute and the survey grid.
    for shift in sorted(set([-60., -40., -20., 0., 20., 40., 60., float(p[3])])):
        xyz, speed = pos(t + shift), vel(t + shift)
        predictions = signed_doppler(xyz, speed, receiver)
        for j, norad in enumerate(ids):
            e = y - predictions[:, j]
            visible = ((xyz[:, j] - receiver) @ up) > 0
            output.append(dict(norad=int(norad), shift_s=shift,
                               below_horizon_train=int(sum(train & ~visible)),
                               below_horizon_holdout=int(sum(~train & ~visible)),
                               raw=scores(e, train),
                               constant=scores(nuisance(t, e, train), train),
                               linear=scores(nuisance(t, e, train, slope=True), train)))
    return output


def run(out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    out.mkdir(parents=True, exist_ok=True)
    blind_path = ROOT / 'docs/stage97_static_release/blind_results.json'
    blind = json.loads(blind_path.read_text())
    coords = json.loads((CATALOG / 'associations.json').read_text())
    iq = json.loads((ROOT / 'docs/stage98/IQ_integrity.json').read_text())
    metadata = json.loads((ROOT / 'docs/stage97_timing/capture_metadata_evidence.json').read_text())
    with (CATALOG / 'candidate_rankings.csv').open(newline='') as f:
        coordinate_rankings = list(csv.DictReader(f))
    provenance = dict(nominal_fs_hz=FS, nominal_tuner_hz=TUNER, nominal_carrier_hz=F0,
                      iq_format='unsigned 8-bit interleaved IQ', timing=metadata,
                      TLE_path=str(TLE), TLE_sha256=digest(TLE),
                      upstream_sha256={str(path.relative_to(ROOT)): digest(path) for path in
                                       [blind_path, *SOURCES.values(), *FULL.values()]})
    results = dict(provenance=provenance, sessions={})
    for session, frozen in blind.items():
        rows, t, rf, train = data(session)
        y = rf - F0
        m = model(session, rows)
        primary = frozen['primary']
        p = parameters(primary)
        g, _, xyz, vel, receiver = m.predict(t, p, exact=True)
        assert np.allclose(g, signed_doppler(xyz, vel, receiver), atol=1e-7, rtol=0)
        up = receiver - geodetic_to_ecef(*np.deg2rad(p[:2]), p[2] * 1000 - 1)
        full = [json.loads(line) for line in FULL[session].read_text().splitlines()]
        src = str(FIVE_ARCHIVE.relative_to(ROOT)) + ' :: ' + FIVE_MEMBER if session == 'five_minute' else 'capture_ira_10min-002.iq'
        result = dict(raw_source=src, iq={key: iq[session][key] for key in
                      ['bytes', 'complex_samples', 'nominal_duration_s', 'sha256']},
                      strict_source=str(SOURCES[session].relative_to(ROOT)),
                      full_source=str(FULL[session].relative_to(ROOT)), full_rows=len(full),
                      strict_rows=len(rows), primary=primary, model_scores={}, tracks={})
        assert result['iq']['sha256'] == EXPECTED[session]
        for mode, fit_row in frozen['models'].items():
            fit = FrequencyFit(m, t, y, train, mode=mode)
            geometry = m.predict(t, parameters(fit_row), exact=True)[0]
            estimate, _, _ = fit.linear_fit(geometry)
            result['model_scores'][mode] = dict(geometry=scores(y - geometry, train),
                                                nuisance=scores(y - estimate, train))
            if mode == primary['model']:
                fitted, selected_fit = estimate, fit
        residual = y - fitted
        coefficients = selected_fit.coefficients(g)
        alternatives = estimator_alternatives(session, rows)
        pairs = [[i, j] for i in range(len(t)) for j in range(i + 1, len(t))
                 if m.internal_ids[i] != m.internal_ids[j] and t[j] - t[i] <= 5]
        result['cross_track_pairs_within_5s'] = dict(
            train=sum(bool(train[i] and train[j]) for i, j in pairs),
            holdout=sum(bool(not train[i] and not train[j]) for i, j in pairs),
            mixed=sum(bool(train[i] != train[j]) for i, j in pairs),
            total=len(pairs))
        result['cross_track_pair_rows'] = [
            dict(ids=[int(m.internal_ids[k]) for k in (i, j)], separation_s=float(t[j] - t[i]),
                 residual_hz=residual[[i, j]].tolist(), train=train[[i, j]].tolist())
            for i, j in pairs]
        state = vel / np.linalg.norm(vel, axis=1, keepdims=True)
        perturbed = {name: m.predict(t, p + change, exact=True)[0] for name, change in {
            'epoch_plus_1s': [0, 0, 0, 1], 'epoch_minus_1s': [0, 0, 0, -1],
            'latitude_plus_0.01deg': [.01, 0, 0, 0], 'longitude_plus_0.01deg': [0, .01, 0, 0],
            'height_plus_100m': [0, 0, .1, 0]}.items()}
        perturbed.update(along_velocity_position_plus_1km=signed_doppler(xyz + 1000 * state, vel, receiver),
                         along_velocity_speed_plus_1mps=signed_doppler(xyz, vel + state, receiver),
                         transmit_plus_one_channel=signed_doppler(xyz, vel, receiver, F0 + 41666.6666667) + 41666.6666667,
                         observed_common_bias_equivalent_minus_10hz=g + 10)
        sensitivity = {name: (prediction - g, y - selected_fit.linear_fit(prediction)[0])
                       for name, prediction in perturbed.items()}
        with np.load(CATALOG / (session + '_geometry.npz'), allow_pickle=False) as a:
            grid = (a['norad_ids'], CubicSpline(a['times_s'], a['position_m'], extrapolate=False),
                    CubicSpline(a['times_s'], a['velocity_mps'], extrapolate=False))
        ids = sorted(set(m.internal_ids))
        fig, axes = plt.subplots(len(ids), 5, figsize=(21, 3.5 * len(ids)), squeeze=False, layout='constrained')
        for row_axes, sid in zip(axes, ids):
            mask = m.internal_ids == sid
            tt, yy, tr, e = t[mask], y[mask], train[mask], residual[mask]
            norad = m.norad_for_id[sid]
            ranking = association(grid, tt, yy, tr, p, receiver, up)
            coordinate = [r for r in coordinate_rankings
                          if r['session'] == session and int(r['internal_id']) == sid]
            visible = [r for r in ranking if r['below_horizon_train'] == 0]
            by_candidate = {}
            for r in sorted(visible, key=lambda a: a['constant']['train']['rms_hz']):
                by_candidate.setdefault(r['norad'], r)
            station = ids.index(sid)
            quality = [a for a in alternatives if a['internal_id'] == sid]
            centered = tt - tt.mean()
            max_index = int(np.argmax(np.abs(e)))
            identity = ('Unresolved; coordinate-favored hypothesis only' if len(tt) == 2
                        else 'Conditionally validated by coordinate evidence')
            track = dict(assigned_norad=int(norad), coordinate_evidence=coords[session]['tracks'][str(sid)],
                         coordinate_top_three=coordinate[:3], association=ranking,
                         training_ranked_visible=list(by_candidate.values()),
                         geometry=scores(yy - g[mask], tr), nuisance=scores(e, tr),
                         nuisance_intercept_hz=coefficients[station],
                         nuisance_slope_hz_per_s=coefficients[-1] if primary['model'] == 'M1'
                         else coefficients[len(ids) + station],
                         residual_full_span_slope_hz_per_s=float(centered @ e / (centered @ centered)),
                         largest_absolute_residual=dict(nominal_s=float(tt[max_index]), hz=float(e[max_index]),
                                                        train=bool(tr[max_index])),
                         gaps_s=np.diff(tt).tolist(), lag=lag_summary(tt, e),
                         covariance_candidate=covariance_diagnostic(tt, e, tr),
                         estimator=quality,
                         sensitivities={name: dict(geometry_change_rms_hz=rms(delta[mask]),
                                                    geometry_change_max_hz=float(max(abs(delta[mask]))),
                                                    nuisance_refit=scores(after[mask], tr))
                                        for name, (delta, after) in sensitivity.items()},
                         samples=[dict(id=r['observation_id'], index=r['integration_epoch_complex_sample'],
                                       nominal_s=float(t[i]), train=bool(train[i]),
                                       observed_offset_hz=float(y[i]), geometry_hz=float(g[i]),
                                       nuisance_prediction_hz=float(fitted[i]), residual_hz=float(residual[i]))
                                  for i, r in enumerate(rows) if mask[i]],
                         identity_status=identity,
                         epoch_status='Unresolved absolute UTC and continuity',
                         covariance_admitted=None, navigation_admitted=False)
            result['tracks'][str(sid)] = track
            cart, ax, doppler, res, lag = row_axes
            top = coordinate[:3]
            cart.bar([r['norad_id'] for r in top], [float(r['position_RMS_km']) for r in top],
                     color=['tab:blue', '0.6', '0.6'])
            cart.set(title=f'ID {sid} · packet coordinates', ylabel='State RMS (km)', yscale='log')
            displayed = list(by_candidate.values())[:6]
            assigned = by_candidate.get(norad)
            if assigned and assigned not in displayed:
                displayed.append(assigned)
            if displayed:
                ax.bar([str(r['norad']) for r in displayed], [r['constant']['train']['rms_hz'] for r in displayed],
                       color=['tab:blue' if r['norad'] == norad else '0.6' for r in displayed])
                ax.tick_params(axis='x', labelrotation=35)
            ax.set(title=f'ID {sid} · RF candidate training', ylabel='Constant-only RMS (Hz)')
            doppler.plot(tt, g[mask], label='Geometry')
            doppler.plot(tt, fitted[mask], label='Nuisance fit')
            doppler.scatter(tt, yy, s=14, color='black', label='Observed')
            doppler.set(title=f'Assigned NORAD {norad}', ylabel='Carrier-relative Hz', xlabel='Nominal seconds')
            doppler.legend(fontsize=8)
            res.axhline(0, color='0.6')
            res.scatter(tt[tr], e[tr], label='Train')
            res.scatter(tt[~tr], e[~tr], label='Holdout')
            res.set(title='Nuisance residual', ylabel='Hz', xlabel='Nominal seconds')
            if (~tr).any():
                res.legend(fontsize=8)
            for k, b in enumerate(track['lag']):
                if b['correlation'] is not None:
                    lag.bar(k, b['correlation'])
            lag.set_xticks(range(len(track['lag'])),
                           [f"{v['lag_s'][0]}–{v['lag_s'][1]}\n(n={v['pairs']})" for v in track['lag']],
                           fontsize=8)
            lag.set(title='Residual pairs by elapsed lag', xlabel='Lag (s)', ylabel='Pearson r', ylim=(-1, 1))
        fig.savefig(out / (session + '_diagnostics.png'), dpi=150)
        plt.close(fig)
        results['sessions'][session] = result
    (out / 'results.json').write_text(json.dumps(results, indent=2, allow_nan=False) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/experiment_b_validation')
    run(parser.parse_args().output)
