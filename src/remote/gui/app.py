import logging
import queue
import tkinter as tk
from tkinter import ttk
import typing

import mosp_controller.utils as utils
from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    IMUData,
    MotorCommand,
    MQTTData,
    RotationData,
    UltrasonicData,
)

from remote.gui.imu_plot import IMUPanel
from remote.gui.joystick import Joystick
from remote.gui.sensor_panels import RotationDisplay, UltrasonicDisplay

TOPIC_IMU = "sensors/odometry/imu"
TOPIC_ROTATIONS_LEFT = "sensors/rotations/rotations_left"
TOPIC_ROTATIONS_RIGHT = "sensors/rotations/rotations_right"
TOPIC_ULTRASONIC = "sensors/distance/ultrasonic"

TOPIC_MOTOR_LEFT = "commands/motor/motor_left"
TOPIC_MOTOR_RIGHT = "commands/motor/motor_right"
TOPIC_PLATFORM_MODE = "commands/general/platform"

PLATFORM_MODES = {
    "Manuell": AutonomousModeCommand.MANUAL_MODE,
    "Vollautonom": AutonomousModeCommand.FULL_AUTONOMOUS_MODE,
    "Hindernisvermeidung": AutonomousModeCommand.AVOID_OBSTACLES_MODE,
}

MAX_PWM = 100
QUEUE_POLL_INTERVAL_MS = 50
MOTOR_SEND_INTERVAL_MS = 100


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def mix_arcade_drive(x: float, y: float) -> typing.Tuple[float, float]:
    """Arcade-drive mixing: y is throttle, x is turn. Returns (left, right) in [-1, 1]."""
    throttle = y
    turn = x
    left = throttle + turn
    right = throttle - turn
    largest = max(abs(left), abs(right), 1.0)
    return left / largest, right / largest


class GuiControllerClient(BasicMQTTClient):
    """Combined send+receive MQTT client for the GUI.

    Runs on paho-mqtt's background thread for on_message - must never touch
    Tk widgets directly, only enqueue for the Tk main thread to drain.

    Overrides on_message (rather than just on_mqtt_data) because the queue needs
    the source topic: RotationData is structurally identical for the left/right
    wheel sensors, and the topic is the only way to tell them apart.
    """

    def __init__(self, data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]"):
        self._queue = data_queue
        super().__init__(
            client_id="GuiController",
            topics_to_subscribe=[
                TOPIC_IMU,
                TOPIC_ROTATIONS_LEFT,
                TOPIC_ROTATIONS_RIGHT,
                TOPIC_ULTRASONIC,
            ],
        )
        self.logger = utils.get_logger(self)

    
        
    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        self.logger.debug(f"Received: {data.classname} from topic {topic}")
        self._queue.put_nowait((topic, data))
        

    def send_motor(self, pwm_left: int, pwm_right: int) -> None:
        timestamp = utils.get_current_timestamp()
        self.publish(TOPIC_MOTOR_LEFT, MotorCommand(timestamp=timestamp, pwm=pwm_left))
        self.publish(TOPIC_MOTOR_RIGHT, MotorCommand(timestamp=timestamp, pwm=pwm_right))

    def send_platform_mode(self, mode: int) -> None:
        timestamp = utils.get_current_timestamp()
        self.publish(TOPIC_PLATFORM_MODE, AutonomousModeCommand(timestamp=timestamp, mode=mode))


class GuiApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MOSP Controller")
        self.logger = logging.getLogger(self.__class__.__name__)

        self._data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]" = queue.Queue()
        self._target_x = 0.0
        self._target_y = 0.0
        self._last_sent_pwm: typing.Optional[typing.Tuple[int, int]] = None

        self._build_widgets()

        self._mqtt_client = GuiControllerClient(self._data_queue)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_job = self.after(QUEUE_POLL_INTERVAL_MS, self._drain_queue)
        self._motor_job = self.after(MOTOR_SEND_INTERVAL_MS, self._motor_send_tick)

    def _build_widgets(self) -> None:
        left_frame = ttk.Frame(self, padding=10)
        left_frame.grid(row=0, column=0, sticky="n")

        joystick = Joystick(left_frame)
        joystick.pack()
        joystick.set_callback(self._on_joystick)

        mode_frame = ttk.Frame(left_frame, padding=(0, 10, 0, 0))
        mode_frame.pack(fill="x")
        ttk.Label(mode_frame, text="Plattform-Modus:").pack(side="left", padx=(0, 5))
        self._mode_var = tk.StringVar(value="Manuell")
        mode_combo = ttk.Combobox(
            mode_frame,
            textvariable=self._mode_var,
            values=list(PLATFORM_MODES.keys()),
            state="readonly",
        )
        mode_combo.pack(side="left")
        mode_combo.bind("<<ComboboxSelected>>", self._on_mode_selected)

        right_frame = ttk.Frame(self, padding=10)
        right_frame.grid(row=0, column=1, sticky="n")

        rotations_frame = ttk.Frame(right_frame)
        rotations_frame.pack(fill="x", pady=(0, 10))
        self._rotation_left = RotationDisplay(rotations_frame, "Links")
        self._rotation_left.pack(side="left", padx=(0, 10))
        self._rotation_right = RotationDisplay(rotations_frame, "Rechts")
        self._rotation_right.pack(side="left")

        self._ultrasonic = UltrasonicDisplay(right_frame)
        self._ultrasonic.pack(fill="x", pady=(0, 10))

        self._imu_panel = IMUPanel(right_frame)
        self._imu_panel.pack(fill="both", expand=True)

    def _on_joystick(self, x: float, y: float) -> None:
        self._target_x = x
        self._target_y = y

    def _on_mode_selected(self, event: "tk.Event[ttk.Combobox]") -> None:
        mode = PLATFORM_MODES[self._mode_var.get()]
        self._mqtt_client.send_platform_mode(mode)

    def _drain_queue(self) -> None:
        while True:
            try:
                topic, data = self._data_queue.get_nowait()
            except queue.Empty:
                break
            self._dispatch(topic, data)
        self._poll_job = self.after(QUEUE_POLL_INTERVAL_MS, self._drain_queue)

    def _dispatch(self, topic: str, data: MQTTData) -> None:
        if topic == TOPIC_IMU and isinstance(data, IMUData):
            self._imu_panel.update(data)
        elif topic == TOPIC_ROTATIONS_LEFT and isinstance(data, RotationData):
            self._rotation_left.update(data)
        elif topic == TOPIC_ROTATIONS_RIGHT and isinstance(data, RotationData):
            self._rotation_right.update(data)
        elif topic == TOPIC_ULTRASONIC and isinstance(data, UltrasonicData):
            self._ultrasonic.update(data)

    def _motor_send_tick(self) -> None:
        left_norm, right_norm = mix_arcade_drive(self._target_x, self._target_y)
        pwm_left = int(round(_clamp(left_norm * MAX_PWM, -MAX_PWM, MAX_PWM)))
        pwm_right = int(round(_clamp(right_norm * MAX_PWM, -MAX_PWM, MAX_PWM)))

        current = (pwm_left, pwm_right)
        if current != self._last_sent_pwm:
            self._mqtt_client.send_motor(pwm_left, pwm_right)
            self._last_sent_pwm = current

        self._motor_job = self.after(MOTOR_SEND_INTERVAL_MS, self._motor_send_tick)

    def _on_close(self) -> None:
        self.after_cancel(self._poll_job)
        self.after_cancel(self._motor_job)
        try:
            self._mqtt_client.send_motor(0, 0)
            self._mqtt_client.disconnect()
        except Exception:
            self.logger.exception("Error while shutting down MQTT client")
        self.destroy()
