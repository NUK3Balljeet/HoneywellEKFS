
import serial
import csv
from datetime import datetime

PORT = "COM8"
BAUD = 115200

columns = [
    "time_ms",
    "ax", "ay", "az",
    "linear_x", "linear_y", "linear_z",
    "gx", "gy", "gz",
    "mx", "my", "mz",
    "heading_deg", "roll_deg", "pitch_deg",
    "pressure_hpa", "temperature_c", "relative_alt_m",
    "cal_sys", "cal_gyro", "cal_accel", "cal_mag"
]

filename = "Honeywell_" + datetime.now().strftime(
    "%Y%m%d_%H%M%S"
) + ".csv"

with serial.Serial(PORT, BAUD, timeout=2) as arduino:
    with open(filename, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns)

        print("Recording:", filename)
        print("Press Ctrl+C to stop.")

        count = 0
        try:
            while True:
                line = arduino.readline().decode(
                    "utf-8", errors="replace"
                ).strip()

                if not line.startswith("DATA,"):
                    continue

                values = line.split(",")[1:]

                if len(values) != len(columns):
                    print("Skipped incomplete row")
                    continue

                writer.writerow(values)
                count += 1

                if count % 10 == 0:
                    f.flush()
                    print(
                        f"Samples: {count} | "
                        f"Heading: {values[13]} deg | "
                        f"Mag calibration: {values[22]}/3"
                    )

        except KeyboardInterrupt:
            f.flush()
            print("\nRecording stopped.")
            print("Saved:", filename)
            print("Total samples:", count)
