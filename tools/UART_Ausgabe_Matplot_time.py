import serial
import sys
from collections import deque


USE_PLOT = False
if USE_PLOT:
    import matplotlib.pyplot as plt

# --- COBS Decode Funktion ---
def cobs_decode(data: bytes) -> bytes:
    output = bytearray()
    idx = 0
    while idx < len(data):
        code = data[idx]
        idx += 1
        if code == 0 or idx + code - 1 > len(data) + 1:
            raise ValueError(f"Ungültiges COBS-Frame wegen code {code}")
        for i in range(code - 1):
            if idx >= len(data):
                raise ValueError(f"Ungültiges COBS-Frame wegen Range")
            output.append(data[idx])
            idx += 1
        if code < 0xFF and idx < len(data):
            output.append(0)
    return bytes(output)

# --- Serielle Schnittstelle ---
ser = serial.Serial(
    #port="COM5",
    port="/dev/serial0",
    baudrate=115200,
    timeout=1
)
ser.write(b"\x02\x63\x02\x28\x02\x8B\x00")
print("Warte auf Daten...")

# Beispiel-Kommando an dein Gerät

#ser.write(b"\x02\x63\x04\x90\x01\xF4\x00")

buffer = bytearray()
count_0630 = 0

if USE_PLOT:
    # --- Plot vorbereiten ---
    plt.ion()
    fig, axp = plt.subplots()

    N = 200
    ax_buf = deque(maxlen=N)
    ay_buf = deque(maxlen=N)
    az_buf = deque(maxlen=N)
    time_buf = deque(maxlen=N)

    line_ax, = axp.plot([], [], label="ax")
    line_ay, = axp.plot([], [], label="ay")
    line_az, = axp.plot([], [], label="az")

    axp.legend()
    axp.set_ylim(-1500, 1500)
    axp.set_xlabel("Zeit seit Start [s]")
    axp.set_ylabel("a [mg]")

start_tick = None

# --- Hauptloop ---
while True:
    byte = ser.read(1)
    if not byte:
        continue

    if byte == b'\x00':  # Frame-Ende
        if buffer:
            try:
                decoded = cobs_decode(buffer)
                code = int.from_bytes(decoded[0:2], "little", signed=False)

                # --- Entfernung ---
                if code == 0x0601:
                    dist = int.from_bytes(decoded[6:10], "little", signed=True)
                    #print("Entfernung in cm", dist/58)
                    #print("tof_us", dist)
                    count_0630 += 1

                # --- Drehzahl ---
                if code == 0x0630:
                    rev = int.from_bytes(decoded[6:10], "little", signed=True)
                    print("Drehzahl rechts", rev)
                    count_0630 += 1
                    
                                    # --- Drehzahl ---
                if code == 0x0635:
                    rev = int.from_bytes(decoded[6:10], "little", signed=True)
                    print("Drehzahl links", rev)
                    count_0630 += 1

                # --- IMU Paket ---
                if code == 0x00B4:
                    # Zeitstempel (STM32 HAL_GetTick)
                    zeitstempel = int.from_bytes(decoded[2:6], "little", signed=False)

                    if start_tick is None:
                        start_tick = zeitstempel

                    t = (zeitstempel - start_tick) / 1000.0  # Sekunden

                    # IMU-Werte
                    ax_val = int.from_bytes(decoded[6:8], "little", signed=True)
                    ay_val = int.from_bytes(decoded[8:10], "little", signed=True)
                    az_val = int.from_bytes(decoded[10:12], "little", signed=True)

                    #print(f"t={t:.3f}s  ax={ax_val}  ay={ay_val}  az={az_val}")

                    if USE_PLOT:
                        # --- In Plot-Puffer schieben ---
                        time_buf.append(t)
                        ax_buf.append(ax_val)
                        ay_buf.append(ay_val)
                        az_buf.append(az_val)

                        # --- Plot aktualisieren ---
                        line_ax.set_data(time_buf, ax_buf)
                        line_ay.set_data(time_buf, ay_buf)
                        line_az.set_data(time_buf, az_buf)

                        axp.set_xlim(min(time_buf), max(time_buf))
                        plt.pause(0.001)

                # --- Kommando nach 500 Paketen ---
                if count_0630 == 500:
                    ser.write(b"\x05\x01\x02\x80\x83\x00")
                    sys.exit(0)

            except Exception as e:
                print("Dekodierfehler:", e)

        buffer.clear()

    else:
        buffer.extend(byte)
