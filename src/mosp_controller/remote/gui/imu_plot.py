"""GUI panel that plots the acceleration measured by the IMU."""

from collections import deque
from tkinter import ttk
import tkinter as tk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MultipleLocator

from mosp_controller.mqtt.mqtt_data import IMUData

BUFFER_LEN = 200
REDRAW_INTERVAL_MS = 200
X_TICK_STEP = 50


class IMUPanel(ttk.Frame):
    """Shows the current ax/ay/az values plus a rolling live line chart."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)

        ttk.Label(self, text="IMU Beschleunigung").pack(anchor="w")

        values_frame = ttk.Frame(self)
        values_frame.pack(anchor="w", fill="x")
        self._ax_var = tk.StringVar(value="ax: -")
        self._ay_var = tk.StringVar(value="ay: -")
        self._az_var = tk.StringVar(value="az: -")
        for var in (self._ax_var, self._ay_var, self._az_var):
            ttk.Label(values_frame, textvariable=var, font=("TkDefaultFont", 11, "bold")).pack(side="left", padx=6)

        self._sample_index = 0
        self._t_buf: deque = deque(maxlen=BUFFER_LEN)
        self._ax_buf: deque = deque(maxlen=BUFFER_LEN)
        self._ay_buf: deque = deque(maxlen=BUFFER_LEN)
        self._az_buf: deque = deque(maxlen=BUFFER_LEN)

        self._figure = Figure(figsize=(4, 2.5), dpi=100)
        self._plot = self._figure.add_subplot(111)
        self._plot.set_xlabel("Sample")
        self._plot.set_ylabel("Beschleunigung (raw)")
        self._plot.xaxis.set_major_locator(MultipleLocator(X_TICK_STEP))
        self._plot.set_xlim(0, BUFFER_LEN)
        (self._line_ax,) = self._plot.plot([], [], label="ax")
        (self._line_ay,) = self._plot.plot([], [], label="ay")
        (self._line_az,) = self._plot.plot([], [], label="az")
        self._plot.legend(loc="upper right")

        self._canvas = FigureCanvasTkAgg(self._figure, master=self)
        self._canvas.get_tk_widget().pack(fill="both", expand=True)

        self._dirty = False
        self.after(REDRAW_INTERVAL_MS, self._redraw_tick)

    def show(self, data: IMUData) -> None:
        self._ax_var.set(f"ax: {data.ax}")
        self._ay_var.set(f"ay: {data.ay}")
        self._az_var.set(f"az: {data.az}")

        self._t_buf.append(self._sample_index)
        self._sample_index += 1
        self._ax_buf.append(data.ax)
        self._ay_buf.append(data.ay)
        self._az_buf.append(data.az)
        self._dirty = True

    def _redraw_tick(self) -> None:
        if self._dirty:
            self._line_ax.set_data(self._t_buf, self._ax_buf)
            self._line_ay.set_data(self._t_buf, self._ay_buf)
            self._line_az.set_data(self._t_buf, self._az_buf)

            x_max = max(BUFFER_LEN, self._sample_index)
            self._plot.set_xlim(x_max - BUFFER_LEN, x_max)

            self._plot.relim()
            self._plot.autoscale_view(scalex=False)
            self._canvas.draw_idle()
            self._dirty = False

        self.after(REDRAW_INTERVAL_MS, self._redraw_tick)
