"""Plot existing C++ audit CSVs and original exported measurement times only."""
import csv
import sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

audit = Path(sys.argv[1]).resolve()
recording = Path(sys.argv[2]).resolve()


def read(path):
    with path.open(newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


tracks = read(audit / 'track_summary.csv')
first = {r['norad_id']: float(r['first_qualified_time_s'])/60
         for r in read(audit / 'first_qualification.csv') if r['scenario']=='3sat_rms_100'}
observations = read(recording / 'channel3_doppler_observations.csv')
scenarios = {r['scenario']:r for r in read(audit / 'scenario_summary.csv')}
plt.rcParams.update({'font.size':10, 'axes.grid':True, 'grid.alpha':.2,
                     'axes.spines.top':False, 'axes.spines.right':False})
fig, axes = plt.subplots(2,1,figsize=(13,9))
ax=axes[0]
colors={'43479':'#009E73','43249':'#0072B2','43480':'#D55E00'}
order=['43479','43249','43480']
by_id={r['norad_id']:r for r in tracks}
for y,sid in enumerate(order):
    r=by_id[sid]
    times=[float(o['time_s'])/60 for o in observations if o['norad_id']==sid]
    ax.scatter(times,[y]*len(times),s=10,color=colors[sid],label='Usable, confirmed Channel 3' if y==0 else None)
    ax.scatter([float(r['first_IRA_seed_available_s'])/60],[y+.14],marker='D',s=50,color='#666666',label='First IRA identity candidate' if y==0 else None)
    ax.scatter([float(r['first_confirmed_seed_available_s'])/60],[y+.14],marker='s',s=45,color='black',label='Identity confirmed' if y==0 else None)
    ax.scatter([first[sid]],[y-.14],marker='*',s=150,color=colors[sid],edgecolor='black',linewidth=.5,label='First calibration qualification (100 Hz RMS)' if y==0 else None)
ax.axvline(606.95564920948618/60,color='#555555',ls='--',label='Recorded two-satellite freeze: 10:06.956')
ax.set(yticks=range(3),yticklabels=order,xlim=(0,15),ylim=(2.5,-.5),xlabel='Minutes from capture start',ylabel='NORAD satellite',
       title='Usable tracks arrived at different times; the early satellite ended before the later pair')
ax.legend(loc='upper center',bbox_to_anchor=(.5,-.22),ncol=2,fontsize=8)
ax=axes[1]
cases=[('2sat_recorded_thresholds','Recorded: 30 points, RMS 10000 Hz'),
       ('2sat_rms_100','RMS 100 Hz'),('2sat_rms_50','RMS 50 Hz'),
       ('2sat_points_20','20 points; other requirements unchanged'),
       ('2sat_span_10','10-second minimum total span'),
       ('2sat_relaxed_counts_span','20 points, 5 training / 5 holdout, shorter spans'),
       ('2sat_rms_25','RMS 25 Hz'),('2sat_window_60','60-second rolling window')]
for y,(name,label) in enumerate(cases):
    value=float(scenarios[name]['freeze_time_s'])/60
    ax.plot([0,value],[y,y],color='#dddddd',lw=2)
    ax.scatter([value],[y],color='#0072B2',s=40)
    ax.text(value+.03,y,f"{float(scenarios[name]['freeze_time_s']):.3f} s",va='center',fontsize=8)
ax.set(yticks=range(len(cases)),yticklabels=[v[1] for v in cases],xlim=(9.7,11.3),
       xlabel='Freeze time (minutes from capture start)',title='Two-satellite counterfactuals: relaxing thresholds does not recover the preceding eight minutes')
ax.invert_yaxis()
fig.suptitle('Calibration threshold audit | all 27 three-satellite scenarios had no transition',fontsize=14)
fig.text(.5,.012,'Offline qualification diagnostics only. Live settings, original IQ and EKF algorithms were not changed.',ha='center',fontsize=9)
fig.tight_layout(rect=(0,.035,1,.95),h_pad=3)
fig.savefig(audit/'calibration_threshold_review.png',dpi=180)
print(audit/'calibration_threshold_review.png')
