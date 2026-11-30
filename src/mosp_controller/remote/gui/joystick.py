"""Joystick widget of the GUI: drag the knob to drive."""

import math
import tkinter as tk
import typing


class Joystick(tk.Canvas):
    """A circular soft-joystick. Reports normalized (x, y) in [-1, 1] via a callback.

    x is positive to the right, y is positive "up"/forward (canvas y is inverted
    since it grows downward). Knob springs back to the center on release.
    """

    def __init__(self, master, size: int = 220, knob_ratio: float = 0.28, deadzone: float = 0.08, **kwargs):
        super().__init__(master, width=size, height=size, highlightthickness=0, **kwargs)

        self._size = size
        self._cx = size / 2
        self._cy = size / 2
        self._radius = size / 2 - 4
        self._knob_radius = self._radius * knob_ratio
        self._max_offset = self._radius - self._knob_radius
        self._deadzone = deadzone

        self._callback: typing.Optional[typing.Callable[[float, float], None]] = None

        self._boundary = self.create_oval(
            self._cx - self._radius,
            self._cy - self._radius,
            self._cx + self._radius,
            self._cy + self._radius,
            outline="#888888",
            width=2,
        )
        self._knob = self.create_oval(
            self._cx - self._knob_radius,
            self._cy - self._knob_radius,
            self._cx + self._knob_radius,
            self._cy + self._knob_radius,
            fill="#3366cc",
            outline="",
        )

        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_callback(self, fn: typing.Callable[[float, float], None]) -> None:
        self._callback = fn

    def _on_press(self, event):
        self._on_drag(event)

    def _on_drag(self, event):
        dx = event.x - self._cx
        dy = event.y - self._cy
        dist = math.hypot(dx, dy)
        if dist > self._max_offset and dist > 0:
            scale = self._max_offset / dist
            dx *= scale
            dy *= scale

        self.coords(
            self._knob,
            self._cx + dx - self._knob_radius,
            self._cy + dy - self._knob_radius,
            self._cx + dx + self._knob_radius,
            self._cy + dy + self._knob_radius,
        )

        nx = -dx / self._max_offset
        ny = -dy / self._max_offset
        self._report(nx, ny)

    def _on_release(self, _event):
        self.coords(
            self._knob,
            self._cx - self._knob_radius,
            self._cy - self._knob_radius,
            self._cx + self._knob_radius,
            self._cy + self._knob_radius,
        )
        self._report(0.0, 0.0)

    def _report(self, nx: float, ny: float) -> None:
        if math.hypot(nx, ny) < self._deadzone:
            nx, ny = 0.0, 0.0
        if self._callback is not None:
            self._callback(nx, ny)
