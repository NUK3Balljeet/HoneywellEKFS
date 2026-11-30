"""Render original reception events and C++ overlap/qualification outputs."""
import csv
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as dates

record = Path(sys.argv[1]).resolve()
audit = Path(sys.argv[2]).resolve()


def read(name):
    with (audit / name).open(newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


with (record / 'capture.metadata.json').open() as f:
    meta = json.load(f)
base = datetime.fromtimestamp(meta['utc_anchor_ns']/1e9, timezone(timedelta(hours=-6)))


def clock(t):
    return base + timedelta(seconds=float(t))


summary = sorted(read('satellite_summary.csv'), key=lambda r: float(r['first_C3_s']))
events = read('reception_events.csv')
qualified = read('qualified_intervals.csv')
timeline = read('reception_timeline.csv')
plt.rcParams.update({'font.size': 10, 'axes.grid': True, 'grid.alpha': .2,
                     'axes.spines.top': False, 'axes.spines.right': False})
fig, axes = plt.subplots(2, 1, figsize=(14, 9), sharex=True, gridspec_kw={'height_ratios':[2,1]})
for y,row in enumerate(summary):
    sid = row['norad_id']
    ira = [r for r in events if r['causal_norad_id']==sid and r['source']=='IRA_USABLE_HEADER']
    c3 = [r for r in events if r['causal_norad_id']==sid and r['source']=='CONFIRMED_C3']
    axes[0].scatter([clock(r['reception_time_s']) for r in ira], [y]*len(ira), marker='|', s=70, color='#999999', label='IRA, confirmed identity' if y==0 else None)
    axes[0].scatter([clock(r['reception_time_s']) for r in c3], [y+.12]*len(c3), s=5, color='#0072B2', label='Usable confirmed Channel 3' if y==0 else None)
    for r in qualified:
        if r['norad_id']==sid:
            axes[0].plot([clock(r['start_s']),clock(r['end_s_exclusive'])], [y-.16,y-.16], color='#009E73', lw=5, solid_capstyle='butt')
axes[0].plot([],[],color='#009E73',lw=5,label='Qualified calibration, including freshness')
axes[0].set(yticks=range(len(summary)), yticklabels=[r['norad_id'] for r in summary], ylabel='NORAD satellite', ylim=(len(summary)-.5,-.5))
axes[0].legend(loc='upper center',bbox_to_anchor=(.5,1.13),ncol=3,fontsize=9)
x=[clock(r['time_s']) for r in timeline]
axes[1].step(x,[int(r['confirmed_NORADs_with_RF_last30s']) for r in timeline],where='post',color='#0072B2',label='IDs with IRA or usable C3 received within 30 s')
axes[1].step(x,[int(r['qualified_count']) for r in timeline],where='post',color='#009E73',label='Currently qualified calibrations')
axes[1].axhline(3,color='#D55E00',ls='--',label='Startup requirement: 3')
axes[1].set(yticks=[0,1,2,3],ylim=(-.1,3.4),ylabel='Satellite count',xlabel='November 26, 2026 — Central Standard Time')
axes[1].legend(loc='upper right',fontsize=8)
for a,b in [('10:22:30','10:25:18'),('10:28:38','10:32:35'),('10:40:35','10:41:30')]:
    first=datetime.fromisoformat('2026-11-26T'+a).replace(tzinfo=base.tzinfo)
    end=datetime.fromisoformat('2026-11-26T'+b).replace(tzinfo=base.tzinfo)
    for ax in axes:
        ax.axvspan(first,end,color='#56B4E9',alpha=.10,zorder=0)
axes[1].xaxis.set_major_locator(dates.MinuteLocator(interval=5))
axes[1].xaxis.set_major_formatter(dates.DateFormatter('%H:%M',tz=base.tzinfo))
fig.suptitle('Received satellite tracks and calibration | eight identities over time, never three fresh tracks together',fontsize=14)
fig.text(.5,.015,'Blue shading: TLE-predicted 3+ above 10 degrees. Reception counts use an explicit 30 s freshness convention, not continuous RF.',ha='center',fontsize=9)
fig.tight_layout(rect=(0,.045,1,.94))
fig.savefig(audit/'received_tracks_and_calibration.png',dpi=180)
print(audit/'received_tracks_and_calibration.png')
