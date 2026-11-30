"""Slider widget of the GUI: set the PWM of each motor directly."""

import tkinter as tk
from tkinter import ttk
import typing


class SliderPad(ttk.Frame):
    """Simplified alternative to the soft joystick, e.g. for nudging around obstacles.

    Speed slider holds its position after release - it does not re-center, so a
    cruising speed can be set and left alone. Steering slider always snaps back
    to center on release. Reports normalized (x, y) in [-1, 1] via a callback,
    using the same convention as Joystick (x positive = right, y positive = forward).
    """

    def __init__(self, master, length: int = 180, **kwargs):
        super().__init__(master, **kwargs)

        self._x = 0.0
        self._y = 0.0
        self._callback: typing.Optional[typing.Callable[[float, float], None]] = None

        speed_frame = ttk.Frame(self)
        speed_frame.pack(side="left", padx=(0, 10))
        ttk.Label(speed_frame, text="Geschwindigkeit").pack()
        self._speed_scale = ttk.Scale(
            speed_frame,
            from_=1.0,
            to=-1.0,
            orient="vertical",
            length=length,
            command=self._on_speed_change,
        )
        self._speed_scale.set(0.0)
        self._speed_scale.pack()
        ttk.Button(speed_frame, text="Stop", command=self.stop).pack(pady=(4, 0), fill="x")

        steer_frame = ttk.Frame(self)
        steer_frame.pack(side="left", anchor="s")
        self._steer_scale = ttk.Scale(
            steer_frame,
            from_=-1.0,
            to=1.0,
            orient="horizontal",
            length=length,
            command=self._on_steer_change,
        )
        self._steer_scale.set(0.0)
        self._steer_scale.pack()
        ttk.Label(steer_frame, text="Links / Rechts").pack()
        self._steer_scale.bind("<ButtonRelease-1>", self._on_steer_release)

    def set_callback(self, fn: typing.Callable[[float, float], None]) -> None:
        self._callback = fn

    def stop(self) -> None:
        """Reset speed to 0 and re-center steering, reporting the change like a normal drag/release."""
        self._speed_scale.set(0.0)
        self._steer_scale.set(0.0)

    def _on_speed_change(self, value: str) -> None:
        self._y = float(value)
        self._report()

    def _on_steer_change(self, value: str) -> None:
        self._x = -float(value)
        self._report()

    def _on_steer_release(self, _event: "tk.Event[ttk.Scale]") -> None:
        self._steer_scale.set(0.0)
        self._x = 0.0
        self._report()

    def _report(self) -> None:
        if self._callback is not None:
            self._callback(self._x, self._y)
