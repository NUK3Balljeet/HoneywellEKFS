"""Presentation only: draw C++ visibility/ranking CSVs; no propagation or fitting."""
from __future__ import annotations
import argparse
import csv
import gc
import html
import json
import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".python_deps"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from zoneinfo import ZoneInfo
from globe_animation import generate_globes

CSS = """
:root{color-scheme:light;font-family:system-ui,Segoe UI,sans-serif;color:#162b3d;background:#edf2f6}
body{margin:0}main{max-width:1500px;margin:auto;padding:30px}h1{font-size:30px;margin:0 0 10px}
h2{margin-top:32px}p{line-height:1.6}.muted{color:#526779}.card{background:white;border:1px solid #d5e0e8;border-radius:12px;padding:22px;margin:18px 0}
a{color:#006e9a}nav{display:flex;gap:14px;flex-wrap:wrap}nav a{background:#fff;padding:12px 18px;border-radius:8px;border:1px solid #c8d6e1;text-decoration:none}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
th,td{padding:14px 12px;text-align:left;vertical-align:top;border-bottom:1px solid #d5e0e8}th{background:#e6eef5;position:sticky;top:0}
td:first-child{font-weight:700}td ul{margin:0;padding-left:17px;min-width:390px}li{padding:2px 0}small{font-size:12px;color:#526779}
.plots img{display:block;max-width:100%;height:auto;margin:18px auto}.pill{display:inline-block;background:#def3ec;color:#075e45;padding:5px 10px;border-radius:15px}
iframe{width:100%;height:800px;border:0;border-radius:12px}code{background:#e8eef4;padding:2px 5px;border-radius:3px}
@media(max-width:700px){main{padding:15px}h1{font-size:24px}iframe{height:660px}}
"""


def esc(value):
    return html.escape(str(value), quote=True)


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def local(value, zone):
    return utc(value).astimezone(zone)


def window_text(a, b):
    """Keep seconds and timezone changes explicit; show an end date at midnight."""
    end_format = ("%m/%d " if a.date() != b.date() else "") + "%I:%M:%S %p %Z"
    return a.strftime("%I:%M:%S %p %Z") + "–" + b.strftime(end_format)


def read_rows(file):
    with file.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def write_page(path, title, body):
    path.write_text(f'<!doctype html><html lang="en"><meta charset="utf-8">'
                    f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                    f'<title>{esc(title)}</title><style>{CSS}</style><main>{body}</main></html>', encoding="utf-8")


def label(norad, names):
    name = names.get(norad, norad)
    return name.title() + f" ({norad})"


def short_label(norad, names):
    return names.get(norad, norad).replace("IRIDIUM ", "") + f" [{norad}]"


def interval_text(row, zone, names):
    a, b = local(row["start_utc"], zone), local(row["end_utc_exclusive"], zone)
    ids = row["norad_ids"].split(";")
    return f'{a:%m/%d} ' + window_text(a, b) + ': ' + ", ".join(short_label(n, names) for n in ids)


def metric(row, mask):
    tag = f"{mask:g}deg"
    return (f'{float(row["qualifying_seconds_above_"+tag])/60:.1f} min '
            f'({float(row["coverage_percent_above_"+tag]):.1f}%)',
            f'{row["unique_satellites_above_"+tag]} sats; up to {row["maximum_count_above_"+tag]}')


def table_html(ranks, intervals, meta, zone, names):
    masks = list(dict.fromkeys([meta["ranking_elevation_deg"], 10, 0]))
    minimum = meta["minimum_satellites"]
    head = "<tr><th>Rank</th><th>Date and recording window</th>" + "".join(
        f"<th>{minimum}+ above {m}°</th>" for m in masks) + f"<th>When {minimum}+ are above {masks[0]}° together<br><small>Iridium number [NORAD]</small></th></tr>"
    rows = []
    for r in ranks:
        rank = int(r["rank"])
        a, b = local(r["start_utc"], zone), local(r["end_utc_exclusive"], zone)
        cells = f'<td>{rank}</td><td>{a:%a %b %d, %Y}<br><b>{esc(window_text(a,b))}</b><br><small>{esc(r["start_utc"])}<br>to {esc(r["end_utc_exclusive"])} UTC exclusive</small><br><a href="animations/best_window_{rank:02d}.html">Sky</a> · <a href="animations/best_window_{rank:02d}_globe.html">Globe</a> · <a href="plots/best_window_{rank:02d}.png">Graph</a></td>'
        for m in masks:
            value, extra = metric(r, m)
            cells += f"<td><b>{esc(value)}</b><br>{esc(extra)}</td>"
        exact = [x for x in intervals if int(x["rank"]) == rank and float(x["elevation_mask_deg"]) == masks[0]]
        cells += "<td><ul>" + "".join("<li>" + esc(interval_text(x, zone, names)) + "</li>" for x in exact) + "</ul></td>"
        rows.append("<tr>" + cells + "</tr>")
    if not rows:
        return '<p>No recording window meets the selected overlap criterion in this horizon.</p>'
    return '<div class="scroll"><table><thead>' + head + '</thead><tbody>' + "".join(rows) + '</tbody></table></div>'


def animation(path, selected_indices, sky_by_index, timeline, meta, names, zone, title):
    """Serialize already calculated sky coordinates/counts into a standalone player."""
    frames = []
    masks = meta["elevation_masks_deg"]
    for index in selected_indices:
        row = timeline[index]
        frames.append({"time": local(row["utc"], zone).strftime("%a %b %d %Y  %I:%M:%S %p %Z (%z)"),
                       "utc": row["utc"],
                       "counts": [int(row[f"count_above_{m:g}deg"]) for m in masks],
                       "sats": [[s[1], round(s[2], 4), round(s[4], 7), round(s[5], 7)] for s in sky_by_index.get(index, [])]})
    data = {"frames": frames, "names": names, "masks": masks, "rankMask": meta["ranking_elevation_deg"],
            "minimum": meta["minimum_satellites"], "fps": meta["animation_fps"],
            "site": f'{meta["latitude_deg"]:.7f}, {meta["longitude_deg"]:.7f} · h {meta["ellipsoidal_height_m"]:g} m',
            "title": title, "tle": Path(meta["selected_tle_original"]).name}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=True).replace("<", "\\u003c")
    body = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Satellite sky animation</title><style>
*{box-sizing:border-box}body{margin:0;background:#0c1725;color:#dce8f4;font:15px system-ui,Segoe UI,sans-serif;padding:20px}h1{font-size:23px;margin:0 0 7px}.muted{color:#9eb3c9}header,footer,.controls{max-width:1160px;margin:auto}canvas{display:block;width:100%;max-width:1160px;margin:14px auto;background:#101e30;border-radius:12px}button,select{background:#243c55;color:#fff;border:1px solid #56718b;padding:8px 13px;border-radius:5px;cursor:pointer}input[type=range]{width:100%;margin:14px 0}.controls{padding:12px;background:#15283d;border-radius:10px}#clock{font-weight:650;font-size:17px;margin-bottom:10px}label{margin-left:12px}footer{font-size:12px;line-height:1.7;margin-top:15px}a{color:#7aceff}
</style><header><h1 id="title"></h1><div class="muted" id="site"></div></header>
<canvas id="sky" width="1160" height="700" aria-label="Animated azimuth elevation sky plot"></canvas>
<div class="controls"><div id="clock"></div><button id="back">Previous</button> <button id="play">Play</button> <button id="next">Next</button>
<label>Speed <select id="speed"><option value="0.25">¼×</option><option value="1" selected>1×</option><option value="4">4×</option><option value="16">16×</option></select></label>
<label><input type="checkbox" id="labels" checked>Labels</label><label><input type="checkbox" id="loop" checked>Loop</label>
<input type="range" id="seek" min="0" value="0" step="1" aria-label="Forecast time"><div class="muted" id="frame"></div></div>
<footer>Catalog geometry from a frozen local TLE snapshot. Visibility does not establish transmission, reception, decoded identity, calibration or positioning accuracy. North is up, east is right; zenith is the center. Dots below the selected elevation are dimmed. Times use the configured timezone including daylight-saving transitions. Overview frames are decimated for playback; tables and graphs use the finer scientific sample step.</footer>
<script id="payload" type="application/json">PAYLOAD</script><script>
'use strict';const d=JSON.parse(document.getElementById('payload').textContent),canvas=document.getElementById('sky'),ctx=canvas.getContext('2d'),seek=document.getElementById('seek');
let index=0,playing=false,last=0;seek.max=d.frames.length-1;document.getElementById('title').textContent=d.title;document.getElementById('site').textContent=d.site+' · TLE '+d.tle;
const colors=['#64c4ff','#ffb869','#84e0a8','#e9a3ff','#f8df74','#93aaff','#f39aa1','#50d4c7'];
function paint(){const f=d.frames[index],cx=360,cy=345,r=290;ctx.clearRect(0,0,1160,700);ctx.fillStyle='#101e30';ctx.fillRect(0,0,1160,700);
 for(const el of [0,15,30,60]){let rr=(90-el)/90*r;ctx.beginPath();ctx.arc(cx,cy,rr,0,Math.PI*2);ctx.strokeStyle=el===d.rankMask?'#66d5b4':'#35506b';ctx.lineWidth=1;ctx.stroke();ctx.fillStyle='#8ca5bd';ctx.font='13px system-ui';ctx.fillText(el+'°',cx+8,cy-rr+16);}
 const selectedRadius=(90-d.rankMask)/90*r;ctx.setLineDash([6,6]);ctx.beginPath();ctx.arc(cx,cy,selectedRadius,0,Math.PI*2);ctx.strokeStyle='#66d5b4';ctx.stroke();ctx.setLineDash([]);
 ctx.strokeStyle='#243c55';ctx.beginPath();ctx.moveTo(cx-r,cy);ctx.lineTo(cx+r,cy);ctx.moveTo(cx,cy-r);ctx.lineTo(cx,cy+r);ctx.stroke();ctx.fillStyle='#dce8f4';ctx.font='17px system-ui';ctx.fillText('N',cx-7,cy-r-17);ctx.fillText('S',cx-7,cy+r+28);ctx.fillText('E',cx+r+18,cy+6);ctx.fillText('W',cx-r-34,cy+6);ctx.font='12px system-ui';ctx.fillText('90°',cx+8,cy+4);
 const sats=f.sats.slice().sort((a,b)=>b[1]-a[1]);for(let j=0;j<sats.length;j++){const s=sats[j],x=cx+s[2]*r,y=cy-s[3]*r,col=colors[Number(s[0])%colors.length];ctx.globalAlpha=s[1]>d.rankMask?1:0.36;ctx.fillStyle=col;ctx.beginPath();ctx.arc(x,y,6,0,Math.PI*2);ctx.fill();if(document.getElementById('labels').checked){ctx.font='12px system-ui';ctx.fillText((d.names[s[0]]||s[0]).replace('IRIDIUM ','')+' ['+s[0]+']',x+10,y-8);}ctx.globalAlpha=1;}
 ctx.font='bold 20px system-ui';ctx.fillStyle='#dce8f4';ctx.fillText('Visible catalog satellites',730,65);ctx.font='15px system-ui';let y=105;for(let k=0;k<d.masks.length;k++){ctx.fillStyle=d.masks[k]===d.rankMask?'#84e0a8':'#aac0d4';ctx.fillText('Above '+d.masks[k]+'°: '+f.counts[k],735,y);y+=27;}const n=f.counts[d.masks.indexOf(d.rankMask)];ctx.fillStyle=n>=d.minimum?'#84e0a8':'#ffb869';ctx.fillText(d.minimum+'+ above '+d.rankMask+'°: '+(n>=d.minimum?'YES':'NO'),735,y+12);y+=63;
 for(const s of sats.slice(0,12)){ctx.fillStyle=colors[Number(s[0])%colors.length];ctx.fillText((d.names[s[0]]||s[0])+'  ['+s[0]+']',735,y);ctx.fillStyle='#a9bfd3';ctx.fillText(s[1].toFixed(1)+'°',1070,y);y+=25;}if(sats.length>12){ctx.fillStyle='#a9bfd3';ctx.fillText('+'+(sats.length-12)+' more',735,y);}
 document.getElementById('clock').textContent=f.time;document.getElementById('frame').textContent='Frame '+(index+1)+' / '+d.frames.length+' · '+f.utc;seek.value=index;}
function step(delta){index=Math.max(0,Math.min(d.frames.length-1,index+delta));paint();}
document.getElementById('play').onclick=()=>{playing=!playing;last=0;document.getElementById('play').textContent=playing?'Pause':'Play';};document.getElementById('back').onclick=()=>step(-1);document.getElementById('next').onclick=()=>step(1);seek.oninput=()=>{index=Number(seek.value);paint();};document.getElementById('labels').onchange=paint;
function tick(ms){if(playing){const interval=1000/(d.fps*Number(document.getElementById('speed').value));if(!last)last=ms;if(ms-last>=interval){const advance=Math.max(1,Math.floor((ms-last)/interval));last=ms;index+=advance;if(index>=d.frames.length){if(document.getElementById('loop').checked)index%=d.frames.length;else{index=d.frames.length-1;playing=false;document.getElementById('play').textContent='Play';}}paint();}}requestAnimationFrame(tick);}paint();requestAnimationFrame(tick);
</script></html>"""
    path.write_text(body.replace("PAYLOAD", blob), encoding="utf-8")


def render_period(root, period, meta, names, zone):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.backends.backend_pdf import PdfPages
    import numpy as np

    folder = root / period
    plots, animations = folder / "plots", folder / "animations"
    plots.mkdir(exist_ok=True)
    animations.mkdir(exist_ok=True)
    timeline = read_rows(folder / "data/visibility_timeline.csv")
    ranks = read_rows(folder / "tables/ranked_windows.csv")
    intervals = read_rows(folder / "tables/ranked_window_intervals.csv")
    sky = []
    for row in read_rows(folder / "data/sky_samples.csv"):
        sky.append((int(row["sample_index"]), row["norad_id"], float(row["elevation_deg"]),
                    float(row["azimuth_deg"]), float(row["sky_east"]), float(row["sky_north"])))
    sky_by_index = {}
    for s in sky:
        sky_by_index.setdefault(s[0], []).append(s)
    times = [utc(r["utc"]) for r in timeline]
    elapsed = np.array([int(r["elapsed_s"]) for r in timeline])
    masks = meta["elevation_masks_deg"]
    counts = {m: np.array([int(r[f"count_above_{m:g}deg"]) for r in timeline]) for m in masks}
    title = "Next 24 hours" if period == "next_24_hours" else "Next 3 days"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                        "figure.facecolor": "white", "axes.titleweight": "bold", "savefig.facecolor": "white"})

    def time_axis(ax, concise=True):
        locator = mdates.AutoDateLocator(minticks=5, maxticks=12, tz=zone)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator, tz=zone) if concise else mdates.DateFormatter("%m/%d\n%I:%M %p %Z", tz=zone))
        ax.grid(alpha=.18)

    def draw_counts(ax, selection=None):
        selection = slice(None) if selection is None else selection
        for m in masks:
            ax.step(np.array(times, dtype=object)[selection], counts[m][selection], where="post", label=f">{m:g}°", linewidth=1.2)
        ax.axhline(meta["minimum_satellites"], color="#bd5523", linestyle="--", alpha=.8, label=f'{meta["minimum_satellites"]} required')
        ax.set_ylabel("Visible catalog satellites")
        ax.legend(ncol=3, fontsize=9, loc="upper right")
        time_axis(ax)

    fig, ax = plt.subplots(figsize=(16, 5))
    draw_counts(ax)
    for r in ranks:
        ax.axvspan(utc(r["start_utc"]), utc(r["end_utc_exclusive"]), color="#0a8669", alpha=.10)
        ax.annotate("#" + r["rank"], (utc(r["start_utc"]), .98), xycoords=("data", "axes fraction"), va="top", fontsize=9)
    ax.set_title(f'{title} | {meta["latitude_deg"]:.7f}, {meta["longitude_deg"]:.7f} | height {meta["ellipsoidal_height_m"]:g} m')
    ax.set_xlabel(meta["display_timezone"] + " · shaded: ranked recording windows")
    fig.tight_layout()
    fig.savefig(plots / "01_visibility_counts.png", dpi=160)
    plt.close(fig)

    visible_ids = sorted({s[1] for s in sky}, key=lambda n: int(n))
    positions = {n: i for i, n in enumerate(visible_ids)}
    matrix = np.full((len(visible_ids), len(timeline)), np.nan, dtype=np.float32)
    for s in sky:
        matrix[positions[s[1]], s[0]] = s[2]
    fig, ax = plt.subplots(figsize=(17, max(7, len(visible_ids) * .21)))
    end_date = mdates.date2num(times[-1]) + meta["sample_step_s"] / 86400
    if visible_ids:
        display = ax.imshow(matrix, aspect="auto", interpolation="nearest", origin="upper", vmin=0, vmax=90,
                            extent=[mdates.date2num(times[0]), end_date, len(visible_ids)-.5, -.5], cmap="viridis")
        ax.set_yticks(range(len(visible_ids)), [short_label(n, names) for n in visible_ids], fontsize=7)
        fig.colorbar(display, ax=ax, label="Elevation (degrees)", shrink=.5)
    else:
        ax.text(.5,.5,"No catalog satellites above the horizon",transform=ax.transAxes,ha="center")
        ax.set_yticks([])
        ax.set_xlim(mdates.date2num(times[0]),end_date)
    time_axis(ax)
    ax.set_title(f"{title} | elevation while above the geometric horizon")
    ax.set_xlabel(meta["display_timezone"])
    fig.tight_layout()
    fig.savefig(plots / "02_elevation_timeline.png", dpi=140)
    plt.close(fig)
    del matrix

    summary_masks = list(dict.fromkeys([meta["ranking_elevation_deg"], 10, 0]))
    summary_cells = []
    for r in ranks:
        a, b = local(r["start_utc"], zone), local(r["end_utc_exclusive"], zone)
        summary_cells.append([r["rank"], f'{a:%a %m/%d}\n{window_text(a,b)}'] + ["\n".join(metric(r, m)) for m in summary_masks])
    fig, ax = plt.subplots(figsize=(15, max(3, len(ranks) * .8 + 1.8)))
    ax.axis("off")
    ax.set_title(f'{title} | ranked {meta["capture_window_minutes"]}-minute recording windows', pad=20)
    if ranks:
        table = ax.table(cellText=summary_cells, colLabels=["Rank", "Local recording window"] + [f'{meta["minimum_satellites"]}+ above {m}°' for m in summary_masks], loc="center", cellLoc="left", colWidths=[.06,.30]+[.64/len(summary_masks)]*len(summary_masks))
        table.auto_set_font_size(False)
        table.set_fontsize(9)
        for (r, c), cell in table.get_celld().items():
            cell.set_height(.10 if r == 0 else .13)
            cell.set_edgecolor("#ccd7e0")
            cell.set_facecolor("#e4edf4" if r == 0 else ("#f4f8fb" if r % 2 else "white"))
    else:
        ax.text(.5, .5, "No qualifying recording window", ha="center")
    fig.tight_layout()
    fig.savefig(plots / "03_ranked_windows.png", dpi=170)
    plt.close(fig)

    with PdfPages(folder / "tables/ranked_windows.pdf") as pdf:
        if not ranks:
            fig, ax = plt.subplots(figsize=(11.7, 8.3));ax.axis("off")
            ax.text(.05, .85, title + "\nNo qualifying window for the configured criterion.", fontsize=16)
            pdf.savefig(fig);plt.close(fig)
        for r in ranks:
            exact = [interval_text(x, zone, names) for x in intervals if x["rank"] == r["rank"] and float(x["elevation_mask_deg"]) == meta["ranking_elevation_deg"]]
            for offset in range(0, max(1, len(exact)), 22):
                fig, ax = plt.subplots(figsize=(16.5, 11.7));ax.axis("off")
                a, b = local(r["start_utc"], zone), local(r["end_utc_exclusive"], zone)
                ax.text(.02,.98,f'{title} · rank {r["rank"]} · {a:%a %b %d %Y} · {window_text(a,b)}', fontsize=15, va="top", weight="bold")
                ax.text(.02,.92,f'UTC: {r["start_utc"]} to {r["end_utc_exclusive"]} (exclusive)', fontsize=10)
                for j,m in enumerate(summary_masks):
                    text,extra=metric(r,m)
                    ax.text(.02+j*.30,.86,f'{meta["minimum_satellites"]}+ above {m}°\n{text}\n{extra}',fontsize=12,va="top")
                ax.text(.02,.73,f'Exact sampled intervals with {meta["minimum_satellites"]}+ above {meta["ranking_elevation_deg"]}°; Iridium number [NORAD]',fontsize=12,weight="bold")
                for j,text in enumerate(exact[offset:offset+22]):
                    ax.text(.02,.68-j*.026,text,fontsize=9,va="top")
                ax.text(.02,.025,f'Catalog geometry only · sample step {meta["sample_step_s"]}s · local timezone {meta["display_timezone"]} · TLE {Path(meta["selected_tle_original"]).name}',fontsize=9,color="#526779")
                pdf.savefig(fig,bbox_inches="tight")
                plt.close(fig)

    stride = meta["animation_step_s"] // meta["sample_step_s"]
    animation(animations / "overview.html", range(0,len(timeline),stride), sky_by_index,timeline,meta,names,zone,title+" · sky animation")
    start = utc(meta["start_utc"])
    for r in ranks:
        rank=int(r["rank"])
        first=round((utc(r["start_utc"])-start).total_seconds()/meta["sample_step_s"])
        end=round((utc(r["end_utc_exclusive"])-start).total_seconds()/meta["sample_step_s"])
        fig,(top,bottom)=plt.subplots(2,1,figsize=(15,8),sharex=True,gridspec_kw={"height_ratios":[1,1.6]})
        draw_counts(top,slice(first,end))
        subset={s[1] for s in sky if first<=s[0]<end}
        for n in sorted(subset,key=int):
            points=[s for s in sky if s[1]==n and first<=s[0]<end]
            track=np.full(end-first,np.nan)
            for s in points:track[s[0]-first]=s[2]
            bottom.plot(times[first:end],track,label=short_label(n,names),linewidth=1.4)
        bottom.axhline(meta["ranking_elevation_deg"],color="#a74e28",linestyle="--",alpha=.7)
        bottom.set_ylim(0,90);bottom.set_ylabel("Elevation (degrees)");bottom.set_xlabel(meta["display_timezone"])
        bottom.legend(ncol=4,fontsize=8,loc="upper center",bbox_to_anchor=(.5,-.16))
        time_axis(bottom)
        top.set_title(f'{title} · rank {rank} · {local(r["start_utc"],zone):%a %b %d %I:%M %p %Z}')
        fig.tight_layout();fig.savefig(plots/f"best_window_{rank:02d}.png",dpi=150,bbox_inches="tight");plt.close(fig)
        stride=meta["best_animation_step_s"]//meta["sample_step_s"]
        animation(animations/f"best_window_{rank:02d}.html",range(first,end,stride),sky_by_index,timeline,meta,names,zone,f'{title} · best recording window #{rank}')

    body=f'<nav><a href="../index.html">Run overview</a><a href="animations/overview.html">Open sky animation</a><a href="animations/globe_overview.html">Open globe animation</a><a href="tables/ranked_windows.pdf">Printable tables (PDF)</a><a href="tables/ranked_windows.csv">Ranked CSV</a><a href="tables/overlap_intervals.csv">All overlap intervals</a></nav><h1 style="margin-top:24px">{title}</h1>'
    body+=f'<p>{local(meta["start_utc"],zone):%a %b %d %Y %I:%M:%S %p %Z} onward · {meta["latitude_deg"]:.7f}, {meta["longitude_deg"]:.7f} · ellipsoidal height {meta["ellipsoidal_height_m"]:g} m</p>'
    body+='<div class="card"><b>Ranking:</b> greatest total time with the configured minimum satellite count above the ranking elevation; ties prefer time with an additional satellite, then higher minimum-satellite elevation. Selected recording windows do not overlap. Satellite totals count distinct catalog objects over a window, not simultaneous reception. End times are exclusive.</div>'
    body+=table_html(ranks,intervals,meta,zone,names)
    body+='<h2>Visibility and elevation</h2><div class="plots"><img src="plots/01_visibility_counts.png" alt="Predicted satellite counts"><img src="plots/02_elevation_timeline.png" alt="Satellite elevation timeline"><img src="plots/03_ranked_windows.png" alt="Ranked recording windows"></div>'
    body+='<h2>Sky animation</h2><iframe loading="lazy" src="animations/overview.html" title="Sky animation"></iframe>'
    body+='<h2>Earth-fixed globe animation</h2><p>Rotate the WGS84 globe, zoom, seek time and inspect predicted satellite links to your location. <a href="animations/globe_overview.html">Open the full globe player</a>. Each ranked window also has a Globe link above.</p><details><summary>Show globe preview</summary><iframe loading="lazy" src="animations/globe_overview.html" title="Globe animation"></iframe></details>'
    body+='<p class="muted">Predicted catalog visibility does not establish active transmission, reception, identity, calibration or EKF observability. No antenna, terrain, foliage or transmission schedule model is included. Public TLEs and approximate Earth orientation limit accuracy. Sampling resolution is not a certified timing accuracy.</p>'
    write_page(folder/"report.html",title,body)
    del sky,sky_by_index,timeline,counts
    gc.collect()
    # Avoid retaining the sky-plot arrays while embedding the larger globe data.
    timeline=read_rows(folder/"data/visibility_timeline.csv")
    overlap_rows=read_rows(folder/"tables/overlap_intervals.csv")
    generate_globes(root,period,meta,names,timeline,ranks,overlap_rows)
    print(f"Rendered {period}: sky and globe animations plus {len(ranks)} best-window plots",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_folder",nargs="?",type=Path)
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--timezone",default="America/Chicago")
    parser.add_argument("--folder-stamp")
    args=parser.parse_args()
    if args.folder_stamp:
        print(local(args.folder_stamp,ZoneInfo(args.timezone)).strftime("%m_%d_%y_%I_%M_%p").lower())
        return
    if args.check:
        import matplotlib,numpy,PIL
        ZoneInfo(args.timezone)
        print(f"Plot dependencies ready: matplotlib {matplotlib.__version__}, numpy {numpy.__version__}, Pillow {PIL.__version__}")
        return
    if not args.run_folder:
        parser.error("run_folder is required")
    root=args.run_folder.resolve()
    meta=json.loads((root/"metadata.json").read_text(encoding="utf-8"))
    zone=ZoneInfo(meta["display_timezone"])
    names={r["norad_id"]:r["name"] for r in read_rows(root/"inputs/catalog.csv")}
    for period in ["next_24_hours","next_3_days"]:
        render_period(root,period,meta,names,zone)
    a=local(meta["start_utc"],zone)
    body=f'<h1>Satellite visibility forecast</h1><p class="muted">Created {local(meta["run_utc"],zone):%B %d, %Y %I:%M:%S %p %Z}</p><div class="card"><b>Location:</b> {meta["latitude_deg"]:.7f}, {meta["longitude_deg"]:.7f}<br><b>WGS84 ellipsoidal height:</b> {meta["ellipsoidal_height_m"]:g} m<br><b>Prediction starts:</b> {a:%B %d, %Y %I:%M:%S %p %Z}<br><b>TLE snapshot:</b> {esc(Path(meta["selected_tle_original"]).name)} · {meta["catalog_objects"]} catalog objects<br><b>Rank:</b> {meta["capture_window_minutes"]}-minute recording windows, {meta["minimum_satellites"]}+ satellites above {meta["ranking_elevation_deg"]}°<br><b>Sample step:</b> {meta["sample_step_s"]} seconds</div>'
    body+='<nav><a href="next_24_hours/report.html">Next 24 hours: tables, graphs and animations</a><a href="next_3_days/report.html">Next 3 days: tables, graphs and animations</a><a href="next_24_hours/animations/globe_overview.html">24-hour globe</a><a href="next_3_days/animations/globe_overview.html">3-day globe</a></nav>'
    body+=f'<div class="card"><h2>Forecast assumptions</h2><p>Newest dated local TLE is selected once and copied into this run. No internet is needed. The longest horizon ends 72 elapsed hours after the start. Daylight-saving transitions are handled in display dates.</p><p>Maximum element age: {meta["max_element_age_days_start"]:.2f} days at the start; {meta["max_element_age_days_end_72h"]:.2f} days at the 72-hour endpoint. These are ages, not accuracy bounds.</p><p>Geometry uses shared SGP4 with UT1=UTC and zero polar motion/LOD. Counts describe catalog objects above elevation masks; they do not guarantee an active transmitter, clear terrain, received packets, calibration or navigation accuracy.</p></div>'
    body+='<p><a href="inputs/settings_used.ini">Settings used</a> · <a href="inputs/catalog.csv">Catalog and element epochs</a> · <a href="metadata.json">Metadata</a></p>'
    write_page(root/"index.html","Satellite visibility forecast",body)
    (root/"RENDER_COMPLETE.txt").write_text("Tables, plots, standalone HTML animations and index.html generated successfully.\n",encoding="utf-8")
    print("Open "+str(root/"index.html"),flush=True)


if __name__=="__main__":
    main()
