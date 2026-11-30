import csv
import math
import queue
import threading
from collections import deque
from datetime import datetime

import serial
import tkinter as tk
from tkinter import ttk, messagebox

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


COLUMNS = [
    "time_ms",
    "ax", "ay", "az",
    "linear_x", "linear_y", "linear_z",
    "gx", "gy", "gz",
    "mx", "my", "mz",
    "heading_deg", "roll_deg", "pitch_deg",
    "pressure_hpa", "temperature_c", "relative_alt_m",
    "cal_sys", "cal_gyro", "cal_accel", "cal_mag"
]


class HoneywellDashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("Honeywell Sensor Dashboard")
        self.root.geometry("1400x900")

        self.ser = None
        self.reader_thread = None
        self.running = False

        self.data_queue = queue.Queue()
        self.latest = None

        self.recording = False
        self.csv_file = None
        self.csv_writer = None
        self.csv_filename = None

        self.max_points = 300
        self.time_data = deque(maxlen=self.max_points)
        self.heading_data = deque(maxlen=self.max_points)
        self.accel_mag_data = deque(maxlen=self.max_points)
        self.gyro_mag_data = deque(maxlen=self.max_points)
        self.pressure_data = deque(maxlen=self.max_points)

        self.build_ui()
        self.root.after(100, self.process_queue)

    def build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top, text="Port:").pack(side=tk.LEFT, padx=(0, 4))
        self.port_var = tk.StringVar(value="COM8")
        ttk.Entry(top, textvariable=self.port_var, width=10).pack(side=tk.LEFT)

        ttk.Label(top, text="Baud:").pack(side=tk.LEFT, padx=(12, 4))
        self.baud_var = tk.StringVar(value="115200")
        ttk.Entry(top, textvariable=self.baud_var, width=10).pack(side=tk.LEFT)

        self.connect_btn = ttk.Button(top, text="Connect", command=self.connect_serial)
        self.connect_btn.pack(side=tk.LEFT, padx=8)

        self.disconnect_btn = ttk.Button(top, text="Disconnect", command=self.disconnect_serial)
        self.disconnect_btn.pack(side=tk.LEFT, padx=8)

        self.start_btn = ttk.Button(top, text="Start Recording", command=self.start_recording)
        self.start_btn.pack(side=tk.LEFT, padx=8)

        self.stop_btn = ttk.Button(top, text="Stop Recording", command=self.stop_recording)
        self.stop_btn.pack(side=tk.LEFT, padx=8)

        self.status_var = tk.StringVar(value="Disconnected")
        ttk.Label(top, textvariable=self.status_var, foreground="blue").pack(side=tk.LEFT, padx=20)

        self.record_var = tk.StringVar(value="Not recording")
        ttk.Label(top, textvariable=self.record_var, foreground="dark green").pack(side=tk.LEFT, padx=20)

        main = ttk.Frame(self.root, padding=8)
        main.pack(fill=tk.BOTH, expand=True)

        left_panel = ttk.Frame(main)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))

        right_panel = ttk.Frame(main)
        right_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Compass / heading block
        compass_frame = ttk.LabelFrame(left_panel, text="Heading")
        compass_frame.pack(fill=tk.X, pady=5)

        self.heading_big_var = tk.StringVar(value="--- °")
        ttk.Label(compass_frame, textvariable=self.heading_big_var, font=("Arial", 22, "bold")).pack(pady=4)

        self.compass_canvas = tk.Canvas(compass_frame, width=220, height=220, bg="white")
        self.compass_canvas.pack(padx=10, pady=10)
        self.draw_compass(0)

        # Orientation block
        orient_frame = ttk.LabelFrame(left_panel, text="Orientation")
        orient_frame.pack(fill=tk.X, pady=5)

        self.roll_var = tk.StringVar(value="Roll: ---")
        self.pitch_var = tk.StringVar(value="Pitch: ---")
        self.heading_var = tk.StringVar(value="Heading: ---")

        ttk.Label(orient_frame, textvariable=self.heading_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)
        ttk.Label(orient_frame, textvariable=self.roll_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)
        ttk.Label(orient_frame, textvariable=self.pitch_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)

        # Sensor values
        values_frame = ttk.LabelFrame(left_panel, text="Sensor Values")
        values_frame.pack(fill=tk.X, pady=5)

        self.ax_var = tk.StringVar(value="Ax: ---")
        self.ay_var = tk.StringVar(value="Ay: ---")
        self.az_var = tk.StringVar(value="Az: ---")

        self.gx_var = tk.StringVar(value="Gx: ---")
        self.gy_var = tk.StringVar(value="Gy: ---")
        self.gz_var = tk.StringVar(value="Gz: ---")

        self.mx_var = tk.StringVar(value="Mx: ---")
        self.my_var = tk.StringVar(value="My: ---")
        self.mz_var = tk.StringVar(value="Mz: ---")

        self.pressure_var = tk.StringVar(value="Pressure: ---")
        self.temp_var = tk.StringVar(value="Temperature: ---")
        self.alt_var = tk.StringVar(value="Altitude: ---")

        for var in [
            self.ax_var, self.ay_var, self.az_var,
            self.gx_var, self.gy_var, self.gz_var,
            self.mx_var, self.my_var, self.mz_var,
            self.pressure_var, self.temp_var, self.alt_var
        ]:
            ttk.Label(values_frame, textvariable=var, font=("Consolas", 10)).pack(anchor="w", padx=8, pady=1)

        # Calibration block
        cal_frame = ttk.LabelFrame(left_panel, text="Calibration (0-3)")
        cal_frame.pack(fill=tk.X, pady=5)

        self.cal_sys_var = tk.StringVar(value="System: ---")
        self.cal_gyro_var = tk.StringVar(value="Gyro: ---")
        self.cal_accel_var = tk.StringVar(value="Accel: ---")
        self.cal_mag_var = tk.StringVar(value="Mag: ---")

        ttk.Label(cal_frame, textvariable=self.cal_sys_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)
        ttk.Label(cal_frame, textvariable=self.cal_gyro_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)
        ttk.Label(cal_frame, textvariable=self.cal_accel_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)
        ttk.Label(cal_frame, textvariable=self.cal_mag_var, font=("Arial", 11)).pack(anchor="w", padx=8, pady=2)

        # Diagnostics
        diag_frame = ttk.LabelFrame(left_panel, text="Diagnostics")
        diag_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        self.diag_text = tk.Text(diag_frame, height=14, width=40)
        self.diag_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Plot area
        plot_frame = ttk.LabelFrame(right_panel, text="Live Plots")
        plot_frame.pack(fill=tk.BOTH, expand=True)

        self.fig = Figure(figsize=(10, 7), dpi=100)
        self.ax1 = self.fig.add_subplot(221)
        self.ax2 = self.fig.add_subplot(222)
        self.ax3 = self.fig.add_subplot(223)
        self.ax4 = self.fig.add_subplot(224)

        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        self.ax1.set_title("Heading (deg)")
        self.ax2.set_title("Acceleration Magnitude (m/s²)")
        self.ax3.set_title("Gyro Magnitude (deg/s)")
        self.ax4.set_title("Pressure (hPa)")

        self.ax1.set_xlabel("Time (s)")
        self.ax2.set_xlabel("Time (s)")
        self.ax3.set_xlabel("Time (s)")
        self.ax4.set_xlabel("Time (s)")

    def connect_serial(self):
        if self.ser is not None:
            messagebox.showinfo("Info", "Already connected.")
            return

        try:
            port = self.port_var.get().strip()
            baud = int(self.baud_var.get().strip())

            self.ser = serial.Serial(port, baud, timeout=1)
            self.running = True

            self.reader_thread = threading.Thread(target=self.read_serial_loop, daemon=True)
            self.reader_thread.start()

            self.status_var.set(f"Connected to {port} @ {baud}")
            self.log_diag(f"Connected to {port} @ {baud}")
        except Exception as e:
            messagebox.showerror("Connection Error", str(e))
            self.ser = None
            self.running = False

    def disconnect_serial(self):
        self.running = False
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.status_var.set("Disconnected")
        self.log_diag("Disconnected")

    def start_recording(self):
        if self.recording:
            return

        self.csv_filename = "HoneywellDashboard_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".csv"
        self.csv_file = open(self.csv_filename, "w", newline="")
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow(COLUMNS)

        self.recording = True
        self.record_var.set(f"Recording: {self.csv_filename}")
        self.log_diag(f"Recording started: {self.csv_filename}")

    def stop_recording(self):
        if not self.recording:
            return

        self.recording = False
        if self.csv_file is not None:
            self.csv_file.flush()
            self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None

        self.record_var.set("Not recording")
        self.log_diag(f"Recording stopped. Saved: {self.csv_filename}")

    def read_serial_loop(self):
        while self.running and self.ser is not None:
            try:
                raw = self.ser.readline().decode("utf-8", errors="replace").strip()
                if not raw:
                    continue

                if raw.startswith("DATA,"):
                    parts = raw.split(",")
                    values = parts[1:]

                    if len(values) != len(COLUMNS):
                        self.data_queue.put(("diag", f"Bad DATA row length: {len(values)}"))
                        continue

                    sample = self.parse_sample(values)
                    self.data_queue.put(("data", sample))

                else:
                    self.data_queue.put(("diag", raw))

            except Exception as e:
                self.data_queue.put(("diag", f"Serial read error: {e}"))
                break

    def parse_sample(self, values):
        sample = {}
        for i, name in enumerate(COLUMNS):
            if name.startswith("cal_"):
                sample[name] = int(float(values[i]))
            elif name == "time_ms":
                sample[name] = int(float(values[i]))
            else:
                sample[name] = float(values[i])
        return sample

    def process_queue(self):
        try:
            while True:
                item_type, payload = self.data_queue.get_nowait()

                if item_type == "diag":
                    self.log_diag(payload)
                elif item_type == "data":
                    self.handle_data(payload)

        except queue.Empty:
            pass

        self.root.after(100, self.process_queue)

    def handle_data(self, sample):
        self.latest = sample

        t = sample["time_ms"] / 1000.0

        ax = sample["ax"]
        ay = sample["ay"]
        az = sample["az"]
        gx = sample["gx"]
        gy = sample["gy"]
        gz = sample["gz"]
        heading = sample["heading_deg"]
        roll = sample["roll_deg"]
        pitch = sample["pitch_deg"]

        accel_mag = math.sqrt(ax * ax + ay * ay + az * az)
        gyro_mag = math.sqrt(gx * gx + gy * gy + gz * gz)

        self.time_data.append(t)
        self.heading_data.append(heading)
        self.accel_mag_data.append(accel_mag)
        self.gyro_mag_data.append(gyro_mag)
        self.pressure_data.append(sample["pressure_hpa"])

        # Recording
        if self.recording and self.csv_writer is not None:
            row = [sample[col] for col in COLUMNS]
            self.csv_writer.writerow(row)
            self.csv_file.flush()

        # Update labels
        self.heading_big_var.set(f"{heading:.2f} °")
        self.heading_var.set(f"Heading: {heading:.2f} deg")
        self.roll_var.set(f"Roll: {roll:.2f} deg")
        self.pitch_var.set(f"Pitch: {pitch:.2f} deg")

        self.ax_var.set(f"Ax: {sample['ax']:.3f} m/s²")
        self.ay_var.set(f"Ay: {sample['ay']:.3f} m/s²")
        self.az_var.set(f"Az: {sample['az']:.3f} m/s²")

        self.gx_var.set(f"Gx: {sample['gx']:.3f} deg/s")
        self.gy_var.set(f"Gy: {sample['gy']:.3f} deg/s")
        self.gz_var.set(f"Gz: {sample['gz']:.3f} deg/s")

        self.mx_var.set(f"Mx: {sample['mx']:.3f} µT")
        self.my_var.set(f"My: {sample['my']:.3f} µT")
        self.mz_var.set(f"Mz: {sample['mz']:.3f} µT")

        self.pressure_var.set(f"Pressure: {sample['pressure_hpa']:.3f} hPa")
        self.temp_var.set(f"Temperature: {sample['temperature_c']:.3f} °C")
        self.alt_var.set(f"Altitude: {sample['relative_alt_m']:.3f} m")

        self.cal_sys_var.set(f"System: {sample['cal_sys']}")
        self.cal_gyro_var.set(f"Gyro: {sample['cal_gyro']}")
        self.cal_accel_var.set(f"Accel: {sample['cal_accel']}")
        self.cal_mag_var.set(f"Mag: {sample['cal_mag']}")

        self.draw_compass(heading)
        self.update_plots()

    def draw_compass(self, heading_deg):
        self.compass_canvas.delete("all")

        w = 220
        h = 220
        cx = w / 2
        cy = h / 2
        r = 85

        self.compass_canvas.create_oval(cx - r, cy - r, cx + r, cy + r, width=2)
        self.compass_canvas.create_text(cx, cy - r - 15, text="N", font=("Arial", 12, "bold"))
        self.compass_canvas.create_text(cx + r + 15, cy, text="E", font=("Arial", 12, "bold"))
        self.compass_canvas.create_text(cx, cy + r + 15, text="S", font=("Arial", 12, "bold"))
        self.compass_canvas.create_text(cx - r - 15, cy, text="W", font=("Arial", 12, "bold"))

        theta = math.radians(heading_deg)
        x2 = cx + r * math.sin(theta)
        y2 = cy - r * math.cos(theta)

        self.compass_canvas.create_line(cx, cy, x2, y2, width=4, fill="red", arrow=tk.LAST)
        self.compass_canvas.create_text(cx, cy, text=f"{heading_deg:.1f}°", font=("Arial", 13, "bold"))

    def update_plots(self):
        if len(self.time_data) < 2:
            return

        self.ax1.clear()
        self.ax2.clear()
        self.ax3.clear()
        self.ax4.clear()

        self.ax1.plot(list(self.time_data), list(self.heading_data))
        self.ax2.plot(list(self.time_data), list(self.accel_mag_data))
        self.ax3.plot(list(self.time_data), list(self.gyro_mag_data))
        self.ax4.plot(list(self.time_data), list(self.pressure_data))

        self.ax1.set_title("Heading (deg)")
        self.ax2.set_title("Acceleration Magnitude (m/s²)")
        self.ax3.set_title("Gyro Magnitude (deg/s)")
        self.ax4.set_title("Pressure (hPa)")

        self.ax1.set_xlabel("Time (s)")
        self.ax2.set_xlabel("Time (s)")
        self.ax3.set_xlabel("Time (s)")
        self.ax4.set_xlabel("Time (s)")

        self.ax1.grid(True)
        self.ax2.grid(True)
        self.ax3.grid(True)
        self.ax4.grid(True)

        self.fig.tight_layout()
        self.canvas.draw()

    def log_diag(self, text):
        self.diag_text.insert(tk.END, text + "\n")
        self.diag_text.see(tk.END)

    def on_close(self):
        self.stop_recording()
        self.disconnect_serial()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = HoneywellDashboard(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()