"""Honeywell V5 dashboard — requires Arduino Honeywell_Collector_V5.ino.
Install: py -m pip install pyserial matplotlib
Run: py honeywell_dashboard_v5.py

Absolute altitude (MSL) is computed on the PC from the DPS310 pressure and a
reference you set: the local altimeter setting (QNH, hPa or inHg) or a known
field elevation (m or ft). "Zero" tares relative height at the current spot.
No Arduino changes needed.

Shortcuts: Ctrl+R record / stop · Space pause / resume charts · Enter applies the reference.
"""
import csv
import math
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
import tkinter as tk
from tkinter import messagebox
import numpy as np
import serial
import matplotlib
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

PORT_DEFAULT = 'COM8'
BAUD = 115200
TARGET_HZ = 25.0
COLUMNS = [
    'seq','t_us',
    'ax','ay','az','gx','gy','gz','mx','my','mz',
    'linx','liny','linz','gravx','gravy','gravz',
    'qw','qx','qy','qz',
    'heading_deg','roll_deg','pitch_deg',
    'pressure_hpa','temperature_c','relative_alt_m','baro_new',
    'cal_sys','cal_gyro','cal_accel','cal_mag',
    'sys_status','self_test','sys_error','reference_hpa'
]
INTEGERS = {'seq','t_us','baro_new','cal_sys','cal_gyro','cal_accel','cal_mag','sys_status','self_test','sys_error'}

# Extra columns computed on the PC and appended to the CSV.
EXTRA_COLUMNS = ['abs_alt_m','sea_level_hpa','rel_height_m','rel_baseline_hpa']
STD_SEA_LEVEL_HPA = 1013.25
INHG_TO_HPA = 33.8639
M_TO_FT = 3.28084

# Flip to -1 if the attitude indicator moves the wrong way for how the board is mounted.
ROLL_SIGN = 1
PITCH_SIGN = 1

# ---------------- Theme ----------------
BG        = '#0a101d'
SURFACE   = '#111a2c'
SURFACE_2 = '#0c1424'
BORDER    = '#1f2c44'
TEXT      = '#e8eef8'
MUTED     = '#8a9ab5'
FAINT     = '#55647e'
ACCENT    = '#38bdf8'
GREEN     = '#34d399'
AMBER     = '#fbbf24'
RED       = '#f87171'
VIOLET    = '#a78bfa'
ORANGE    = '#fb923c'
SLATE     = '#94a3b8'
AX_X, AX_Y, AX_Z = '#f87171', '#4ade80', '#60a5fa'   # x red, y green, z blue
SKY       = '#1d4e7e'
GROUND    = '#6e4a2a'
UI_FONT   = 'Segoe UI'
MONO_FONT = 'Consolas'


def font(size, weight='normal'):
    return (UI_FONT, size, weight)


def mono(size, weight='normal'):
    return (MONO_FONT, size, weight)


def mix(c1, c2, t):
    """Blend hex colour c1 toward c2 by t (0..1)."""
    a = [int(c1[i:i+2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i+2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(x + (y - x) * t):02x}' for x, y in zip(a, b))


def fmt(v, spec, dash='—'):
    return spec.format(v) if isinstance(v, (int, float)) and math.isfinite(v) else dash


def pressure_to_altitude(p_hpa, ref_hpa):
    """Height (m) of pressure p above the level where pressure is ref.
    With ref = sea-level pressure this is altitude MSL. Same formula as the Arduino."""
    if not (math.isfinite(p_hpa) and math.isfinite(ref_hpa)) or p_hpa <= 0 or ref_hpa <= 0:
        return math.nan
    return 44330.0 * (1.0 - (p_hpa / ref_hpa) ** 0.1903)


def sea_level_from_altitude(p_hpa, alt_m):
    """Inverse of pressure_to_altitude: sea-level pressure that makes p_hpa read alt_m."""
    return p_hpa / (1.0 - alt_m / 44330.0) ** (1.0 / 0.1903)


def cal_color(level):
    return GREEN if level >= 3 else AMBER if level == 2 else ORANGE if level == 1 else RED


class FlatButton(tk.Label):
    """Flat, colourable button that looks the same on every OS."""
    def __init__(self, parent, text, command, bg, fg, hover=None, padx=16, pady=7, size=10):
        super().__init__(parent, text=text, bg=bg, fg=fg, padx=padx, pady=pady,
                         font=font(size, 'bold'), cursor='hand2')
        self.command = command
        self._bg, self._hover = bg, hover or mix(bg, '#ffffff', .12)
        self._inside = False
        self._style = None
        self.bind('<Button-1>', lambda e: self.command())
        self.bind('<Enter>', lambda e: self._set_inside(True))
        self.bind('<Leave>', lambda e: self._set_inside(False))

    def _set_inside(self, inside):
        self._inside = inside
        self.config(bg=self._hover if inside else self._bg)

    def restyle(self, text, bg, fg, hover=None):
        style = (text, bg, fg, hover)
        if style == self._style:
            return
        self._style = style
        self._bg, self._hover = bg, hover or mix(bg, '#ffffff', .12)
        self.config(text=text, fg=fg, bg=self._hover if self._inside else bg)


class Segmented(tk.Frame):
    """Small segmented control: one of several options is selected."""
    def __init__(self, parent, options, command=None, size=8):
        super().__init__(parent, bg=BORDER, padx=1, pady=1)
        self.command = command
        self.size = size
        self.value = None
        self.labels = {}
        self.set_options(options)

    def set_options(self, options, value=None):
        for w in self.winfo_children():
            w.destroy()
        self.labels = {}
        for opt in options:
            lbl = tk.Label(self, text=opt, bg=SURFACE_2, fg=MUTED, font=font(self.size, 'bold'),
                           padx=9, pady=3, cursor='hand2')
            lbl.pack(side='left')
            lbl.bind('<Button-1>', lambda e, o=opt: self.select(o))
            self.labels[opt] = lbl
        self.select(value or options[0], fire=False)

    def select(self, opt, fire=True):
        self.value = opt
        for o, lbl in self.labels.items():
            on = o == opt
            lbl.config(bg=mix(ACCENT, SURFACE_2, .78) if on else SURFACE_2, fg=ACCENT if on else MUTED)
        if fire and self.command:
            self.command(opt)


class Dashboard:
    def __init__(self, root):
        self.root = root
        root.title('Honeywell | Sensor Telemetry V5')
        root.geometry('1440x910')
        root.minsize(1200,760)
        self.ser = None
        self.stop_event = threading.Event()
        self.thread = None
        self.q = queue.Queue(maxsize=1200)
        self.record_lock = threading.Lock()
        self.file = None
        self.writer = None
        self.file_path = None
        self.rec_start = None
        self.rec_rows = 0
        self.sample_count = 0
        self.rejected = 0
        self.last_t = None
        self.last_seq = None
        self.drop_seq = 0
        self.latest = None
        self.last_wall = None
        self.stale = False
        # Rolling chart buffers (all the same length)
        self.buf = {k: deque(maxlen=400) for k in
                    ('t','roll','pitch','gyro','gx','gy','gz','mag','mx','my','mz','rel')}
        self._snap = None
        self.paused = False
        self.hover_t = None
        self.vec_mode = 'mag'           # 'mag' = |v| only, 'xyz' = per-axis traces
        self.ylims = [None] * 4
        # Altitude references
        self.sea_level_hpa = STD_SEA_LEVEL_HPA
        self.slp_is_set = False
        self.tare_hpa = None            # None = use the Arduino's own baseline
        self.tare_time = None
        self.recent_p = deque(maxlen=50)   # recent fresh pressure readings for calibration / tare
        # IMU peak hold
        self.peak_on = False
        self.peak = {}
        self.dirty = False
        self._alerts_shown = None
        self._kpi_cache = {}
        self.make_icon()
        self.build_ui()
        self.refresh_controls()
        self.set_alerts([('Not connected', 'muted')])
        root.bind('<Control-r>', lambda e: self.toggle_record())
        root.bind('<space>', self.on_space)
        root.after(70,self.pump)
        root.after(300,self.draw_plots)
        root.protocol('WM_DELETE_WINDOW', self.close)

    # ================= UI construction =================
    def make_icon(self):
        img = tk.PhotoImage(width=32, height=32)
        img.put(ACCENT, to=(3, 0, 29, 32))
        img.put(ACCENT, to=(0, 3, 32, 29))
        img.put(ACCENT, to=(1, 1, 31, 31))
        for box in ((9, 8, 13, 24), (19, 8, 23, 24), (13, 14, 19, 18)):
            img.put(BG, to=box)
        self._icon = img
        self.root.iconphoto(True, img)

    def card(self, parent, title=None, gap=8):
        """Bordered card. Returns (outer, inner, header); widgets can be packed right into header."""
        outer = tk.Frame(parent, bg=BORDER)
        inner = tk.Frame(outer, bg=SURFACE, padx=14, pady=11)
        inner.pack(fill='both', expand=True, padx=1, pady=1)
        header = None
        if title:
            header = tk.Frame(inner, bg=SURFACE)
            header.pack(fill='x', pady=(0, gap))
            tk.Label(header, text=title.upper(), bg=SURFACE, fg=MUTED, font=font(8, 'bold')).pack(side='left')
        return outer, inner, header

    def entry(self, parent, var, width):
        return tk.Entry(parent, textvariable=var, width=width, bg=SURFACE_2, fg=TEXT,
                        insertbackground=TEXT, relief='flat', font=mono(10),
                        disabledbackground=SURFACE, disabledforeground=FAINT,
                        highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)

    def build_ui(self):
        r = self.root
        r.configure(bg=BG)

        # ---------- Header ----------
        header = tk.Frame(r, bg=SURFACE)
        header.pack(fill='x')
        tk.Frame(r, bg=BORDER, height=1).pack(fill='x')
        hi = tk.Frame(header, bg=SURFACE, padx=18, pady=11)
        hi.pack(fill='x')
        logo = tk.Canvas(hi, width=38, height=38, bg=SURFACE, highlightthickness=0)
        logo.pack(side='left')
        self.round_rect(logo, 1, 1, 37, 37, 9, fill=ACCENT, outline='')
        logo.create_text(19, 19, text='H', fill=BG, font=font(15, 'bold'))
        titles = tk.Frame(hi, bg=SURFACE)
        titles.pack(side='left', padx=(12, 0))
        tk.Label(titles, text='Honeywell Sensor Telemetry', bg=SURFACE, fg=TEXT,
                 font=font(14, 'bold')).pack(anchor='w')
        tk.Label(titles, text='UMN Senior Design   ·   BNO055 IMU + DPS310 barometer   ·   Data Acquisition V5',
                 bg=SURFACE, fg=MUTED, font=font(9)).pack(anchor='w')

        self.rec_btn = FlatButton(hi, '●  Record', self.toggle_record, SURFACE_2, RED)
        self.rec_btn.pack(side='right', padx=(8, 0))
        self.conn_btn = FlatButton(hi, 'Connect', self.toggle_connect, ACCENT, BG)
        self.conn_btn.pack(side='right', padx=(8, 0))
        self.port = tk.StringVar(value=PORT_DEFAULT)
        self.port_entry = self.entry(hi, self.port, 8)
        self.port_entry.pack(side='right', ipady=5, padx=(6, 0))
        tk.Label(hi, text='PORT', bg=SURFACE, fg=MUTED, font=font(8, 'bold')).pack(side='right')
        pill = tk.Frame(hi, bg=SURFACE_2, padx=12, pady=6)
        pill.pack(side='right', padx=(0, 20))
        self.pill_dot = tk.Canvas(pill, width=10, height=10, bg=SURFACE_2, highlightthickness=0)
        self.pill_dot.pack(side='left')
        self.pill_lbl = tk.Label(pill, text='Disconnected', bg=SURFACE_2, fg=MUTED, font=font(9, 'bold'))
        self.pill_lbl.pack(side='left', padx=(7, 0))

        # ---------- KPI cards ----------
        kpis = tk.Frame(r, bg=BG)
        kpis.pack(fill='x', padx=16, pady=(14, 0))
        self.kpi = {}
        for i, (key, title) in enumerate([('alt', 'Altitude MSL'), ('rel', 'Relative height'),
                                          ('press', 'Pressure'), ('rate', 'Sample rate'),
                                          ('link', 'Link health'), ('cal', 'IMU calibration')]):
            kpis.columnconfigure(i, weight=1, uniform='kpi')
            o, inn, hdr = self.card(kpis, title, gap=2)
            o.grid(row=0, column=i, sticky='nsew', padx=(0 if i == 0 else 10, 0))
            val = tk.Label(inn, text='—', bg=SURFACE, fg=TEXT, font=font(20, 'bold'), anchor='w')
            val.pack(fill='x')
            extra = tk.Frame(inn, bg=SURFACE)
            extra.pack(fill='x')
            sub = tk.Label(inn, text='waiting for data', bg=SURFACE, fg=MUTED, font=font(9), anchor='w')
            sub.pack(fill='x', pady=(2, 0))
            self.kpi[key] = (val, sub, extra, hdr)
        # Zero button on the relative height card
        FlatButton(self.kpi['rel'][3], 'Zero', self.zero_height, SURFACE_2, GREEN,
                   hover=BORDER, padx=9, pady=1, size=8).pack(side='right')
        self.kpi['rel'][0].config(fg=GREEN)        # matches the relative height chart
        tk.Label(self.kpi['rate'][3], text=f'target {TARGET_HZ:.0f} Hz', bg=SURFACE, fg=FAINT,
                 font=font(8)).pack(side='right')
        # Sample-rate bar
        self.rate_bar = tk.Canvas(self.kpi['rate'][2], height=5, bg=SURFACE, highlightthickness=0)
        self.rate_bar.pack(fill='x', pady=(3, 1))
        # Calibration pills
        self.cal_pills = {}
        for name, key in (('S', 'cal_sys'), ('G', 'cal_gyro'), ('A', 'cal_accel'), ('M', 'cal_mag')):
            lbl = tk.Label(self.kpi['cal'][2], text=f'{name} –', bg=SURFACE_2, fg=MUTED,
                           font=mono(9, 'bold'), padx=6, pady=1)
            lbl.pack(side='left', padx=(0, 5), pady=(2, 0))
            self.cal_pills[key] = (lbl, name)

        # ---------- Alert chips (left) + altitude reference (right) ----------
        strip = tk.Frame(r, bg=BG)
        strip.pack(fill='x', padx=16, pady=(10, 0))
        self.alert_row = tk.Frame(strip, bg=BG)
        self.alert_row.pack(side='left', fill='x', expand=True)
        ref = tk.Frame(strip, bg=BG)
        ref.pack(side='right')
        tk.Label(ref, text='ALTITUDE REF', bg=BG, fg=MUTED, font=font(8, 'bold')).pack(side='left', padx=(0, 8))
        self.ref_mode = Segmented(ref, ['QNH', 'Field elev'], self.on_ref_mode)
        self.ref_mode.pack(side='left')
        self.ref_var = tk.StringVar(value=f'{STD_SEA_LEVEL_HPA:.2f}')
        e = self.entry(ref, self.ref_var, 8)
        e.pack(side='left', padx=(8, 4), ipady=2)
        e.bind('<Return>', lambda ev: self.apply_reference())
        self.ref_unit = Segmented(ref, ['hPa', 'inHg'])
        self.ref_unit.pack(side='left')
        FlatButton(ref, 'Apply', self.apply_reference, SURFACE, ACCENT, hover=BORDER,
                   padx=10, pady=3, size=9).pack(side='left', padx=(6, 0))
        self.slp_status = tk.StringVar(value='standard 1013.25 hPa · not set')
        self.slp_status_lbl = tk.Label(ref, textvariable=self.slp_status, bg=BG, fg=AMBER, font=font(8, 'bold'))
        self.slp_status_lbl.pack(side='left', padx=(12, 0))

        # ---------- Status bar (bottom) ----------
        sb = tk.Frame(r, bg=SURFACE)
        sb.pack(side='bottom', fill='x')
        tk.Frame(r, bg=BORDER, height=1).pack(side='bottom', fill='x')
        self.note = tk.StringVar(value='CSV includes raw vectors, quaternion, calibration, diagnostics, MSL and relative height')
        tk.Label(sb, textvariable=self.note, bg=SURFACE, fg=MUTED, font=font(9), anchor='w',
                 padx=16, pady=6).pack(side='left', fill='x', expand=True)
        self.folder_link = tk.Label(sb, text='Open folder', bg=SURFACE, fg=ACCENT, font=font(9, 'bold'),
                                    cursor='hand2', padx=16)
        self.folder_link.pack(side='right')
        self.folder_link.bind('<Button-1>', lambda e: self.open_folder())
        self.info = tk.StringVar(value='Not recording  ·  Ctrl+R record  ·  Space pause charts')
        self.info_lbl = tk.Label(sb, textvariable=self.info, bg=SURFACE, fg=FAINT, font=font(9))
        self.info_lbl.pack(side='right')

        # ---------- Body ----------
        body = tk.Frame(r, bg=BG)
        body.pack(fill='both', expand=True, padx=16, pady=(10, 14))
        side = tk.Frame(body, bg=BG, width=384)
        side.pack(side='left', fill='y')
        side.pack_propagate(False)

        # Attitude card
        o, c, hdr = self.card(side, 'Attitude')
        o.pack(fill='x')
        tk.Label(hdr, text='fused heading not yet validated', bg=SURFACE, fg=FAINT, font=font(8)).pack(side='right')
        row = tk.Frame(c, bg=SURFACE)
        row.pack(fill='x')
        self.compass = tk.Canvas(row, width=174, height=174, bg=SURFACE, highlightthickness=0)
        self.compass.pack(side='left')
        self.horizon = tk.Canvas(row, width=174, height=174, bg=SURFACE, highlightthickness=0)
        self.horizon.pack(side='right')
        read = tk.Frame(c, bg=SURFACE)
        read.pack(fill='x', pady=(8, 0))
        self.att_lbl = {}
        for i, (name, key, color) in enumerate([('Heading', 'heading', TEXT), ('Roll', 'roll', ACCENT), ('Pitch', 'pitch', ORANGE)]):
            read.columnconfigure(i, weight=1, uniform='att')
            tk.Label(read, text=name.upper(), bg=SURFACE, fg=MUTED, font=font(8, 'bold'),
                     anchor='s').grid(row=0, column=i, sticky='ew')
            lbl = tk.Label(read, text='—', bg=SURFACE, fg=color, font=mono(13, 'bold'), width=8, anchor='n')
            lbl.grid(row=1, column=i, sticky='ew')
            self.att_lbl[key] = lbl

        # IMU vectors card
        o, c, hdr = self.card(side, 'IMU vectors')
        o.pack(fill='x', pady=(10, 0))
        self.peak_btn = FlatButton(hdr, 'Peak hold', self.toggle_peak, SURFACE_2, MUTED, hover=BORDER,
                                   padx=8, pady=1, size=8)
        self.peak_btn.pack(side='right')
        grid = tk.Frame(c, bg=SURFACE)
        grid.pack(fill='x')
        for j, h in enumerate(['', 'X', 'Y', 'Z', '|v|']):
            tk.Label(grid, text=h, bg=SURFACE, fg=MUTED, font=font(8, 'bold'),
                     anchor='e').grid(row=0, column=j, sticky='ew', pady=(0, 3), padx=(0, 4 if j else 0))
        grid.columnconfigure(4, weight=1)
        self.cells = {}
        self.vec_mag = {}
        self.vec_rows = [('Accel', 'm/s²', ('ax', 'ay', 'az'), 'acc', SLATE, 20.0),
                         ('Gyro', '°/s', ('gx', 'gy', 'gz'), 'gyro', VIOLET, 60.0),
                         ('Mag', 'µT', ('mx', 'my', 'mz'), 'mag', AMBER, 80.0)]
        for i, (name, unit, keys, mk, color, scale) in enumerate(self.vec_rows, start=1):
            nm = tk.Frame(grid, bg=SURFACE)
            nm.grid(row=i, column=0, sticky='w', pady=2)
            tk.Label(nm, text=name, bg=SURFACE, fg=TEXT, font=font(9, 'bold')).pack(side='left')
            tk.Label(nm, text=unit, bg=SURFACE, fg=FAINT, font=font(8)).pack(side='left', padx=(4, 6))
            for j, k in enumerate(keys, start=1):
                cv = tk.Canvas(grid, width=66, height=24, bg=SURFACE, highlightthickness=0)
                cv.grid(row=i, column=j, padx=(0, 4), pady=2)
                self.cells[k] = (cv, color, scale)
                self.draw_cell(k, math.nan)
            lbl = tk.Label(grid, text='—', bg=SURFACE, fg=color, font=mono(10, 'bold'), anchor='e')
            lbl.grid(row=i, column=4, sticky='ew')
            self.vec_mag[mk] = lbl
        tk.Frame(c, bg=BORDER, height=1).pack(fill='x', pady=(8, 6))
        qrow = tk.Frame(c, bg=SURFACE)
        qrow.pack(fill='x')
        tk.Label(qrow, text='Quaternion', bg=SURFACE, fg=TEXT, font=font(9, 'bold')).pack(side='left')
        self.quat_lbl = tk.Label(qrow, text='w —  x —  y —  z —', bg=SURFACE, fg=MUTED, font=mono(9))
        self.quat_lbl.pack(side='right')
        drow = tk.Frame(c, bg=SURFACE)
        drow.pack(fill='x', pady=(4, 0))
        tk.Label(drow, text='BNO055', bg=SURFACE, fg=TEXT, font=font(9, 'bold')).pack(side='left')
        self.diag_lbl = tk.Label(drow, text='status —  self-test —  error —', bg=SURFACE, fg=MUTED, font=mono(9))
        self.diag_lbl.pack(side='right')

        # ---------- Plots ----------
        o, c, hdr = self.card(body, 'Live telemetry')
        o.pack(side='left', fill='both', expand=True, padx=(14, 0))
        self.pause_btn = FlatButton(hdr, '❚❚  Pause', self.toggle_pause, SURFACE_2, TEXT, hover=BORDER,
                                    padx=10, pady=2, size=8)
        self.pause_btn.pack(side='right')
        self.vec_seg = Segmented(hdr, ['|v|', 'XYZ'], lambda o: self.set_vec_mode('mag' if o == '|v|' else 'xyz'))
        self.vec_seg.pack(side='right', padx=(0, 12))
        tk.Label(hdr, text='GYRO / MAG', bg=SURFACE, fg=FAINT, font=font(8, 'bold')).pack(side='right', padx=(0, 6))
        self.hover_var = tk.StringVar(value='hover a chart to inspect')
        tk.Label(hdr, textvariable=self.hover_var, bg=SURFACE, fg=MUTED, font=mono(9)).pack(side='left', padx=(14, 0))

        matplotlib.rcParams['font.family'] = [UI_FONT, 'DejaVu Sans']
        fig = Figure(figsize=(9, 6.5), dpi=95, facecolor=SURFACE)
        ax0 = fig.add_subplot(2, 2, 1)
        self.axes = [ax0] + [fig.add_subplot(2, 2, i, sharex=ax0) for i in (2, 3, 4)]
        self.plot_defs = [
            dict(title='Roll & pitch', unit='°', slot_w=.30, min_span=10.0, floor0=False,
                 traces=[('roll', 'Roll', ACCENT, 'all', '{:+.1f}°'), ('pitch', 'Pitch', ORANGE, 'all', '{:+.1f}°')]),
            dict(title='Gyroscope', unit='°/s', slot_w=.19, min_span=5.0, floor0=True,
                 traces=[('gyro', '|ω|', VIOLET, 'mag', '{:.2f}'), ('gx', 'x', AX_X, 'xyz', '{:+.2f}'),
                         ('gy', 'y', AX_Y, 'xyz', '{:+.2f}'), ('gz', 'z', AX_Z, 'xyz', '{:+.2f}')]),
            dict(title='Magnetic field', unit='µT', slot_w=.19, min_span=10.0, floor0=True,
                 traces=[('mag', '|B|', AMBER, 'mag', '{:.1f}'), ('mx', 'x', AX_X, 'xyz', '{:+.1f}'),
                         ('my', 'y', AX_Y, 'xyz', '{:+.1f}'), ('mz', 'z', AX_Z, 'xyz', '{:+.1f}')]),
            dict(title='Relative height', unit='m', slot_w=.19, min_span=1.0, floor0=False,
                 traces=[('rel', 'Δh', GREEN, 'all', '{:+.2f} m')]),
        ]
        self.fills = [None] * 4
        self.vlines = []
        for i, (ax, pd) in enumerate(zip(self.axes, self.plot_defs)):
            ax.set_facecolor(SURFACE_2)
            for s in ('top', 'right'):
                ax.spines[s].set_visible(False)
            for s in ('left', 'bottom'):
                ax.spines[s].set_color(BORDER)
            ax.tick_params(colors=MUTED, labelsize=8, length=0, pad=6)
            ax.grid(True, color=BORDER, linewidth=.8)
            ax.set_axisbelow(True)
            ax.set_title(f"{pd['title'].upper()}   {pd['unit']}", loc='left', color=MUTED, fontsize=8.5, fontweight='bold', pad=10)
            if i < 2:
                ax.tick_params(labelbottom=False)        # shared time axis: labels on bottom row only
            else:
                ax.set_xlabel('time (s)', color=FAINT, fontsize=8)
            groups = {}
            for key, name, color, group, spec in pd['traces']:
                groups.setdefault(group, []).append(key)
            pd['tr'] = []
            for key, name, color, group, spec in pd['traces']:
                members = groups[group]
                slot = len(members) - 1 - members.index(key)      # right-to-left
                line, = ax.plot([], [], color=color, lw=1.5, solid_joinstyle='round')
                dot, = ax.plot([], [], 'o', color=color, ms=5.5, mec=SURFACE_2, mew=1.8)
                txt = ax.text(1.0 - slot * pd['slot_w'], 1.035, '', transform=ax.transAxes, ha='right', va='bottom',
                              color=color, fontsize=10, fontweight='bold', family='monospace')
                pd['tr'].append(dict(key=key, name=name, color=color, group=group, fmt=spec,
                                     line=line, dot=dot, text=txt))
            self.vlines.append(ax.axvline(0, color=MUTED, lw=.9, ls='--', visible=False))
        fig.subplots_adjust(left=.07, right=.985, top=.93, bottom=.08, hspace=.28, wspace=.2)
        self.fig = fig
        self.chart = FigureCanvasTkAgg(fig, master=c)
        self.chart.get_tk_widget().configure(bg=SURFACE, highlightthickness=0)
        self.chart.get_tk_widget().pack(fill='both', expand=True)
        self.chart.mpl_connect('motion_notify_event', self.on_motion)
        self.chart.mpl_connect('figure_leave_event', lambda e: self.on_motion(None))
        self.apply_trace_visibility()

        self.draw_compass(math.nan)
        self.draw_horizon(math.nan, math.nan)

    # ================= Drawing helpers =================
    @staticmethod
    def round_rect(c, x1, y1, x2, y2, rad, **kw):
        pts = [x1+rad, y1, x2-rad, y1, x2, y1, x2, y1+rad, x2, y2-rad, x2, y2,
               x2-rad, y2, x1+rad, y2, x1, y2, x1, y2-rad, x1, y1+rad, x1, y1]
        return c.create_polygon(pts, smooth=True, **kw)

    def draw_compass(self, heading):
        c = self.compass
        c.delete('all')
        cx = cy = 87
        rr = 80
        c.create_oval(cx-rr, cy-rr, cx+rr, cy+rr, fill=SURFACE_2, outline=BORDER, width=2)
        for d in range(0, 360, 10):
            a = math.radians(d)
            major = d % 30 == 0
            r1 = rr - (11 if major else 6)
            c.create_line(cx + r1*math.sin(a), cy - r1*math.cos(a),
                          cx + (rr-3)*math.sin(a), cy - (rr-3)*math.cos(a),
                          fill=MUTED if major else FAINT, width=2 if major else 1)
        for txt, d in (('N', 0), ('E', 90), ('S', 180), ('W', 270)):
            a = math.radians(d)
            c.create_text(cx + (rr-24)*math.sin(a), cy - (rr-24)*math.cos(a), text=txt,
                          fill=RED if txt == 'N' else TEXT, font=font(10, 'bold'))
        if math.isfinite(heading):
            a = math.radians(heading)
            ux, uy = math.sin(a), -math.cos(a)        # pointing direction
            px, py = -uy, ux                          # perpendicular
            # muted, thin south tail
            c.create_polygon(cx - ux*(rr-40), cy - uy*(rr-40), cx + px*3, cy + py*3, cx - px*3, cy - py*3,
                             fill=FAINT, outline='')
            # bold north pointer with an arrowhead
            tip = (cx + ux*(rr-8), cy + uy*(rr-8))
            neck = (cx + ux*(rr-30), cy + uy*(rr-30))
            c.create_polygon(cx + px*4, cy + py*4, neck[0] + px*4, neck[1] + py*4,
                             neck[0] + px*10, neck[1] + py*10, *tip,
                             neck[0] - px*10, neck[1] - py*10, neck[0] - px*4, neck[1] - py*4,
                             cx - px*4, cy - py*4, fill=RED, outline='')
        c.create_oval(cx-5, cy-5, cx+5, cy+5, fill=TEXT, outline=SURFACE_2, width=2)

    def draw_horizon(self, roll, pitch):
        c = self.horizon
        c.delete('all')
        cx = cy = 87
        rr = 80
        if not (math.isfinite(roll) and math.isfinite(pitch)):
            c.create_oval(cx-rr, cy-rr, cx+rr, cy+rr, fill=SURFACE_2, outline=BORDER, width=2)
            c.create_text(cx, cy, text='no attitude', fill=FAINT, font=font(9))
            return
        phi = math.radians(ROLL_SIGN * roll)
        ppd = rr / 35.0                              # pixels per degree of pitch
        dx, dy = math.cos(phi), -math.sin(phi)       # along the horizon
        nx, ny = math.sin(phi), math.cos(phi)        # toward the ground
        off = PITCH_SIGN * pitch * ppd
        p0 = (cx + nx*off, cy + ny*off)

        def side(q):
            return (q[0]-p0[0])*nx + (q[1]-p0[1])*ny

        square = [(cx-rr, cy-rr), (cx+rr, cy-rr), (cx+rr, cy+rr), (cx-rr, cy+rr)]
        ground = []
        for i in range(4):
            a, b = square[i], square[(i+1) % 4]
            fa, fb = side(a), side(b)
            if fa >= 0:
                ground.append(a)
            if (fa >= 0) != (fb >= 0):
                t = fa / (fa - fb)
                ground.append((a[0] + t*(b[0]-a[0]), a[1] + t*(b[1]-a[1])))
        c.create_rectangle(cx-rr, cy-rr, cx+rr, cy+rr, fill=SKY, outline='')
        if len(ground) >= 3:
            c.create_polygon(*[v for pt in ground for v in pt], fill=GROUND, outline='')

        def chord(p, half=None):
            """Segment of the line through p (along the horizon) inside the dial."""
            ox, oy = p[0]-cx, p[1]-cy
            b = ox*dx + oy*dy
            disc = b*b - (ox*ox + oy*oy - (rr-1)**2)
            if disc <= 0:
                return None
            t1, t2 = -b - math.sqrt(disc), -b + math.sqrt(disc)
            if half is not None:
                t1, t2 = max(t1, -half), min(t2, half)
                if t1 >= t2:
                    return None
            return (p[0]+t1*dx, p[1]+t1*dy, p[0]+t2*dx, p[1]+t2*dy)

        seg = chord(p0)
        if seg:
            c.create_line(*seg, fill='#ffffff', width=2)
        for k in (-20, -10, 10, 20):                 # pitch ladder with numerals
            q = (p0[0] - nx*k*ppd, p0[1] - ny*k*ppd)
            if math.hypot(q[0]-cx, q[1]-cy) < rr - 20:
                half = 14 if abs(k) == 10 else 22
                seg = chord(q, half=half)
                if seg:
                    c.create_line(*seg, fill='#dbe7f5', width=1)
                    for sgn in (-1, 1):
                        tx, ty = q[0] + sgn*dx*(half+10), q[1] + sgn*dy*(half+10)
                        if math.hypot(tx-cx, ty-cy) < rr - 8:
                            c.create_text(tx, ty, text=str(abs(k)), fill='#dbe7f5', font=font(7, 'bold'))
        # fixed bank-angle scale on the top arc
        for b in (-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60):
            a = math.radians(b)
            major = b in (0, -30, 30, -60, 60)
            r1 = rr - (12 if major else 7)
            c.create_line(cx + r1*math.sin(a), cy - r1*math.cos(a),
                          cx + (rr-2)*math.sin(a), cy - (rr-2)*math.cos(a),
                          fill='#ffffff', width=2 if b == 0 else 1)
        # roll pointer moves with the horizon
        ux, uy = -math.sin(phi), -math.cos(phi)
        tip = (cx + ux*(rr-13), cy + uy*(rr-13))
        base = (cx + ux*(rr-24), cy + uy*(rr-24))
        px, py = -uy, ux
        c.create_polygon(*tip, base[0] + px*6, base[1] + py*6, base[0] - px*6, base[1] - py*6,
                         fill=ORANGE, outline='')
        # mask the square's corners into a round dial
        c.create_oval(cx-rr-20, cy-rr-20, cx+rr+20, cy+rr+20, outline=SURFACE, width=40)
        c.create_oval(cx-rr, cy-rr, cx+rr, cy+rr, outline=BORDER, width=2)
        # fixed aircraft symbol
        c.create_line(cx-44, cy, cx-16, cy, cx-16, cy+8, fill=ORANGE, width=3, capstyle='round', joinstyle='round')
        c.create_line(cx+44, cy, cx+16, cy, cx+16, cy+8, fill=ORANGE, width=3, capstyle='round', joinstyle='round')
        c.create_oval(cx-3, cy-3, cx+3, cy+3, fill=ORANGE, outline='')

    def draw_cell(self, key, value):
        """IMU value with a bar growing left/right from the centre of the cell."""
        cv, color, scale = self.cells[key]
        cv.delete('all')
        w, h = 66, 24
        mid = w / 2
        cv.create_text(w-2, 9, text=fmt(value, '{:+.2f}'), anchor='e', fill=TEXT, font=mono(10))
        cv.create_rectangle(2, 19, w-2, 21, fill=BORDER, outline='')
        cv.create_line(mid, 17, mid, 23, fill=FAINT)
        if math.isfinite(value):
            frac = max(-1.0, min(1.0, value / scale))
            x2 = mid + frac * (mid - 2)
            cv.create_rectangle(min(mid, x2), 18, max(mid, x2), 22, fill=color, outline='')

    def set_alerts(self, alerts):
        """alerts: list of (text, level) where level is ok / warn / err / muted."""
        key = tuple(alerts)
        if key == self._alerts_shown:
            return
        self._alerts_shown = key
        for w in self.alert_row.winfo_children():
            w.destroy()
        colors = {'ok': GREEN, 'warn': AMBER, 'err': RED, 'muted': MUTED}
        for text, level in alerts:
            col = colors[level]
            tk.Label(self.alert_row, text='●  ' + text, bg=mix(col, BG, .84), fg=col,
                     font=font(8, 'bold'), padx=11, pady=4).pack(side='left', padx=(0, 8))

    def set_pill(self, text, color):
        if getattr(self, '_pill', None) == (text, color):
            return
        self._pill = (text, color)
        self.pill_dot.delete('all')
        self.pill_dot.create_oval(1, 1, 9, 9, fill=color, outline='')
        self.pill_lbl.config(text=text, fg=color if color != FAINT else MUTED)

    def refresh_controls(self):
        if self.ser is None:
            self.conn_btn.restyle('Connect', ACCENT, BG)
            self.port_entry.config(state='normal')
            self.set_pill('Disconnected', FAINT)
        else:
            self.conn_btn.restyle('Disconnect', SURFACE_2, TEXT, hover=BORDER)
            self.port_entry.config(state='disabled')
            if self.stale:
                self.set_pill('No data', AMBER)
            elif self.file is not None:
                self.set_pill('Recording', RED)
            else:
                self.set_pill(f'Live  ·  {BAUD} baud', GREEN)
        if self.file is not None:
            el = int(time.monotonic() - (self.rec_start or time.monotonic()))
            clock = f'{el//60:02d}:{el%60:02d}'
            self.rec_btn.restyle(f'■  Stop   {clock}', RED, BG)
            self.info.set(f'●  REC {clock}  ·  {self.rec_rows:,} rows  ·  {os.path.basename(self.file_path)}')
            self.info_lbl.config(fg=RED)
        else:
            self.rec_btn.restyle('●  Record', SURFACE_2, RED, hover=BORDER)
            last = f'Last log: {os.path.basename(self.file_path)}' if self.file_path else 'Not recording'
            self.info.set(f'{last}  ·  Ctrl+R record  ·  Space pause charts')
            self.info_lbl.config(fg=FAINT)

    # ================= Altitude references =================
    def on_ref_mode(self, mode):
        if mode == 'QNH':
            self.ref_unit.set_options(['hPa', 'inHg'])
            self.ref_var.set(f'{self.sea_level_hpa:.2f}')
        else:
            self.ref_unit.set_options(['m', 'ft'])
            self.ref_var.set('')

    def apply_reference(self):
        try:
            v = float(self.ref_var.get().strip())
        except ValueError:
            messagebox.showerror('Altitude reference', 'Enter a number.')
            return
        unit = self.ref_unit.value
        if self.ref_mode.value == 'QNH':
            hpa = v * INHG_TO_HPA if unit == 'inHg' else v
            if not 870.0 <= hpa <= 1085.0:
                messagebox.showerror('Altitude reference',
                                     f'{v:g} {unit} is outside the normal sea-level range (870–1085 hPa / 25.7–32.0 inHg).\n'
                                     'Check the unit toggle.')
                return
            how = 'QNH set'
        else:
            h = v / M_TO_FT if unit == 'ft' else v
            if not -500.0 <= h <= 9000.0:
                messagebox.showerror('Altitude reference', 'Elevation must be between -500 and 9000 m.')
                return
            ps = [p for p in self.recent_p if math.isfinite(p)]
            if len(ps) < 10:
                messagebox.showinfo('Need barometer data', 'Connect and wait a few seconds for pressure readings first.')
                return
            hpa = sea_level_from_altitude(sum(ps)/len(ps), h)
            how = f'from {h:.1f} m / {h*M_TO_FT:.0f} ft'
        self.sea_level_hpa = hpa
        self.slp_is_set = True
        self.slp_status.set(f'✓  {hpa:.2f} hPa  ·  {hpa/INHG_TO_HPA:.2f} inHg  ·  {how} {datetime.now():%H:%M}')
        self.slp_status_lbl.config(fg=GREEN)

    def zero_height(self):
        ps = [p for p in list(self.recent_p)[-20:] if math.isfinite(p)]
        if len(ps) < 5:
            messagebox.showinfo('Zero height', 'Connect and wait a few seconds for pressure readings first.')
            return
        self.tare_hpa = sum(ps) / len(ps)
        self.tare_time = datetime.now()
        self.ylims[3] = None
        self.note.set(f'Relative height zeroed at {self.tare_hpa:.2f} hPa ({self.tare_time:%H:%M:%S})')

    # ================= Controls =================
    def toggle_connect(self):
        if self.ser is None:
            self.connect()
        else:
            self.disconnect()

    def toggle_record(self):
        if self.file is None:
            self.start_record()
        else:
            self.stop_record()

    def toggle_pause(self):
        self.paused = not self.paused
        if self.paused:
            self.pause_btn.restyle('▶  Resume', AMBER, BG)
        else:
            self.pause_btn.restyle('❚❚  Pause', SURFACE_2, TEXT, hover=BORDER)
            self.dirty = True
        self.update_overlay()

    def on_space(self, event):
        if isinstance(self.root.focus_get(), tk.Entry):
            return
        self.toggle_pause()
        return 'break'

    def set_vec_mode(self, mode):
        self.vec_mode = mode
        self.ylims[1] = self.ylims[2] = None
        self.apply_trace_visibility()
        self.render()

    def apply_trace_visibility(self):
        for pd in self.plot_defs:
            for tr in pd['tr']:
                show = tr['group'] in ('all', self.vec_mode)
                for art in (tr['line'], tr['dot'], tr['text']):
                    art.set_visible(show)

    def toggle_peak(self):
        self.peak_on = not self.peak_on
        self.peak = {}
        if self.peak_on:
            self.peak_btn.restyle('Peak hold  ON', mix(AMBER, SURFACE, .75), AMBER)
        else:
            self.peak_btn.restyle('Peak hold', SURFACE_2, MUTED, hover=BORDER)

    def open_folder(self):
        folder = os.path.dirname(self.file_path) if self.file_path else os.path.dirname(os.path.abspath(__file__))
        try:
            if os.name == 'nt':
                os.startfile(folder)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', folder])
            else:
                subprocess.Popen(['xdg-open', folder])
        except Exception as exc:
            messagebox.showerror('Open folder', str(exc))

    def connect(self):
        if self.ser is not None:return
        try:
            ser=serial.Serial(self.port.get().strip(),BAUD,timeout=.25)
            self.ser=ser
            self.stale=False
            self.last_wall=time.monotonic()
            self.stop_event.clear()
            self.thread=threading.Thread(target=self.worker,args=(ser,),daemon=True)
            self.thread.start()
            self.set_alerts([('Connected, waiting for data', 'muted')])
        except Exception as exc:
            messagebox.showerror('Connection error',str(exc))
        self.refresh_controls()

    def disconnect(self):
        self.stop_event.set()
        self.stop_record()
        if self.thread and self.thread.is_alive(): self.thread.join(timeout=.7)
        if self.ser is not None:
            try:self.ser.close()
            except Exception:pass
        self.ser=None
        self.stale=False
        self.set_alerts([('Not connected', 'muted')])
        self.refresh_controls()

    def start_record(self):
        if self.ser is None:
            messagebox.showinfo('Connect first','Connect the Arduino before recording.')
            return
        with self.record_lock:
            if self.file:return
            folder=os.path.dirname(os.path.abspath(__file__))
            self.file_path=os.path.join(folder,'HoneywellV5_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.csv')
            self.file=open(self.file_path,'w',newline='',encoding='utf-8')
            self.writer=csv.writer(self.file)
            self.writer.writerow(['pc_received_utc']+COLUMNS+EXTRA_COLUMNS)
            self.file.flush()
            self.rec_start=time.monotonic()
            self.rec_rows=0
        self.note.set('Recording  →  '+self.file_path)
        self.refresh_controls()

    def stop_record(self):
        with self.record_lock:
            if self.file:
                self.file.flush();self.file.close();self.file=None;self.writer=None
                self.note.set(f'Saved {self.rec_rows:,} rows  →  {self.file_path}')
        self.refresh_controls()

    def enqueue(self,kind,payload):
        try:self.q.put_nowait((kind,payload))
        except queue.Full:
            try:self.q.get_nowait()
            except queue.Empty:pass
            try:self.q.put_nowait((kind,payload))
            except queue.Full:pass

    # ================= Serial reader (background thread) =================
    def derive(self, sample):
        """Add PC-computed fields to a parsed sample; returns the extra CSV values."""
        slp = self.sea_level_hpa
        abs_alt = pressure_to_altitude(sample['pressure_hpa'], slp)
        tare = self.tare_hpa
        if tare is not None:
            rel, base = pressure_to_altitude(sample['pressure_hpa'], tare), tare
        else:
            rel, base = sample['relative_alt_m'], sample['reference_hpa']
        sample['abs_alt_m'] = abs_alt
        sample['abs_alt_ft'] = abs_alt * M_TO_FT
        sample['sea_level_hpa'] = slp
        sample['rel_m'] = rel
        sample['rel_base_hpa'] = base
        return [f'{abs_alt:.3f}', f'{slp:.2f}', f'{rel:.3f}', f'{base:.3f}']

    def worker(self,ser):
        wrote=0
        ser.reset_input_buffer()   # drop stale bytes from before/during the Uno reset
        synced=False               # throw away the first (possibly partial) line
        while not self.stop_event.is_set():
            try:
                line=ser.readline()
                if not line:continue
                if not line.endswith(b'\n'):   # readline timed out mid-line
                    self.enqueue('bad','Partial line (timeout): '+line[:60].decode('ascii','replace'))
                    continue
                if not synced:
                    synced=True
                    continue
                raw=line.decode('ascii',errors='replace').strip()
                if not raw:continue
                if not raw.startswith('DATA,'):
                    self.enqueue('info',raw)
                    continue
                values=raw.split(',')[1:]
                if values and values[-1]=='END':
                    values.pop()
                else:
                    self.enqueue('bad','Missing END: '+raw[-60:])
                    continue
                if len(values)!=len(COLUMNS):
                    self.enqueue('bad',f'Bad column count: {len(values)} | {raw[:60]}')
                    continue
                sample={}
                for key,value in zip(COLUMNS,values):
                    sample[key]=int(value) if key in INTEGERS else float(value)
                extra=self.derive(sample)
                # Save valid-format raw data, INCLUDING high-motion spikes and suspicious values.
                with self.record_lock:
                    if self.writer:
                        self.writer.writerow([datetime.utcnow().isoformat(timespec='milliseconds')+'Z']+values+extra)
                        wrote+=1
                        self.rec_rows+=1
                        if wrote%20==0:self.file.flush()
                self.enqueue('data',sample)
            except (ValueError,OverflowError) as exc:
                self.enqueue('bad','Parse error: '+str(exc))
            except (serial.SerialException,OSError) as exc:
                self.enqueue('bad','Serial connection lost: '+str(exc))
                break
        self.enqueue('info','Reader stopped')

    # ================= UI update loop =================
    def pump(self):
        recent=None
        for _ in range(300):
            try:kind,item=self.q.get_nowait()
            except queue.Empty:break
            if kind=='data':
                self.sample_count+=1
                if self.last_seq is not None and item['seq']>self.last_seq+1:
                    self.drop_seq += item['seq']-self.last_seq-1
                self.last_seq=item['seq']
                recent=item
                self.track(item)
            elif kind=='bad':
                self.rejected+=1
                self.note.set(datetime.now().strftime('%H:%M:%S')+'   '+str(item))
            elif kind=='info' and ('ERROR' in item or 'INFO' in item):
                self.note.set(str(item))
        if recent is not None:self.update_labels(recent)
        self.root.after(70,self.pump)

    def track(self,s):
        t=s['t_us']/1e6
        if self.last_t is not None and t < self.last_t: # Arduino reset / micros rollover
            for d in self.buf.values():d.clear()
        self.last_t=t
        b=self.buf
        b['t'].append(t)
        b['roll'].append(s['roll_deg']);b['pitch'].append(s['pitch_deg'])
        for k in ('gx','gy','gz','mx','my','mz'):b[k].append(s[k])
        b['gyro'].append(math.sqrt(s['gx']**2+s['gy']**2+s['gz']**2))
        b['mag'].append(math.sqrt(s['mx']**2+s['my']**2+s['mz']**2))
        b['rel'].append(s['rel_m'])
        if s['baro_new'] and math.isfinite(s['pressure_hpa']):
            self.recent_p.append(s['pressure_hpa'])
        self.latest=s
        self.last_wall=time.monotonic()
        if self.stale:
            self.stale=False
            self.refresh_controls()
        self.dirty=True

    def set_kpi(self, key, value=None, sub=None, value_fg=None, sub_fg=MUTED):
        """Update a KPI card, touching Tk only when something changed."""
        val_lbl, sub_lbl, _, _ = self.kpi[key]
        state = (value, sub, value_fg, sub_fg)
        if self._kpi_cache.get(key) == state:
            return
        self._kpi_cache[key] = state
        if value is not None:
            val_lbl.config(text=value)
            if value_fg:
                val_lbl.config(fg=value_fg)
        if sub is not None:
            sub_lbl.config(text=sub, fg=sub_fg)

    def update_labels(self,s):
        heading,roll,pitch=s['heading_deg'],s['roll_deg'],s['pitch_deg']
        self.draw_compass(heading)
        self.draw_horizon(roll,pitch)
        self.att_lbl['heading'].config(text=fmt(heading,'{:.1f}°'))
        self.att_lbl['roll'].config(text=fmt(roll,'{:+.1f}°'))
        self.att_lbl['pitch'].config(text=fmt(pitch,'{:+.1f}°'))

        # IMU table (+ optional peak hold)
        mags={}
        for name,unit,keys,mk,color,scale in self.vec_rows:
            for k in keys:
                v=s[k]
                if self.peak_on and math.isfinite(v):
                    if abs(v)>abs(self.peak.get(k,0.0)):self.peak[k]=v
                    v=self.peak[k]
                self.draw_cell(k,v)
            mags[mk]=math.sqrt(sum(s[k]**2 for k in keys))
            self.vec_mag[mk].config(text=fmt(mags[mk],'{:.2f}'))
        self.quat_lbl.config(text='w {}  x {}  y {}  z {}'.format(*(fmt(s[k],'{:+.2f}') for k in ('qw','qx','qy','qz'))))
        self.diag_lbl.config(text=f"status {s['sys_status']}  self-test 0x{s['self_test']:02X}  error {s['sys_error']}",
                             fg=RED if s['sys_error'] else MUTED)

        # ---- KPI cards ----
        if self.slp_is_set:
            alt_sub,alt_fg=f"{fmt(s['abs_alt_ft'],'{:,.0f}')} ft  ·  QNH {self.sea_level_hpa:.1f} hPa",MUTED
        else:
            alt_sub,alt_fg=f"{fmt(s['abs_alt_ft'],'{:,.0f}')} ft  ·  set altitude ref",AMBER
        self.set_kpi('alt',fmt(s['abs_alt_m'],'{:.1f} m'),alt_sub,sub_fg=alt_fg)
        if self.tare_hpa is not None:
            rel_sub=f'zeroed {self.tare_time:%H:%M}  ·  {self.tare_hpa:.2f} hPa'
        elif math.isfinite(s['reference_hpa']):
            rel_sub=f"Arduino baseline  ·  {s['reference_hpa']:.2f} hPa"
        else:
            rel_sub='baseline pending'
        self.set_kpi('rel',fmt(s['rel_m'],'{:+.2f} m'),rel_sub)
        self.set_kpi('press',fmt(s['pressure_hpa'],'{:.2f} hPa'),f"{fmt(s['temperature_c'],'{:.1f}')} °C board temp")

        t=np.fromiter(self.buf['t'],float)
        if len(t)>2 and t[-1]>t[0]:
            rate=(len(t)-1)/(t[-1]-t[0])
            dts=np.diff(t[-100:])*1000
            ratio=rate/TARGET_HZ
            rc=GREEN if abs(1-ratio)<=.05 else AMBER if ratio>=.7 else RED
            self.set_kpi('rate',f'{rate:.1f} Hz',f'dt {dts.mean():.0f} ms  ·  max {dts.max():.0f} ms',value_fg=rc)
            self.draw_rate_bar(ratio,rc)
        clean=self.drop_seq==0 and self.rejected==0
        self.set_kpi('link','Clean' if clean else f'{self.drop_seq} skipped',
                     f'{self.rejected} parse rejects  ·  {self.sample_count:,} samples',value_fg=GREEN if clean else AMBER)

        levels={k:s[k] for k in ('cal_sys','cal_gyro','cal_accel','cal_mag')}
        ready=sum(1 for v in levels.values() if v>=3)
        if levels['cal_mag']<3:hint,hfg='Mag: move board in a figure-8',AMBER
        elif levels['cal_accel']<3:hint,hfg='Accel: hold still in ~6 poses',AMBER
        elif levels['cal_gyro']<3:hint,hfg='Gyro: keep still a few seconds',AMBER
        elif levels['cal_sys']<3:hint,hfg='Sys: keep moving gently',AMBER
        else:hint,hfg='All subsystems calibrated',GREEN
        self.set_kpi('cal',f'{ready} / 4 ready',hint,value_fg=GREEN if ready==4 else AMBER,sub_fg=hfg)
        for key,(lbl,name) in self.cal_pills.items():
            col=cal_color(levels[key])
            lbl.config(text=f'{name} {levels[key]}',fg=col,bg=mix(col,SURFACE,.82))

        # ---- Alerts (calibration detail lives in its own card) ----
        alerts=[]
        if s['sys_error']!=0:alerts.append((f"BNO055 system error {s['sys_error']}",'err'))
        if not math.isfinite(s['reference_hpa']):alerts.append(('Baro baseline not ready','warn'))
        if mags['mag']<20 or mags['mag']>80:alerts.append(('Magnetic field out of check range','warn'))
        if mags['acc']>25:alerts.append(('High dynamic acceleration','warn'))
        if not self.slp_is_set:alerts.append(('Altitude uses standard 1013.25 hPa','warn'))
        if not alerts:alerts.append(('All basic checks passed (not an accuracy guarantee)','ok'))
        self.set_alerts(alerts)

    def draw_rate_bar(self, ratio, color):
        cv = self.rate_bar
        cv.delete('all')
        w = max(cv.winfo_width(), 100)
        full = 1.2
        cv.create_rectangle(0, 0, w, 5, fill=BORDER, outline='')
        cv.create_rectangle(0, 0, w * min(ratio, full) / full, 5, fill=color, outline='')
        tx = w / full
        cv.create_line(tx, 0, tx, 5, fill=TEXT, width=2)

    # ================= Charts =================
    def draw_plots(self):
        if not self.paused and self.dirty and len(self.buf['t'])>1:
            self._snap={k:np.fromiter(v,float) for k,v in self.buf.items()}
            self.render()
            self.dirty=False
        if self.ser and self.last_wall and time.monotonic()-self.last_wall>3:
            self.stale=True
            self.set_alerts([('No new data for over 3 seconds','err')])
        self.refresh_controls()
        self.root.after(300,self.draw_plots)

    def render(self):
        snap=self._snap
        if snap is None or len(snap['t'])<2:
            return
        xs=snap['t']
        self.axes[0].set_xlim(xs[0],xs[-1]+.01)
        for i,(ax,pd) in enumerate(zip(self.axes,self.plot_defs)):
            vis=[]
            for tr in pd['tr']:
                if tr['group'] in ('all',self.vec_mode):
                    y=snap[tr['key']]
                    tr['line'].set_data(xs,y)
                    tr['dot'].set_data([xs[-1]],[y[-1]])
                    vis.append((tr,y))
            if self.fills[i] is not None:
                self.fills[i].remove()
                self.fills[i]=None
            finite=[y[np.isfinite(y)] for _,y in vis]
            allv=np.concatenate(finite) if finite else np.array([])
            if allv.size==0:
                continue
            lo,hi=float(allv.min()),float(allv.max())
            pad=(hi-lo)*.12
            lo,hi=lo-pad,hi+pad
            if hi-lo<pd['min_span']:                     # deadband: quiet noise stays visually flat
                mid=(hi+lo)/2
                lo,hi=mid-pd['min_span']/2,mid+pd['min_span']/2
            if pd['floor0'] and self.vec_mode=='mag' and lo<0:   # magnitudes can't be negative
                hi-=lo;lo=0.0
            cur=self.ylims[i]
            if cur and cur[0]<=lo and cur[1]>=hi and (cur[1]-cur[0])<=1.8*(hi-lo):
                lo,hi=cur                                # hysteresis: don't rescale for small changes
            else:
                self.ylims[i]=(lo,hi)
            ax.set_ylim(lo,hi)
            if len(vis)==1:
                tr,y=vis[0]
                self.fills[i]=ax.fill_between(xs,y,lo,where=np.isfinite(y),color=tr['color'],alpha=.06,linewidth=0)
        self.update_overlay(draw=False)
        self.chart.draw_idle()

    def on_motion(self, ev):
        if ev is not None and ev.inaxes in self.axes and ev.xdata is not None:
            self.hover_t=ev.xdata
        else:
            self.hover_t=None
        self.update_overlay()

    def update_overlay(self, draw=True):
        """Crosshair + value read-outs: hovered sample if hovering, otherwise the newest."""
        snap=self._snap
        if snap is None or len(snap['t'])==0:
            return
        xs=snap['t']
        if self.hover_t is not None:
            idx=int(np.clip(np.searchsorted(xs,self.hover_t),0,len(xs)-1))
            if idx>0 and abs(xs[idx-1]-self.hover_t)<abs(xs[idx]-self.hover_t):idx-=1
            for v in self.vlines:
                v.set_xdata([xs[idx],xs[idx]]);v.set_visible(True)
            self.hover_var.set(f't = {xs[idx]:.2f} s'+('   ·   PAUSED' if self.paused else ''))
        else:
            idx=len(xs)-1
            for v in self.vlines:v.set_visible(False)
            self.hover_var.set('PAUSED  ·  hover to inspect  ·  logging continues' if self.paused else 'hover a chart to inspect')
        for pd in self.plot_defs:
            for tr in pd['tr']:
                if tr['group'] in ('all',self.vec_mode):
                    tr['text'].set_text(f"{tr['name']} {fmt(float(snap[tr['key']][idx]),tr['fmt'])}")
        if draw:self.chart.draw_idle()

    def close(self):
        self.disconnect()
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk()
    Dashboard(root)
    root.mainloop()
