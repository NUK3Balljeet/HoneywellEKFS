"""Draw graphs from C++ output tables. No DSP, decoding, matching or CSV production."""
import argparse
import json
import os
from pathlib import Path

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--directory", type=Path, required=True)
args=parser.parse_args()
root=args.directory.resolve()
os.environ.setdefault("MPLCONFIGDIR",str(root/".matplotlib-cache"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

settings=json.loads((root/"run_settings.json").read_text())
duration=float(settings["duration_s"])
low,high=float(settings["rf-min"]),float(settings["rf-max"])
data=pd.read_csv(root/"frequency_measurements.csv")
hypotheses=pd.read_csv(root/"channel_offset_hypotheses.csv")
ira=pd.read_csv(root/"ira_channel7_measurements.csv")
packets=pd.read_csv(root/"decoded_ira_review.csv")
ims=pd.read_csv(root/"decoded_ims_review.csv")
raw=pd.read_csv(root/"decoder/all_demodulated_frames.csv")
activity=pd.read_csv(root/"detection_activity.csv")
folder=root/"plots"
folder.mkdir(exist_ok=True)
# Keep the original palette slots so hiding a channel never changes other colors.
palette_channels=(3,4,7,10,11)
colors={channel:plt.get_cmap("tab10")(i) for i,channel in enumerate(palette_channels)}
# Channel 10 remains in the C++ result tables but is never drawn as a channel.
channels=tuple(channel for channel in palette_channels if channel != 10)
satellites=sorted(set(packets.loc[packets.header_id_usable.eq(1),"satellite_id"].dropna().astype(int)))
sat_colors={satellite:plt.get_cmap("tab10")(i) for i,satellite in enumerate(satellites)}
passed=data[data.quality_category.eq("PASS")]
review=data[data.quality_category.eq("REVIEW")]

def setup(title,ylabel,xlim=None):
    fig,ax=plt.subplots(figsize=(13,6.5),layout="constrained")
    ax.set(title=title,xlabel="Recording-relative time (s)",ylabel=ylabel,xlim=xlim or (0,duration))
    ax.grid(alpha=.25)
    return fig,ax

def save(fig,name,caption=""):
    if caption: fig.supxlabel(caption,fontsize=9)
    fig.savefig(folder/name,dpi=160)
    plt.close(fig)

def id_overlay(ax,points,y):
    for satellite in satellites:
        selected=points[points.decoded_satellite_id.eq(satellite)]
        if len(selected):
            ax.scatter(selected.time_s,selected[y],s=42,marker="*",color=sat_colors[satellite],
                       label=f"Decoded header ID {satellite} ({len(selected)})",zorder=4)

def legend(ax):
    handles,labels=ax.get_legend_handles_labels()
    if handles: ax.legend(fontsize=8,ncol=2)

identity_caption="IDs come from uniquely matched packet headers; identity is not propagated to other points on a curve."
fig,ax=setup("Precise Received Frequencies with Decoded Header IDs","Received RF frequency (Hz)")
for channel in channels:
    selected=passed[passed.channel_number.eq(channel)]
    if len(selected): ax.scatter(selected.time_s,selected.phase_frequency_hz,s=13,color=colors[channel],label=f"Candidate ch {channel}: {len(selected)}")
other=passed[passed.channel_number.eq(10)]
if len(other): ax.scatter(other.time_s,other.phase_frequency_hz,s=13,color=".55",label=f"Other carrier candidates: {len(other)}")
for status in ("AMBIGUOUS","UNASSIGNED"):
    selected=passed[passed.channel_assignment_status.eq(status)]
    if len(selected): ax.scatter(selected.time_s,selected.phase_frequency_hz,s=16,facecolors="none",edgecolors=".55",label=f"{status.title()}: {len(selected)}")
if len(review): ax.scatter(review.time_s,review.phase_frequency_hz,s=18,marker="x",color=".6",label=f"Frequency review: {len(review)}")
id_overlay(ax,data,"phase_frequency_hz")
ax.set_ylim(low,high);ax.ticklabel_format(axis="y",style="plain",useOffset=False);legend(ax)
save(fig,"all_frequencies.png",identity_caption)

fig,ax=setup("Accepted Nominal-Carrier Offset Hypotheses","Phase frequency minus hypothesized nominal carrier (Hz)")
visible=hypotheses[hypotheses.quality_category.eq("PASS")]
if not settings["show_channel4"]: visible=visible[visible.channel_number.ne(4)]
visible=visible[visible.channel_number.ne(10)]
for channel in channels:
    for status,hollow in (("UNIQUE_WITHIN_EXPLORATORY_GATE",False),("AMBIGUOUS",True)):
        selected=visible[visible.channel_number.eq(channel)&visible.channel_assignment_status.eq(status)]
        if len(selected):
            style=dict(facecolors="none",edgecolors=[colors[channel]]) if hollow else dict(color=colors[channel])
            ax.scatter(selected.time_s,selected.frequency_offset_hz,s=17,label=f"Ch {channel}: {len(selected)} {'alternatives' if hollow else 'unique'}",**style)
id_overlay(ax,visible[visible.channel_number.eq(7)],"frequency_offset_hz")
legend(ax)
save(fig,"all_channel_offsets.png","Hollow markers are alternative references for the same measurements. Channel 10 hidden. Channel 4 "+("shown." if settings["show_channel4"] else "hidden; original ambiguity retained.")+"\n"+identity_caption)

def ira_plot(name,xlim=None):
    fig,ax=setup("Ring Alert Channel 7 Frequency Candidates","Phase frequency minus Channel 7 nominal (Hz)",xlim)
    selected_ira=ira if xlim is None else ira[ira.time_s.ge(xlim[0])&ira.time_s.lt(xlim[1])]
    points=selected_ira[selected_ira.quality_category.eq("PASS")]
    ax.scatter(points.time_s,points.frequency_offset_hz,s=17,color=".65",label=f"PASS frequency measurements ({len(points)})")
    r=selected_ira[selected_ira.quality_category.eq("REVIEW")]
    if len(r): ax.scatter(r.time_s,r.frequency_offset_hz,s=24,marker="x",color=".4",label="Frequency review")
    id_overlay(ax,selected_ira,"frequency_offset_hz");legend(ax)
    if selected_ira.empty:
        ax.set_ylim(-float(settings["channel-gate-hz"]),float(settings["channel-gate-hz"]))
        ax.text(.5,.5,"No reported Channel 7 measurements in this interval",ha="center",transform=ax.transAxes)
    save(fig,name,identity_caption+" Scatter only; separate transmissions are not connected.")

ira_plot("ira_channel7_offsets.png")
window=float(settings["window-seconds"])
start=0.0
while start<duration:
    ira_plot(f"ira_{start:g}_{min(start+window,duration):g}s.png",(start,min(start+window,duration)))
    start+=window

fig,ax=setup("FFT Minus Phase Frequency Estimates","FFT frequency minus phase frequency (Hz)")
ax.scatter(passed.time_s,passed.fft_minus_phase_hz,s=12,color=".65",label="PASS")
if len(review): ax.scatter(review.time_s,review.fft_minus_phase_hz,s=20,marker="x",label="Review")
id_overlay(ax,data,"fft_minus_phase_hz");ax.axhline(0,color=".4",linewidth=.8);legend(ax)
save(fig,"frequency_estimator_agreement.png",identity_caption)

fig,ax=setup("Detection Activity","Candidates per 10-second interval")
ax.bar(activity.time_s,activity.pass_count,width=9,align="edge",label="PASS")
ax.bar(activity.time_s,activity.review_count,bottom=activity.pass_count,width=9,align="edge",label="Review")
ax.bar(activity.time_s,activity.rejected_count,bottom=activity.pass_count+activity.review_count,width=9,align="edge",label="Rejected")
legend(ax);save(fig,"detection_activity.png","Counts are produced by C++; rejection includes frequency-quality failures, not just absent transmissions.")

fig,axes=plt.subplots(3,1,figsize=(13,9),sharex=True,layout="constrained")
for ax,field,label in zip(axes,("snr_db","estimator_difference_hz","phase_rms_rad"),("Channel SNR (dB)","Absolute FFT–phase difference (Hz)","Phase-fit RMS (rad)")):
    ax.scatter(ira.time_s,ira[field],s=12,color=".65",label="All reported Channel 7 measurements")
    id_overlay(ax,ira,field);ax.set_ylabel(label);ax.grid(alpha=.25);ax.set_xlim(0,duration)
legend(axes[0]);axes[0].set_title("Channel 7 Frequency Measurement Quality");axes[-1].set_xlabel("Recording-relative time (s)")
save(fig,"ira_quality_over_time.png",identity_caption)

fig,ax=setup("Demodulated Bursts and Decoded Packet Candidates","Received RF frequency (Hz)")
ax.scatter(raw.time_s,raw.frequency_hz,s=7,color=".75",label=f"RAW demodulations ({len(raw)})")
if len(ims): ax.scatter(ims.time_s,ims.frequency_hz,s=20,label=f"IMS/MSG candidates ({len(ims)})")
for satellite in satellites:
    selected=packets[packets.satellite_id.eq(satellite)&packets.header_id_usable.eq(1)]
    ax.scatter(selected.time_s,selected.frequency_hz,s=28,color=sat_colors[satellite],label=f"IRA header ID {satellite} ({len(selected)})")
uncertain=packets[packets.header_id_usable.ne(1)]
if len(uncertain): ax.scatter(uncertain.time_s,uncertain.frequency_hz,s=28,color="black",marker="x",label=f"Header review ({len(uncertain)})")
ax.set_ylim(low,high);ax.ticklabel_format(axis="y",style="plain",useOffset=False);legend(ax)
save(fig,"decoded_frame_overview.png","Decoder RF estimates are separate from precise phase-regression estimates. No continuous track association is performed.")

fig,ax=setup("Decoded IRA Header Candidates by Internal Satellite ID","Decoder frequency minus Channel 7 nominal (Hz)")
for satellite in satellites:
    selected=packets[packets.satellite_id.eq(satellite)&packets.header_id_usable.eq(1)]
    ax.scatter(selected.time_s,selected.nominal_channel7_offset_hz,s=28,color=sat_colors[satellite],label=f"Header ID {satellite} ({len(selected)})")
if len(uncertain): ax.scatter(uncertain.time_s,uncertain.nominal_channel7_offset_hz,s=35,color="black",marker="x",label="Header review")
legend(ax);save(fig,"decoded_ira_offsets_by_header_id.png","ID labels come from packet bits; parity/BCH checks are not an independent guarantee of classification.")

phase=pd.read_csv(root/"frequency/tone_phase_fit.csv")
fig,ax=setup("Best PASS Candidate: Phase Regression","Unwrapped phase (rad)")
ax.scatter(phase.time_s,phase.unwrapped_phase_rad,s=9,label="Measured phase")
ax.plot(phase.time_s,phase.fitted_phase_rad,linewidth=1,label="C++ least-squares phase fit")
if len(phase): ax.set_xlim(float(phase.time_s.min()),float(phase.time_s.max()))
legend(ax);save(fig,"tone_phase_fit.png","A fit within one short tone interval; this line does not connect separate transmissions.")
print(f"Saved graphs to {folder}")
