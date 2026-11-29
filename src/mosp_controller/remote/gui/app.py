import logging
import queue
import tkinter as tk
from tkinter import ttk
import typing
import uuid
from mosp_controller.config import RemoteConfiguration
import mosp_controller.utils as utils
from mosp_controller.mqtt.mqtt_client import BasicMQTTClient
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopCommand,
    IMUData,
    MOSPConfiguration,
    MotorCommand,
    MQTTData,
    ObstacleData,
    PlatformModeState,
    RotationData,
    UltrasonicData,
)

from mosp_controller.topics import ALL_ROBOT_CONFIGURATIONS, Topics, robot_id_from_topic
from mosp_controller.remote.gui.imu_plot import IMUPanel
from mosp_controller.remote.gui.joystick import Joystick
from mosp_controller.remote.gui.safety_panel import EmergencyStopPanel, ObstaclePanel
from mosp_controller.remote.gui.sensor_panels import RotationDisplay, UltrasonicDisplay
from mosp_controller.remote.gui.slider_pad import SliderPad

PLATFORM_MODES = {
    "Manuell": AutonomousModeCommand.MANUAL_MODE,
    "Vollautonom": AutonomousModeCommand.FULL_AUTONOMOUS_MODE,
    "Hindernisvermeidung": AutonomousModeCommand.AVOID_OBSTACLES_MODE,
}


NO_ROBOT_SELECTED = "– bitte wählen –"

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

    The queue gets the source topic as well: RotationData is structurally identical
    for the left/right wheel sensors, and the topic is the only way to tell them apart.

    The client always listens to the configurations of all MOSPs on the broker. The topics of
    one MOSP are only subscribed after it was selected with select_robot().
    """

    def __init__(self, data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]", remote_config: RemoteConfiguration):
        self._queue = data_queue
        self.topics: typing.Optional[Topics] = None  # topics of the selected MOSP
        super().__init__(
            client_id="gui",
            topics_to_subscribe=[ALL_ROBOT_CONFIGURATIONS],
            host=remote_config.mqtt_host,
            port=remote_config.mqtt_port,
            # random suffix: several GUIs may be connected at the same time without disconnecting each other
            mqtt_client_id=f"gui-{uuid.uuid4().hex[:8]}",
        )
        self.logger = utils.get_logger(self)

    @staticmethod
    def robot_topics(topics: Topics) -> typing.List[str]:
        """Topics of a MOSP the GUI subscribes to."""
        return [
            topics.IMU,
            topics.WHEEL_RPM_LEFT,
            topics.WHEEL_RPM_RIGHT,
            topics.ULTRASONIC,
            topics.OBSTACLE,
            topics.EMERGENCY_STOP,
            topics.MODE,
        ]

    def select_robot(self, topics: typing.Optional[Topics]) -> None:
        """Switch to the MOSP with the given topics (None: no MOSP selected)."""
        if self.topics is not None:
            for topic in self.robot_topics(self.topics):
                self.unsubscribe(topic)
        self.topics = topics
        if topics is not None:
            for topic in self.robot_topics(topics):
                self.subscribe(topic)

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        self.logger.debug(f"Received: {data.message_type} from topic {topic}")
        self._queue.put_nowait((topic, data))

    def send_motor(self, pwm_left: int, pwm_right: int) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.MOTOR_LEFT, MotorCommand(timestamp=timestamp, pwm=pwm_left))
        self.publish(self.topics.MOTOR_RIGHT, MotorCommand(timestamp=timestamp, pwm=pwm_right))

    def send_platform_mode(self, mode: int) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=timestamp, mode=mode))

    def send_emergency_stop(self, reason: str, active: bool) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(
            self.topics.EMERGENCY_STOP,
            EmergencyStopCommand(timestamp=timestamp, reason=reason, active=active),
        )


class GuiApp(tk.Tk):
    def __init__(self, remote_config: RemoteConfiguration):
        super().__init__()
        self.title("MOSP Controller")
        self.logger = logging.getLogger(self.__class__.__name__)

        self._data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]" = queue.Queue()
        self._target_x = 0.0
        self._target_y = 0.0
        self._last_sent_pwm: typing.Optional[typing.Tuple[int, int]] = None

        # all MOSPs found on the broker: robot id -> configuration published by the platform
        self._robots: typing.Dict[str, MOSPConfiguration] = {}
        # selected MOSP (None: nothing selected, no commands are sent)
        self._topics: typing.Optional[Topics] = None
        self._max_pwm: int = 0

        self._build_widgets()

        self._mqtt_client = GuiControllerClient(self._data_queue, remote_config)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_job = self.after(QUEUE_POLL_INTERVAL_MS, self._drain_queue)
        self._motor_job = self.after(MOTOR_SEND_INTERVAL_MS, self._motor_send_tick)

    def _build_widgets(self) -> None:
        robot_frame = ttk.Frame(self, padding=(10, 10, 10, 0))
        robot_frame.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(robot_frame, text="MOSP:").pack(side="left", padx=(0, 5))
        self._robot_var = tk.StringVar(value=NO_ROBOT_SELECTED)
        self._robot_combo = ttk.Combobox(
            robot_frame, textvariable=self._robot_var, values=[], state="readonly", width=20
        )
        self._robot_combo.pack(side="left")
        self._robot_combo.bind("<<ComboboxSelected>>", self._on_robot_selected)
        self._robot_info_var = tk.StringVar(value="Suche MOSPs am Broker ...")
        ttk.Label(robot_frame, textvariable=self._robot_info_var).pack(side="left", padx=(10, 0))

        left_frame = ttk.Frame(self, padding=10)
        left_frame.grid(row=1, column=0, sticky="n")

        joystick = Joystick(left_frame)
        joystick.pack()
        joystick.set_callback(self._on_joystick)

        mode_frame = ttk.Frame(left_frame, padding=(0, 10, 0, 0))
        mode_frame.pack(fill="x")
        ttk.Label(mode_frame, text="Plattform-Modus:").pack(side="left", padx=(0, 5))
        self._mode_var = tk.StringVar(value="Manuell")
        self._mode_combo = ttk.Combobox(
            mode_frame,
            textvariable=self._mode_var,
            values=list(PLATFORM_MODES.keys()),
            state="disabled",  # enabled when a MOSP is selected
        )
        self._mode_combo.pack(side="left")
        self._mode_combo.bind("<<ComboboxSelected>>", self._on_mode_selected)

        slider_frame = ttk.LabelFrame(left_frame, text="Steuerung", padding=10)
        slider_frame.pack(pady=(10, 0))
        self._slider_pad = SliderPad(slider_frame)
        self._slider_pad.pack()
        self._slider_pad.set_callback(self._on_joystick)

        right_frame = ttk.Frame(self, padding=10)
        right_frame.grid(row=1, column=1, sticky="n")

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

        bottom_frame = ttk.Frame(self, padding=10)
        bottom_frame.grid(row=2, column=0, columnspan=2, sticky="ew")

        self._estop_panel = EmergencyStopPanel(bottom_frame, on_toggle=self._on_emergency_stop_toggle)
        self._estop_panel.pack(side="left", padx=(0, 10))

        self._obstacle_panel = ObstaclePanel(bottom_frame)
        self._obstacle_panel.pack(side="left", fill="both", expand=True)

        self._update_controls_enabled()

    def _update_controls_enabled(self) -> None:
        selected = self._topics is not None
        self._mode_combo.configure(state="readonly" if selected else "disabled")
        self._estop_panel.set_enabled(selected and self._mode_var.get() != "Manuell")

    def _on_robot_found(self, configuration: MOSPConfiguration) -> None:
        self._robots[configuration.robot_id] = configuration
        self._robot_combo.configure(values=sorted(self._robots))
        if self._topics is None:
            self._robot_info_var.set(f"{len(self._robots)} MOSP(s) gefunden")
        elif configuration.robot_id == self._topics.robot_id:
            # the selected platform was restarted and published its configuration again
            self._max_pwm = configuration.max_pwm

    def _on_robot_selected(self, event: "tk.Event[ttk.Combobox]") -> None:
        robot_id = self._robot_var.get()
        if self._topics is not None and robot_id == self._topics.robot_id:
            return

        # stop the previously selected MOSP before switching
        self._mqtt_client.send_motor(0, 0)
        self._slider_pad.stop()
        self._target_x = self._target_y = 0.0
        self._last_sent_pwm = None

        configuration = self._robots[robot_id]
        self._topics = Topics(robot_id)
        self._max_pwm = configuration.max_pwm
        self._mqtt_client.select_robot(self._topics)

        # shown until the retained state/mode of the MOSP arrives (immediately after subscribing)
        self._mode_var.set("Manuell")
        self._update_controls_enabled()
        self.title(f"MOSP Controller - {robot_id}")
        self._robot_info_var.set(f"max PWM {self._max_pwm}")
        self.logger.info(f"Selected MOSP '{robot_id}'")

    def _on_joystick(self, x: float, y: float) -> None:
        self._target_x = x
        self._target_y = y

    def _on_mode_selected(self, event: "tk.Event[ttk.Combobox]") -> None:
        mode_label = self._mode_var.get()
        self._update_controls_enabled()
        self._mqtt_client.send_platform_mode(PLATFORM_MODES[mode_label])

    def _on_emergency_stop_toggle(self, active: bool) -> None:
        reason = "manual" if active else "manual_release"
        self._mqtt_client.send_emergency_stop(reason=reason, active=active)

    def _drain_queue(self) -> None:
        while True:
            try:
                topic, data = self._data_queue.get_nowait()
            except queue.Empty:
                break
            self._dispatch(topic, data)
        self._obstacle_panel.prune()
        self._poll_job = self.after(QUEUE_POLL_INTERVAL_MS, self._drain_queue)

    def _dispatch(self, topic: str, data: MQTTData) -> None:
        if isinstance(data, MOSPConfiguration):
            if robot_id_from_topic(topic) == data.robot_id:
                self._on_robot_found(data)
            return

        topics = self._topics
        if topics is None:
            return
        if topic == topics.IMU and isinstance(data, IMUData):
            self._imu_panel.update(data)
        elif topic == topics.WHEEL_RPM_LEFT and isinstance(data, RotationData):
            self._rotation_left.update(data)
        elif topic == topics.WHEEL_RPM_RIGHT and isinstance(data, RotationData):
            self._rotation_right.update(data)
        elif topic == topics.ULTRASONIC and isinstance(data, UltrasonicData):
            self._ultrasonic.update(data)
        elif topic == topics.OBSTACLE and isinstance(data, ObstacleData):
            self._obstacle_panel.add(data)
        elif topic == topics.EMERGENCY_STOP and isinstance(data, EmergencyStopCommand):
            self._estop_panel.show_stop(data)
            if data.active:
                self._slider_pad.stop()
        elif topic == topics.MODE and isinstance(data, PlatformModeState):
            self._show_mode(data.mode)

    def _show_mode(self, mode: int) -> None:
        """Show the mode reported by the platform (it may have been changed by someone else)."""
        labels = [label for label, value in PLATFORM_MODES.items() if value == mode]
        if labels:
            self._mode_var.set(labels[0])
            self._update_controls_enabled()
        else:
            self.logger.warning(f"Unknown platform mode {mode}")

    def _motor_send_tick(self) -> None:
        if self._topics is not None:
            left_norm, right_norm = mix_arcade_drive(self._target_x, self._target_y)
            pwm_left = int(round(_clamp(left_norm * self._max_pwm, -self._max_pwm, self._max_pwm)))
            pwm_right = int(round(_clamp(right_norm * self._max_pwm, -self._max_pwm, self._max_pwm)))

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
