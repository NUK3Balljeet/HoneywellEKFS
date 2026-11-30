"""Honeywell live sensor dashboard - UNO/BNO055/DPS310 CSV serial stream.
Run: py -m pip install pyserial matplotlib
     py honeywell_dashboard_v2.py
"""
import csv
import math
import os
import queue
import threading
import time
from collections import deque
from datetime import datetime

import tkinter as tk
from tkinter import ttk, messagebox
import serial
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

PORT = "COM8"
BAUD = 115200
COLUMNS = [
    "time_ms", "ax", "ay", "az", "linear_x", "linear_y", "linear_z",
    "gx", "gy", "gz", "mx", "my", "mz", "heading_deg", "roll_deg",
    "pitch_deg", "pressure_hpa", "temperature_c", "relative_alt_m",
    "cal_sys", "cal_gyro", "cal_accel", "cal_mag"
]


class Dashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("Honeywell | Live Sensor Dashboard V3")
        self.root.geometry("1370x850")
        self.root.minsize(1050, 670)
        self.root.configure(bg="#101821")
        self.q = queue.Queue(maxsize=800)
        self.stop_event = threading.Event()
        self.thread = None
        self.ser = None
        self.connected = False
        self.recording = False
        self.file = None
        self.writer = None
        self.file_path = None
        self.samples = 0
        self.invalid = 0
        self.bad_baro = 0
        self.heading_warn = 0
        self.mode = "--"
        self.last_sample_wall = None
        self.recent_mag = deque(maxlen=20)
        self.recent_heading = deque(maxlen=20)
        self.quality = tk.StringVar(value="WAITING FOR DATA")
        self.latest = None
        self.last_time = None
        self.t = deque(maxlen=250)
        self.head = deque(maxlen=250)
        self.acc = deque(maxlen=250)
        self.gyro = deque(maxlen=250)
        self.press = deque(maxlen=250)
        self.build_ui()
        self.root.after(60, self.pump)
        self.root.after(250, self.refresh)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#101821")
        style.configure("TLabel", background="#101821", foreground="#dce8f2", font=("Segoe UI", 10))
        style.configure("TButton", font=("Segoe UI", 10), padding=(10, 7))
        style.configure("TEntry", padding=6)

        top = ttk.Frame(self.root, padding=14)
        top.pack(fill="x")
        ttk.Label(top, text="HONEYWELL  /  SENSOR TELEMETRY", font=("Segoe UI", 15, "bold")).pack(side="left", padx=(0, 22))
        ttk.Label(top, text="PORT").pack(side="left", padx=(0, 6))
        self.port_var = tk.StringVar(value=PORT)
        ttk.Entry(top, width=9, textvariable=self.port_var).pack(side="left")
        self.connect_btn = ttk.Button(top, text="Connect", command=self.connect)
        self.connect_btn.pack(side="left", padx=(10, 5))
        self.disconnect_btn = ttk.Button(top, text="Disconnect", command=self.disconnect)
        self.disconnect_btn.pack(side="left")
        self.start_btn = ttk.Button(top, text="●  Record", command=self.start_record)
        self.start_btn.pack(side="left", padx=(15, 5))
        self.stop_btn = ttk.Button(top, text="■  Stop", command=self.stop_record)
        self.stop_btn.pack(side="left")
        self.status = tk.StringVar(value="● Disconnected")
        ttk.Label(top, textvariable=self.status).pack(side="right")

        self.summary = tk.StringVar(value="Waiting for serial data | 115200 baud | No recording")
        ttk.Label(self.root, textvariable=self.summary, padding=(17, 0, 0, 6)).pack(fill="x")
        ttk.Label(self.root, textvariable=self.quality, padding=(17, 0, 0, 10), foreground="#ffcc88").pack(fill="x")

        container = ttk.Frame(self.root, padding=(14, 0, 14, 14))
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(0, weight=1)
        left = tk.Frame(container, bg="#182431", width=325)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        left.grid_propagate(False)
        right = tk.Frame(container, bg="#182431")
        right.grid(row=0, column=1, sticky="nsew")

        self.big_heading = tk.Label(left, text="---.-°", font=("Segoe UI", 35, "bold"), bg="#182431", fg="#7cdbff")
        self.big_heading.pack(pady=(20, 0))
        tk.Label(left, text="MAGNETIC HEADING  •  NOT VALIDATED", font=("Segoe UI", 9), bg="#182431", fg="#91a8ba").pack()
        self.compass = tk.Canvas(left, width=210, height=210, bg="#182431", highlightthickness=0)
        self.compass.pack(pady=(3, 14))
        self.draw_compass(0)
        self.metric = {}
        for title, fields in [
            ("ORIENTATION", [("Roll", "roll_deg", "°"), ("Pitch", "pitch_deg", "°")]),
            ("ACCELERATION", [("Ax", "ax", "m/s²"), ("Ay", "ay", "m/s²"), ("Az", "az", "m/s²")]),
            ("ANGULAR VELOCITY", [("Gx", "gx", "°/s"), ("Gy", "gy", "°/s"), ("Gz", "gz", "°/s")]),
            ("MAGNETIC FIELD", [("Mx", "mx", "µT"), ("My", "my", "µT"), ("Mz", "mz", "µT")]),
            ("BAROMETER", [("Pressure", "pressure_hpa", "hPa"), ("Temp", "temperature_c", "°C"), ("Rel. alt", "relative_alt_m", "m")]),
            ("CALIBRATION", [("System", "cal_sys", "/3"), ("Gyro", "cal_gyro", "/3"), ("Accel", "cal_accel", "/3"), ("Mag", "cal_mag", "/3")]),
        ]:
            tk.Label(left, text=title, anchor="w", bg="#182431", fg="#7cdbff", font=("Segoe UI", 9, "bold")).pack(fill="x", padx=18, pady=(8, 2))
            line = tk.Frame(left, bg="#182431")
            line.pack(fill="x", padx=18)
            for label, key, units in fields:
                val = tk.StringVar(value=f"{label}: --")
                self.metric[key] = (val, label, units)
                tk.Label(line, textvariable=val, anchor="w", width=24 if len(fields) < 3 else 13,
                         bg="#182431", fg="#e3ebf4", font=("Consolas", 9)).pack(side="left")

        fig = Figure(figsize=(9, 7), dpi=96, facecolor="#182431")
        self.axs = [fig.add_subplot(221), fig.add_subplot(222), fig.add_subplot(223), fig.add_subplot(224)]
        titles = ["Heading (°)", "Acceleration magnitude (m/s²)", "Gyro magnitude (°/s)", "Pressure (hPa)"]
        self.lines = []
        for ax, title in zip(self.axs, titles):
            ax.set_facecolor("#111b27")
            ax.set_title(title, color="#e3ebf4", fontsize=11)
            ax.tick_params(colors="#a8b9c8", labelsize=8)
            for spine in ax.spines.values():
                spine.set_color("#526578")
            ax.grid(alpha=0.18, color="white")
            ax.set_xlabel("Time since Arduino boot (s)", color="#a8b9c8", fontsize=8)
            (line,) = ax.plot([], [], color="#67c9f4", linewidth=1.6)
            self.lines.append(line)
        fig.subplots_adjust(left=.08, right=.97, bottom=.09, top=.93, wspace=.27, hspace=.35)
        self.canvas = FigureCanvasTkAgg(fig, master=right)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=12, pady=12)

    def draw_compass(self, heading):
        c = self.compass
        c.delete("all")
        cx = cy = 105
        r = 75
        c.create_oval(cx-r, cy-r, cx+r, cy+r, outline="#617a90", width=2)
        for label, x, y in [("N", cx, cy-r-17), ("S", cx, cy+r+17), ("E", cx+r+17, cy), ("W", cx-r-17, cy)]:
            c.create_text(x, y, text=label, fill="#dce8f2", font=("Segoe UI", 10, "bold"))
        theta = math.radians(heading if math.isfinite(heading) else 0)
        ex = cx + (r-12)*math.sin(theta)
        ey = cy - (r-12)*math.cos(theta)
        c.create_line(cx, cy, ex, ey, fill="#ff6f73", arrow=tk.LAST, width=4)
        c.create_oval(cx-4, cy-4, cx+4, cy+4, fill="#b5d9ed", outline="")

    def connect(self):
        if self.connected:
            return
        port = self.port_var.get().strip()
        try:
            self.ser = serial.Serial(port, BAUD, timeout=0.5)
        except (serial.SerialException, OSError) as exc:
            messagebox.showerror("Serial connection failed", f"{exc}\n\nClose Arduino Serial Monitor and any other logger first.")
            return
        self.stop_event.clear()
        self.connected = True
        self.status.set(f"● Connected: {port}")
        self.thread = threading.Thread(target=self.reader, daemon=True)
        self.thread.start()

    def disconnect(self):
        self.stop_record()
        self.stop_event.set()
        self.connected = False
        if self.ser is not None:
            try:
                self.ser.close()
            except (OSError, serial.SerialException):
                pass
            self.ser = None
        self.status.set("● Disconnected")

    def reader(self):
        while not self.stop_event.is_set():
            try:
                if self.ser is None:
                    break
                raw = self.ser.readline().decode("utf-8", errors="replace").strip()
            except (serial.SerialException, OSError) as exc:
                self.post(("error", str(exc)))
                break
            if not raw:
                continue
            if raw.startswith("DIAG_MODE,"):
                self.post(("mode", raw.split(",", 1)[1]))
            if not raw.startswith("DATA,"):
                continue
            values = raw.split(",")[1:]
            if len(values) != len(COLUMNS):
                self.post(("bad", None))
                continue
            try:
                sample = {name: float(val) for name, val in zip(COLUMNS, values)}
                # Catch serial corruption / bad records without breaking the UI.
                if not all(math.isfinite(sample[k]) for k in (
                    "time_ms", "ax", "ay", "az", "gx", "gy", "gz",
                    "mx", "my", "mz", "heading_deg", "roll_deg", "pitch_deg")):
                    raise ValueError("Invalid IMU number")
                if not (0 <= sample["heading_deg"] <= 360 and
                        -180 <= sample["roll_deg"] <= 180 and
                        -180 <= sample["pitch_deg"] <= 180 and
                        0 <= sample["cal_mag"] <= 3 and
                        0 <= sample["cal_accel"] <= 3 and
                        max(abs(sample[k]) for k in ("ax", "ay", "az")) < 150):
                    raise ValueError("Out-of-range IMU reading")
                # DPS310 sometimes emits bad startup measurements. Keep IMU samples,
                # but blank impossible barometer values rather than graphing them.
                if not (300 <= sample["pressure_hpa"] <= 1100 and
                        -40 <= sample["temperature_c"] <= 85):
                    self.post(("baro_bad", None))
                    for k in ("pressure_hpa", "temperature_c", "relative_alt_m"):
                        sample[k] = math.nan
                # Relative altitude is calculated by the V4 Arduino using a
                # stable startup pressure reference. It can legitimately exceed
                # 100 m, so no fixed altitude clamp is imposed here.
                self.post(("data", sample))
            except (ValueError, OverflowError):
                self.post(("bad", None))
        self.post(("stopped", None))

    def post(self, item):
        try:
            self.q.put_nowait(item)
        except queue.Full:
            # Avoid unlimited RAM growth if GUI lags.
            try:
                self.q.get_nowait()
                self.q.put_nowait(item)
            except queue.Empty:
                pass

    def pump(self):
        # Process at most 160 samples per UI tick so Tk remains responsive.
        for _ in range(160):
            try:
                kind, data = self.q.get_nowait()
            except queue.Empty:
                break
            if kind == "data":
                self.accept(data)
            elif kind == "bad":
                self.invalid += 1
            elif kind == "baro_bad":
                self.bad_baro += 1
            elif kind == "mode":
                self.mode = data
            elif kind in ("error", "stopped") and self.connected:
                self.status.set("● Serial connection interrupted")
                self.connected = False
                self.stop_record()
        self.root.after(60, self.pump)

    def accept(self, s):
        t = s["time_ms"] / 1000.0
        if self.last_time is not None and (t <= self.last_time or t - self.last_time > 5):
            # Restart/clock corruption: reset the plot rather than drawing a huge spike.
            self.t.clear(); self.head.clear(); self.acc.clear(); self.gyro.clear(); self.press.clear()
        self.last_time = t
        self.latest = s
        self.last_sample_wall = time.monotonic()
        self.samples += 1
        self.recent_mag.append((s["mx"], s["my"], s["mz"]))
        self.recent_heading.append(s["heading_deg"])
        self.t.append(t)
        self.head.append(s["heading_deg"])
        self.acc.append(math.sqrt(sum(s[k]**2 for k in ("ax", "ay", "az"))))
        self.gyro.append(math.sqrt(sum(s[k]**2 for k in ("gx", "gy", "gz"))))
        self.press.append(s["pressure_hpa"])
        if self.recording and self.writer is not None:
            self.writer.writerow([s[k] for k in COLUMNS])
            if self.samples % 10 == 0:
                self.file.flush()

    def refresh(self):
        s = self.latest
        if s:
            hd = s["heading_deg"]
            self.big_heading.config(text=f"{hd:.1f}°")
            self.draw_compass(hd)
            for key, (var, label, units) in self.metric.items():
                val = s[key]
                if math.isnan(val):
                    output = "--"
                elif key.startswith("cal_"):
                    output = str(int(val))
                else:
                    output = f"{val:.2f}"
                var.set(f"{label}: {output} {units}")
            arrays = [self.head, self.acc, self.gyro, self.press]
            x = list(self.t)
            for ax, line, arr in zip(self.axs, self.lines, arrays):
                y = list(arr)
                line.set_data(x, y)
                if len(x) >= 2:
                    ax.set_xlim(x[0], max(x[0]+1, x[-1]))
                    valid = [v for v in y if math.isfinite(v)]
                    if valid:
                        vmin, vmax = min(valid), max(valid)
                        margin = max((vmax-vmin)*.15, 0.2 if ax != self.axs[3] else .02)
                        ax.set_ylim(vmin-margin, vmax+margin)
            self.canvas.draw_idle()
            issues = []
            if self.last_sample_wall and time.monotonic() - self.last_sample_wall > 2:
                issues.append("NO FRESH DATA")
            if int(s["cal_mag"]) < 2:
                issues.append("MAG CAL LOW - heading unreliable")
            if int(s["cal_accel"]) < 2:
                issues.append("ACCEL CAL LOW")
            if int(s["cal_sys"]) < 2:
                issues.append("FUSION CAL LOW")
            if self.mode not in ("--", "12"):
                issues.append(f"BNO055 MODE {self.mode} (expected 12)")
            if not math.isfinite(s["pressure_hpa"]):
                issues.append("WAITING FOR VALID PRESSURE")
            if not math.isfinite(s["relative_alt_m"]):
                issues.append("BARO REFERENCE NOT READY / INVALID")
            # Detect a suspicious frozen fused heading while the magnetic vector changes.
            # This is only an advisory: it does not establish true heading or an error.
            if len(self.recent_heading) >= 15:
                hr = list(self.recent_heading)
                mr = list(self.recent_mag)
                hdelta = max(hr) - min(hr)
                magnetic_change = max(math.sqrt(sum((v[i]-mr[0][i])**2 for i in range(3))) for v in mr)
                if hdelta < 0.04 and magnetic_change > 12:
                    issues.append("HEADING FROZEN? magnetic field changed")
            self.quality.set("STATUS: " + (" | ".join(issues) if issues else "sensor feed active; heading NOT accuracy-validated") + f"  | BNO mode: {self.mode}")
        self.summary.set(
            f"Received: {self.samples:,} samples   |   Invalid rows: {self.invalid:,}   |   Bad baro: {self.bad_baro:,}   |   "
            + (f"● REC {os.path.basename(self.file_path)}" if self.recording else "Not recording")
        )
        self.root.after(250, self.refresh)

    def start_record(self):
        if self.recording:
            return
        if not self.connected:
            messagebox.showinfo("Not connected", "Connect to the Arduino before recording.")
            return
        self.file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
            f"HoneywellDashboard_{datetime.now():%Y%m%d_%H%M%S}.csv")
        try:
            self.file = open(self.file_path, "w", newline="", encoding="utf-8")
            self.writer = csv.writer(self.file)
            self.writer.writerow(COLUMNS)
            self.recording = True
        except OSError as exc:
            messagebox.showerror("File error", str(exc))
            self.file = None
            self.writer = None

    def stop_record(self):
        if not self.recording:
            return
        self.recording = False
        self.writer = None
        if self.file:
            self.file.flush()
            self.file.close()
            self.file = None

    def close(self):
        self.disconnect()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = Dashboard(root)
    root.mainloop()
