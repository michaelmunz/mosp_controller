"""GUI panels that show wheel speeds and ultrasonic distance."""

import tkinter as tk
from tkinter import ttk

from mosp_controller.mqtt.mqtt_data import RotationData, UltrasonicData


class RotationDisplay(ttk.Frame):
    """Shows the rpm magnitude for one wheel (RotationData carries no direction)."""

    def __init__(self, master, label: str, max_rpm: int = 3000, **kwargs):
        super().__init__(master, **kwargs)
        self._max_rpm = max_rpm

        ttk.Label(self, text=f"{label} (rpm, Betrag)").pack(anchor="w")
        self._value_var = tk.StringVar(value="0 rpm")
        ttk.Label(self, textvariable=self._value_var, font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self._bar = ttk.Progressbar(self, orient="horizontal", length=160, maximum=max_rpm)
        self._bar.pack(fill="x")

    def show(self, data: RotationData) -> None:
        self._value_var.set(f"{data.rpm} rpm")
        self._bar["value"] = min(data.rpm, self._max_rpm)


class UltrasonicDisplay(ttk.Frame):
    """Shows the raw ultrasonic time-of-flight plus an approximate cm conversion."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)

        ttk.Label(self, text="Ultraschall").pack(anchor="w")
        self._us_var = tk.StringVar(value="- µs")
        self._cm_var = tk.StringVar(value="≈ - cm")
        ttk.Label(self, textvariable=self._us_var, font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(self, textvariable=self._cm_var).pack(anchor="w")

    def show(self, data: UltrasonicData) -> None:
        self._us_var.set(f"{data.tof_us} µs")
        self._cm_var.set(f"≈ {data.dist_mm} mm")
