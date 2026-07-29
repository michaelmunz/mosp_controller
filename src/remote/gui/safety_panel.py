import time
import tkinter as tk
from tkinter import ttk
import typing

from mosp_controller.mqtt.mqtt_data import EmergencyStopCommand, ObstacleData


class EmergencyStopPanel(ttk.Frame):
    """Notstop-Button plus Anzeige des zuletzt empfangenen EmergencyStopCommand,
    unabhängig davon ob er lokal ausgelöst oder von anderswo (z.B. Hindernisvermeidung)
    gesendet wurde."""

    def __init__(self, master, on_stop: typing.Callable[[], None], **kwargs):
        super().__init__(master, **kwargs)

        style = ttk.Style(self)
        style.configure("EmergencyStop.TButton", foreground="#ffffff", background="#cc3333")

        ttk.Button(
            self, text="NOTSTOP", style="EmergencyStop.TButton", command=on_stop,
        ).pack(fill="x")

        self._status_var = tk.StringVar(value="Kein Notstop aktiv")
        ttk.Label(self, textvariable=self._status_var, foreground="#cc3333").pack(anchor="w", pady=(4, 0))

    def show_stop(self, command: EmergencyStopCommand) -> None:
        self._status_var.set(f"NOTSTOP: {command.reason}")


class ObstaclePanel(ttk.Frame):
    """Zeigt ObstacleData (distance_mm, sources) an, die auf sensors/obstacles empfangen wurden.

    ObstacleData trägt selbst keinen Zeitstempel, daher wird die Empfangszeit lokal
    vermerkt. Einträge werden gefiltert auf ein einstellbares Zeitfenster (Default 3s),
    das über prune() bei jedem Poll-Tick der GUI angewendet wird.
    """

    def __init__(self, master, window_seconds: float = 3.0, **kwargs):
        super().__init__(master, **kwargs)
        self._entries: typing.List[typing.Tuple[float, int, typing.List[str]]] = []

        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text="Hindernisse (letzte").pack(side="left")
        self._window_var = tk.DoubleVar(value=window_seconds)
        ttk.Spinbox(
            header, from_=0.5, to=30.0, increment=0.5, width=4,
            textvariable=self._window_var,
        ).pack(side="left")
        ttk.Label(header, text="s)").pack(side="left")

        self._listbox = tk.Listbox(self, height=5)
        self._listbox.pack(fill="both", expand=True)

    def add(self, data: ObstacleData) -> None:
        self._entries.append((time.monotonic(), data.distance_mm, list(data.sources)))
        self.prune()

    def prune(self) -> None:
        cutoff = time.monotonic() - self._window_var.get()
        self._entries = [e for e in self._entries if e[0] >= cutoff]
        self._refresh()

    def _refresh(self) -> None:
        self._listbox.delete(0, tk.END)
        now = time.monotonic()
        for received_at, distance_mm, sources in reversed(self._entries):
            age = now - received_at
            self._listbox.insert(tk.END, f"{distance_mm} mm ({', '.join(sources)}), vor {age:.1f}s")
