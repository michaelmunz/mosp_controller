import time
import tkinter as tk
from tkinter import ttk
import typing

from mosp_controller.mqtt.mqtt_data import EmergencyStopCommand, ObstacleData


class EmergencyStopPanel(ttk.Frame):
    """Notstop-Button plus Anzeige des zuletzt empfangenen EmergencyStopCommand,
    unabhängig davon ob er lokal ausgelöst oder von anderswo (z.B. Hindernisvermeidung)
    gesendet wurde.

    Der Button ist ein Toggle: ein erster Klick löst den Notstop aus
    (active=True), ein erneuter Klick hebt ihn wieder auf (active=False) und
    der Button kehrt zur normalen Darstellung zurück. Der Zustand wird aus dem
    zuletzt empfangenen EmergencyStopCommand übernommen (statt lokal
    mitgezählt), damit ein von woanders gesendeter Notstop den Button
    ebenfalls als aktiv anzeigt.
    """

    def __init__(self, master, on_toggle: typing.Callable[[bool], None], **kwargs):
        super().__init__(master, **kwargs)
        self._on_toggle = on_toggle
        self._active = False

        style = ttk.Style(self)
        style.configure("EmergencyStop.TButton", foreground="#ffffff", background="#cc3333")
        style.configure("EmergencyStopActive.TButton", foreground="#ffffff", background="#661a1a")

        self._button = ttk.Button(
            self, text="NOTSTOP", style="EmergencyStop.TButton", command=self._on_click,
        )
        self._button.pack(fill="x")

        self._status_var = tk.StringVar(value="Kein Notstop aktiv")
        ttk.Label(self, textvariable=self._status_var, foreground="#cc3333").pack(anchor="w", pady=(4, 0))

    def _on_click(self) -> None:
        self._on_toggle(not self._active)

    def set_enabled(self, enabled: bool) -> None:
        self._button.state(["!disabled" if enabled else "disabled"])

    def show_stop(self, command: EmergencyStopCommand) -> None:
        self._active = command.active
        if self._active:
            self._button.configure(style="EmergencyStopActive.TButton")
            self._status_var.set(f"NOTSTOP AKTIV: {command.reason}")
        else:
            self._button.configure(style="EmergencyStop.TButton")
            self._status_var.set("Kein Notstop aktiv")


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
