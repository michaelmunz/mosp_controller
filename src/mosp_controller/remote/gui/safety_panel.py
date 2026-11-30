"""GUI panels for the emergency stop and the obstacle avoidance."""

import time
import tkinter as tk
from tkinter import ttk
import typing

from mosp_controller.mqtt.mqtt_data import EmergencyStopState, ForwardBlockedState, ObstacleData


class EmergencyStopPanel(ttk.Frame):
    """Notstop-Button plus Anzeige des Notstopp-Zustands der Plattform.

    Der Button ist ein Toggle: ein erster Klick fordert den Notstop an (active=True),
    ein erneuter Klick gibt ihn wieder frei (active=False). Ob gestoppt ist, entscheidet
    der Safety-Node; angezeigt wird sein Zustand (EmergencyStopState auf state/emergency_stop),
    nicht ein lokal mitgezählter. So wird auch ein Notstopp angezeigt, den jemand anderes
    ausgelöst hat (z.B. ein verlorener Heartbeat oder eine andere GUI).
    """

    _COLORS_INACTIVE = {"background": "#FFFFFF", "foreground": "#cc3333"}
    _COLORS_ACTIVE = {"background": "#cc3333", "foreground": "#ffffff"}

    def __init__(self, master, on_toggle: typing.Callable[[bool], None], **kwargs):
        super().__init__(master, **kwargs)
        self._on_toggle = on_toggle
        self._active = False

        # ttk.Button ignores the background color on Windows' native theme
        # (vista/winnative), so a plain tk.Button is used here instead - it
        # reliably shows the gray/red background on every platform.
        self._button = tk.Button(self, text="NOTSTOP", command=self._on_click)
        self._button.pack(fill="x")
        self._apply_colors(self._COLORS_INACTIVE)

        self._status_var = tk.StringVar(value="")
        ttk.Label(self, textvariable=self._status_var, foreground="#cc3333").pack(anchor="w", pady=(4, 0))

    def _apply_colors(self, colors: typing.Dict[str, str]) -> None:
        self._button.configure(
            background=colors["background"],
            foreground=colors["foreground"],
            activebackground=colors["background"],
            activeforeground=colors["foreground"],
            disabledforeground=colors["foreground"],
        )

    def _on_click(self) -> None:
        self._on_toggle(not self._active)

    def set_enabled(self, enabled: bool) -> None:
        self._button.configure(state="normal" if enabled else "disabled")

    def show_stop(self, command: EmergencyStopState) -> None:
        self._active = command.active
        self._apply_colors(self._COLORS_ACTIVE if self._active else self._COLORS_INACTIVE)
        self._status_var.set(command.reason if self._active else "")


class ObstaclePanel(ttk.Frame):
    """Zeigt ObstacleData (distance_mm, sources) an, die auf dem Topic event/obstacle empfangen wurden.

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
            header,
            from_=0.5,
            to=30.0,
            increment=0.5,
            width=4,
            textvariable=self._window_var,
        ).pack(side="left")
        ttk.Label(header, text="s)").pack(side="left")

        # shown while the obstacle avoidance blocks driving forward
        self._blocked_var = tk.StringVar(value="")
        ttk.Label(self, textvariable=self._blocked_var, foreground="#cc3333").pack(anchor="w")

        self._listbox = tk.Listbox(self, height=5)
        self._listbox.pack(fill="both", expand=True)

    def show_forward_blocked(self, state: ForwardBlockedState) -> None:
        if state.blocked:
            self._blocked_var.set(f"Vorwärtsfahrt gesperrt: Hindernis in {state.distance_mm} mm")
        else:
            self._blocked_var.set("")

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
