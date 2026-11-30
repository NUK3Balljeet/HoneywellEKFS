"""Render C++ analysis CSVs; no fitting, EKF, or measurement processing here."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse

ROOT = Path(sys.argv[1]).resolve()
OUT = ROOT / 'plots'
OUT.mkdir(exist_ok=True)


def rows(name):
    with (ROOT / name).open(newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def col(data, key, scale=1):
    return [float(r[key]) * scale for r in data]


metrics = {r['metric']: float(r['value']) for r in rows('metrics.csv')}
pos = rows('position_trace.csv')
obs = rows('measurement_diagnostics.csv')
paths = rows('diagnostic_trajectories.csv')
freeze = metrics['calibration_end_s'] / 60
end = metrics['saved_duration'] / 60
satellites = sorted({r['norad_id'] for r in obs})
calibration_data = rows('transmitter_calibration_observations.csv')
if (ROOT / 'additional_transmitter_calibration_observations.csv').exists():
    calibration_data += rows('additional_transmitter_calibration_observations.csv')
calibration_ids = sorted({r['norad_id'] for r in calibration_data})
palette = ['#0072B2', '#D55E00', '#009E73', '#CC79A7', '#E69F00', '#56B4E9']
colors = {sid: palette[i % len(palette)] for i, sid in enumerate(sorted(set(satellites + calibration_ids)))}
plt.rcParams.update({'font.size': 10, 'axes.grid': True, 'grid.alpha': .25,
                     'figure.facecolor': 'white', 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.formatter.useoffset': False})


def phase(ax):
    ax.axvspan(0, freeze, color='#eeeeee', zorder=0, label='Calibration: no EKF positions')
    ax.axvline(freeze, color='gray', ls='--', lw=1)
    ax.set_xlim(0, end)
    ax.set_xlabel('Minutes from capture start')


def save(fig, name, title):
    fig.suptitle(title, fontsize=14)
    fig.text(.5, .012, 'Known site was used to calibrate the frozen offsets; this is not an independent unknown-site accuracy test.',
             ha='center', fontsize=8, color='#444444')
    fig.tight_layout(rect=(0, .035, 1, .96))
    fig.savefig(OUT / name, dpi=180)
    plt.close(fig)
    print(name)


t = col(pos, 'time_s', 1/60)
fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
for ax, key, ref, seed, label in [
    (axes[0], 'latitude_deg', metrics['reference_latitude_deg'], metrics['initial_latitude_deg'], 'Latitude (degrees north)'),
    (axes[1], 'longitude_deg', metrics['reference_longitude_deg'], metrics['initial_longitude_deg'], 'Longitude (degrees east)')]:
    phase(ax)
    ax.plot(t, col(pos, key), color='#0072B2', lw=1.6, label='Recorded EKF estimate')
    ax.axhline(ref, color='#009E73', lw=1.5, label='Declared antenna / calibration site')
    ax.axhline(seed, color='gray', ls=':', label='Initial guess')
    ax.set_ylabel(label)
    ax.ticklabel_format(axis='y', style='plain', useOffset=False)
axes[0].legend(loc='upper left', fontsize=8)
save(fig, '01_latitude_longitude.png', f'Latitude and longitude | {end:g}-minute capture, navigation starts at {metrics["navigation_first_s"]:.1f} s')

fig, axes = plt.subplots(1, 2, figsize=(13, 6))
ax = axes[0]
ax.plot(col(pos, 'east_error_m'), col(pos, 'north_error_m'), color='#555555', lw=1, alpha=.5)
scatter = ax.scatter(col(pos, 'east_error_m'), col(pos, 'north_error_m'), c=t, cmap='viridis', s=9)
fig.colorbar(scatter, ax=ax, label='Minutes from capture start')
ax.scatter([0], [0], marker='*', color='#009E73', s=140, label='Declared site', zorder=5)
ax.scatter([float(pos[0]['east_error_m'])], [float(pos[0]['north_error_m'])], marker='s', color='black', s=45, label='First EKF output')
ax.scatter([float(pos[-1]['east_error_m'])], [float(pos[-1]['north_error_m'])], marker='x', color='#D55E00', s=70, label='Final EKF output')
ax.add_patch(Ellipse((float(pos[-1]['east_error_m']), float(pos[-1]['north_error_m'])),
                    2*metrics['final_conditional_major_sigma_m'], 2*metrics['final_conditional_minor_sigma_m'],
                    angle=metrics['final_conditional_ellipse_angle_deg'], fill=False, color='#D55E00', ls='--',
                    label='Final model covariance: 1-sigma axes'))
ax.set(xlabel='East error (m)', ylabel='North error (m)', title='Local horizontal trajectory', aspect='equal')
ax.autoscale_view()
ax.legend(fontsize=8)
ax = axes[1]
phase(ax)
ax.plot(t, col(pos, 'horizontal_error_m'), color='#0072B2', label='Horizontal error')
ax.axhline(metrics['initial_horizontal_error'], color='gray', ls=':', label=f'Initial guess: {metrics["initial_horizontal_error"]:.0f} m')
ax.scatter([metrics['minimum_error_time_s']/60], [metrics['minimum_horizontal_error']], marker='o', color='#009E73', label=f'Closest: {metrics["minimum_horizontal_error"]:.0f} m')
ax.set(ylabel='Horizontal error (m)', title='Horizontal error over time')
ax.legend(fontsize=8)
save(fig, '02_horizontal_error.png', f'Position error | {metrics["initial_horizontal_error"]:.0f} m initially, {metrics["minimum_horizontal_error"]:.0f} m closest, {metrics["final_horizontal_error"]:.0f} m finally')

fig, axes = plt.subplots(4, 1, figsize=(13, 12), sharex=True)
for sid in satellites:
    data = [r for r in obs if r['norad_id'] == sid]
    accepted = [r for r in data if r['recorded_accepted'] == '1']
    axes[0].scatter(col(data, 'time_s', 1/60), col(data, 'measured_doppler_hz'), s=9, color=colors[sid], label=f'NORAD {sid}')
    axes[1].scatter(col(accepted, 'time_s', 1/60), col(accepted, 'prior_residual_hz'), s=9, color=colors[sid])
    axes[2].scatter(col(accepted, 'time_s', 1/60), col(accepted, 'reference_apparent_receiver_ppm_after_tx'), s=7,
                    color=colors[sid], alpha=.4, label=f'At known site, after frozen offset: {sid}')
rejected = [r for r in obs if r['recorded_accepted'] == '0']
axes[1].scatter(col(rejected, 'time_s', 1/60), col(rejected, 'prior_residual_hz'), color='red', marker='x', s=60, label=f'Rejected ({len(rejected)})')
axes[1].set_yscale('symlog', linthresh=100)
for ax, key, sigma, label in [(axes[2], 'epsilon_ppm', 'sigma_epsilon_ppm', 'EKF fractional frequency state (ppm)'),
                               (axes[3], 'drift_ppm_s', 'sigma_drift_ppm_s', 'EKF drift state (ppm/s)')]:
    values = col(pos, key)
    widths = col(pos, sigma)
    ax.plot(t, values, color='black', lw=1.4, label=label)
    ax.fill_between(t, [v-w for v,w in zip(values,widths)], [v+w for v,w in zip(values,widths)], color='gray', alpha=.2, label='Logged model 1-sigma')
axes[0].set_ylabel('Measured RF - nominal (Hz)')
axes[1].set_ylabel('Prior predicted - measured (Hz)')
axes[2].set_ylabel('Fractional frequency (ppm)')
axes[3].set_ylabel('Fractional drift (ppm/s)')
for ax in axes:
    ax.set_xlim(freeze-.08, end)
    ax.legend(loc='best', fontsize=8)
axes[3].set_xlabel('Minutes from capture start')
save(fig, '03_doppler_and_oscillator.png', 'Doppler and oscillator states | frequency bias depends on the frozen offset convention')

fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
for ax, cases in [(axes[0], ['current','q_0','q_0.01','q_0.1','q_10']),
                   (axes[1], ['current','p0_0.01','p0_0.1','p0_10'])]:
    for case in cases:
        data = [r for r in paths if r['trial'] == case]
        ax.plot(col(data, 'time_s', 1/60), col(data, 'horizontal_error_m'), lw=1.8 if case=='current' else 1.1,
                label='Recorded settings' if case=='current' else case.replace('q_', 'Oscillator Q x').replace('p0_', 'Oscillator P0 x'))
    ax.axhline(metrics['initial_horizontal_error'], ls=':', color='gray', label='Initial error')
    ax.set_ylabel('Horizontal error (m)')
    ax.legend(fontsize=8)
axes[0].set_title('Change oscillator process noise only')
axes[1].set_title('Change initial oscillator covariance block only')
axes[1].set_xlabel('Minutes from capture start')
save(fig, '04_oscillator_sensitivity.png', 'Offline sensitivity | same saved measurements and frozen offsets; settings were not deployed')

callback = rows('callback_timeline.csv')
clock = rows('clock_monitor.csv')
fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
axes[0].plot(col(callback, 'time_s', 1/60), col(callback, 'delivery_excess_ms'), lw=.7)
axes[0].set_ylabel('Relative delivery excess (ms)')
axes[0].set_title('Host delivery relative to first callback and nominal sample rate')
axes[1].plot(col(clock, 'time_s', 1/60), col(clock, 'persistent_disagreement_ms'), lw=.8)
axes[1].set_ylabel('Persistent disagreement (ms)')
axes[1].set_title(f'Maximum {metrics["clock_monitor_max_disagreement_ms"]:.2f} ms. Absolute UTC / ADC continuity not certified.')
axes[2].plot(col(callback, 'time_s', 1/60), col(callback, 'utc_minus_monotonic_elapsed_us'), lw=.7)
axes[2].set_ylabel('UTC minus monotonic elapsed (us)')
for ax in axes:
    phase(ax)
save(fig, '05_timing_diagnostics.png', 'Timing diagnostics | no recorded delivery-monitor fault')

proc = rows('processing_windows.csv')
fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True)
for key, label in [('worker_mean_ms', 'Total worker'), ('packet_mean_ms', 'Packet decoder'),
                   ('frequency_mean_ms', 'Frequency estimation'), ('navigation_mean_ms', 'Orbit / navigation')]:
    axes[0].plot(col(proc, 'time_s', 1/60), col(proc, key), label=label)
axes[0].axhline(131072/2024000*1000, color='gray', ls=':', label='Nominal full-block reception interval')
axes[0].set_ylabel('30-second mean per block (ms)')
axes[0].legend(fontsize=8)
axes[1].plot(col(proc, 'time_s', 1/60), col(proc, 'worker_fraction', 100))
axes[1].set_ylabel('Worker / received time (%)')
axes[2].plot(col(proc, 'time_s', 1/60), col(proc, 'maximum_lag_ms'))
axes[2].set_ylabel('30-second maximum lag (ms)')
for ax in axes:
    phase(ax)
save(fig, '06_processing_diagnostics.png', f'Processing diagnostics | maximum processing lag {metrics["maximum_processing_lag"]*1000:.1f} ms')

cal = calibration_data
validation = rows('transmitter_calibration_validation.csv')
stage = rows('stage_timeline.csv')
fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True)
for sid in calibration_ids:
    data = [r for r in cal if r['norad_id']==sid]
    axes[0].scatter(col(data, 'time_s', 1/60), col(data, 'apparent_effective_offset_hz'), s=9, color=colors[sid], label=sid)
    valid = [r for r in data if float(r['holdout_points'])>=10 and float(r['training_rms_hz'])>0 and float(r['holdout_rms_hz'])>0]
    axes[1].plot(col(valid, 'time_s', 1/60), col(valid, 'holdout_rms_hz'), color=colors[sid], marker='.', markersize=3, label=f'{sid}: holdout RMS')
    axes[1].plot(col(valid, 'time_s', 1/60), col(valid, 'training_rms_hz'), color=colors[sid], ls=':', alpha=.7)
for threshold in (100,2000,10000):
    axes[1].axhline(threshold, color='gray', ls='--', lw=.7)
    axes[1].text(.1, threshold, f'{threshold} Hz', fontsize=8, va='bottom')
axes[0].set_ylabel('Apparent effective offset (Hz)')
axes[0].legend(title='NORAD', fontsize=8)
axes[1].set_yscale('log')
axes[1].set_ylabel('Training / holdout RMS (Hz)')
axes[1].legend(fontsize=8)
qualified = [r for r in stage if r['qualified']]
axes[2].step(col(qualified, 'time_s', 1/60), col(qualified, 'qualified'), where='post', color='#0072B2')
axes[2].set(ylabel='Qualified / frozen satellites', yticks=range(len(set(calibration_ids + satellites))+1))
axes[2].set_title('Recent qualification before transition; frozen table count afterwards', fontsize=10)
for ax in axes:
    phase(ax)
save(fig, '07_calibration_and_satellites.png', f'Calibration | recorded startup freeze at {metrics["calibration_end_s"]:.3f} s; offline RMS comparisons in CSV')

fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
for ax, cases in [(axes[0], ['current','without_tx','without_tx_gauge_matched']),
                   (axes[1], ['current'] + ['satellite_' + sid for sid in satellites])]:
    for case in cases:
        data = [r for r in paths if r['trial']==case]
        labels = {'current':'Recorded: both satellites + frozen offsets', 'without_tx':'No offsets, same startup bias',
                  'without_tx_gauge_matched':'No offsets, startup common frequency shift matched'}
        labels.update({'satellite_' + sid: 'NORAD ' + sid + ' only' for sid in satellites})
        ax.plot(col(data, 'time_s', 1/60), col(data, 'horizontal_error_m'), label=labels[case])
    ax.axhline(metrics['initial_horizontal_error'], color='gray', ls=':')
    ax.set_ylabel('Horizontal error (m)')
    ax.legend(fontsize=8)
axes[1].set_xlabel('Minutes from capture start')
save(fig, '08_transmitter_correction_comparison.png', 'Offline counterfactuals | endpoint comparisons are not independent accuracy validation')
