"""Main window of the GUI and its connection to the MOSPs."""

import logging
import queue
import tkinter as tk
from tkinter import ttk
import typing
import uuid
from mosp_controller.config import RemoteConfiguration
import mosp_controller.utils as utils
from mosp_controller.core.bus import MessageBus
from mosp_controller.core.mqtt_bus import MqttBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopCommand,
    EmergencyStopState,
    ForwardBlockedState,
    Heartbeat,
    IMUData,
    MOSPConfiguration,
    MotorCommand,
    MQTTData,
    ObstacleData,
    OnlineState,
    PlatformModeState,
    RotationData,
    UltrasonicData,
)

from mosp_controller.topics import (
    ALL_PLATFORM_CONFIGURATIONS,
    ALL_PLATFORM_ONLINE_STATES,
    Topics,
    platform_id_from_topic,
)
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


NO_PLATFORM_SELECTED = "– bitte wählen –"

QUEUE_POLL_INTERVAL_MS = 50
MOTOR_SEND_INTERVAL_MS = 100
# sign of life for the safety node; it stops the platform if heartbeats are missing for 1 s
HEARTBEAT_INTERVAL_MS = 200


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# share of the speed the inner wheel loses at full steering: 0.8 = inner wheel at 20 % of the
# outer one (tightest curve). Smaller values give wider curves.
MAX_STEERING = 0.8


def mix_drive(x: float, y: float) -> typing.Tuple[float, float]:
    """Mix the joystick position into the speeds of the wheels (left, right), each in [-1, 1].

    y is the throttle (positive = forward), x the steering (positive = right). The outer wheel
    turns with the throttle, the inner wheel only slows down - it never turns backwards, so curves
    stay easy to control. Without throttle the platform does not move, it cannot turn on the spot.

    The steering is squared (``x * abs(x)``): small movements around the middle steer only a little,
    strong curves are at the edge of the joystick.
    """
    x = _clamp(x, -1.0, 1.0)
    y = _clamp(y, -1.0, 1.0)
    steering = MAX_STEERING * x * abs(x)
    if steering >= 0:  # right curve: the right wheel is the inner one
        return y, y * (1 - steering)
    return y * (1 + steering), y  # left curve: the left wheel is the inner one


class GuiControllerClient:
    """Connection of the GUI to the MOSPs: sends commands and puts received messages into a queue.

    Received messages arrive in the network thread of the bus - they must never touch Tk widgets
    directly, so they are put into data_queue, which the Tk main thread drains.

    The queue gets the source topic as well: RotationData is structurally identical for the
    left/right wheel sensors, and the topic is the only way to tell them apart.

    The client always listens to the configurations and online states of all MOSPs on the broker.
    The topics of one MOSP are only subscribed after it was selected with select_platform().
    """

    def __init__(
        self,
        data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]",
        remote_config: RemoteConfiguration,
        bus: typing.Optional[MessageBus] = None,
    ):
        """Create the client.

        Args:
            data_queue: received messages (topic, message) for the Tk main thread
            remote_config: MQTT broker to connect to (not used if bus is given)
            bus: message bus to use, e.g. an InMemoryBus in tests. Default: an MqttBus that connects
                 to the broker of remote_config.
        """
        self._queue = data_queue
        self.topics: typing.Optional[Topics] = None  # topics of the selected MOSP
        # random suffix: several GUIs may be connected at the same time without disconnecting each other
        self.operator_id = f"gui-{uuid.uuid4().hex[:8]}"
        self.logger = logging.getLogger(f"GuiControllerClient<{self.operator_id}>")

        self._mqtt_bus: typing.Optional[MqttBus] = None
        if bus is None:
            self._mqtt_bus = MqttBus(remote_config.mqtt_host, remote_config.mqtt_port, client_id=self.operator_id)
            bus = self._mqtt_bus
        self.bus: MessageBus = bus

        self.bus.subscribe(ALL_PLATFORM_CONFIGURATIONS, self._receive)
        self.bus.subscribe(ALL_PLATFORM_ONLINE_STATES, self._receive)
        if self._mqtt_bus is not None:
            self._mqtt_bus.connect()

    @staticmethod
    def platform_topics(topics: Topics) -> typing.List[str]:
        """Topics of a MOSP the GUI subscribes to."""
        return [
            topics.IMU,
            topics.WHEEL_RPM_LEFT,
            topics.WHEEL_RPM_RIGHT,
            topics.ULTRASONIC,
            topics.OBSTACLE,
            topics.EMERGENCY_STOP_STATE,
            topics.FORWARD_BLOCKED,
            topics.MODE,
        ]

    def select_platform(self, topics: typing.Optional[Topics]) -> None:
        """Switch to the MOSP with the given topics (None: no MOSP selected)."""
        if self.topics is not None:
            # sign off at the previous MOSP, so its safety node does not trigger an emergency stop
            self.send_heartbeat(active=False)
            for topic in self.platform_topics(self.topics):
                self.bus.unsubscribe(topic, self._receive)
        self.topics = topics
        if topics is not None:
            for topic in self.platform_topics(topics):
                self.bus.subscribe(topic, self._receive)

    def _receive(self, topic: str, message: MQTTData) -> None:
        """Called by the bus (network thread) for every received message."""
        self.logger.debug(f"Received: {message.message_type} from topic {topic}")
        self._queue.put_nowait((topic, message))

    # --- connection ---------------------------------------------------------------------------------------

    def is_connected(self) -> bool:
        return self._mqtt_bus.is_connected() if self._mqtt_bus is not None else True

    def disconnect(self) -> None:
        if self._mqtt_bus is not None:
            self._mqtt_bus.disconnect()

    # --- commands -------------------------------------------------------------------------------------------

    def publish(self, topic: str, message: MQTTData, qos: int = 0) -> None:
        self.bus.publish(topic, message, qos=qos)

    def send_motor(self, pwm_left: int, pwm_right: int, qos: int = 0) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.MOTOR_LEFT, MotorCommand(timestamp=timestamp, pwm=pwm_left), qos=qos)
        self.publish(self.topics.MOTOR_RIGHT, MotorCommand(timestamp=timestamp, pwm=pwm_right), qos=qos)

    def send_platform_mode(self, mode: int) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(self.topics.PLATFORM_MODE, AutonomousModeCommand(timestamp=timestamp, mode=mode))

    def send_heartbeat(self, active: bool = True) -> None:
        """Sign of life for the safety node of the selected MOSP; active=False signs off."""
        if self.topics is None:
            return
        heartbeat = Heartbeat(timestamp=utils.get_current_timestamp(), client_id=self.operator_id, active=active)
        # the sign-off (active=False) with QoS 1: if it got lost, the platform would stop 1 s later
        self.publish(self.topics.HEARTBEAT, heartbeat, qos=0 if active else 1)

    def send_emergency_stop(self, reason: str, active: bool) -> None:
        if self.topics is None:
            return
        timestamp = utils.get_current_timestamp()
        self.publish(
            self.topics.EMERGENCY_STOP,
            EmergencyStopCommand(timestamp=timestamp, reason=reason, active=active),
            qos=1,  # safety message: acknowledged by the broker
        )


class GuiApp(tk.Tk):
    """Main window: MOSP selection, driving controls, emergency stop and sensor panels."""

    def __init__(self, remote_config: RemoteConfiguration):
        super().__init__()
        self.title("MOSP Controller")
        self.logger = logging.getLogger(self.__class__.__name__)

        self._data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]" = queue.Queue()
        self._target_x = 0.0
        self._target_y = 0.0
        self._last_sent_pwm: typing.Optional[typing.Tuple[int, int]] = None

        # all MOSPs found on the broker: platform id -> configuration published by the platform
        self._platforms: typing.Dict[str, MOSPConfiguration] = {}
        # online state of the MOSPs: platform id -> True if its controller runs
        self._online: typing.Dict[str, bool] = {}
        # selected MOSP (None: nothing selected, no commands are sent)
        self._topics: typing.Optional[Topics] = None
        self._max_pwm: int = 0

        self._build_widgets()

        self._platform_client = GuiControllerClient(self._data_queue, remote_config)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_job = self.after(QUEUE_POLL_INTERVAL_MS, self._drain_queue)
        self._motor_job = self.after(MOTOR_SEND_INTERVAL_MS, self._motor_send_tick)
        self._heartbeat_job = self.after(HEARTBEAT_INTERVAL_MS, self._heartbeat_tick)

    def _build_widgets(self) -> None:
        platform_frame = ttk.Frame(self, padding=(10, 10, 10, 0))
        platform_frame.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(platform_frame, text="MOSP:").pack(side="left", padx=(0, 5))
        self._platform_var = tk.StringVar(value=NO_PLATFORM_SELECTED)
        self._platform_combo = ttk.Combobox(
            platform_frame, textvariable=self._platform_var, values=[], state="readonly", width=20
        )
        self._platform_combo.pack(side="left")
        self._platform_combo.bind("<<ComboboxSelected>>", self._on_platform_selected)
        self._platform_info_var = tk.StringVar(value="Suche MOSPs am Broker ...")
        ttk.Label(platform_frame, textvariable=self._platform_info_var).pack(side="left", padx=(10, 0))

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
        # the emergency stop must always be available, in every mode
        self._estop_panel.set_enabled(selected)

    @staticmethod
    def _label(platform_id: str, online: bool) -> str:
        return platform_id if online else f"{platform_id} (offline)"

    def _update_platform_list(self) -> None:
        labels = [self._label(pid, self._online.get(pid, True)) for pid in sorted(self._platforms)]
        self._platform_combo.configure(values=labels)
        if self._topics is not None:
            pid = self._topics.platform_id
            self._platform_var.set(self._label(pid, self._online.get(pid, True)))

    def _on_online_state(self, platform_id: str, state: OnlineState) -> None:
        self._online[platform_id] = state.online
        self._update_platform_list()

    def _on_platform_found(self, configuration: MOSPConfiguration) -> None:
        self._platforms[configuration.platform_id] = configuration
        self._update_platform_list()
        if self._topics is None:
            self._platform_info_var.set(f"{len(self._platforms)} MOSP(s) gefunden")
        elif configuration.platform_id == self._topics.platform_id:
            # the selected platform was restarted and published its configuration again
            self._max_pwm = configuration.max_pwm

    def _on_platform_selected(self, event: "tk.Event[ttk.Combobox]") -> None:
        platform_id = self._platform_var.get().split(" ")[0]  # without " (offline)"
        if self._topics is not None and platform_id == self._topics.platform_id:
            return

        # stop the previously selected MOSP before switching
        self._platform_client.send_motor(0, 0)
        self._slider_pad.stop()
        self._target_x = self._target_y = 0.0
        self._last_sent_pwm = None

        configuration = self._platforms[platform_id]
        self._topics = Topics(platform_id)
        self._max_pwm = configuration.max_pwm
        self._platform_client.select_platform(self._topics)

        # shown until the retained state/mode of the MOSP arrives (immediately after subscribing)
        self._mode_var.set("Manuell")
        self._update_controls_enabled()
        self.title(f"MOSP Controller - {platform_id}")
        self._platform_info_var.set(f"max PWM {self._max_pwm}")
        self.logger.info(f"Selected MOSP '{platform_id}'")

    def _on_joystick(self, x: float, y: float) -> None:
        self._target_x = x
        self._target_y = y

    def _on_mode_selected(self, event: "tk.Event[ttk.Combobox]") -> None:
        mode_label = self._mode_var.get()
        self._update_controls_enabled()
        self._platform_client.send_platform_mode(PLATFORM_MODES[mode_label])

    def _on_emergency_stop_toggle(self, active: bool) -> None:
        reason = "manual" if active else "manual_release"
        self._platform_client.send_emergency_stop(reason=reason, active=active)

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
            if platform_id_from_topic(topic) == data.platform_id:
                self._on_platform_found(data)
            return
        if isinstance(data, OnlineState):
            platform_id = platform_id_from_topic(topic)
            if platform_id is not None:
                self._on_online_state(platform_id, data)
            return

        topics = self._topics
        if topics is None:
            return
        if topic == topics.IMU and isinstance(data, IMUData):
            self._imu_panel.show(data)
        elif topic == topics.WHEEL_RPM_LEFT and isinstance(data, RotationData):
            self._rotation_left.show(data)
        elif topic == topics.WHEEL_RPM_RIGHT and isinstance(data, RotationData):
            self._rotation_right.show(data)
        elif topic == topics.ULTRASONIC and isinstance(data, UltrasonicData):
            self._ultrasonic.show(data)
        elif topic == topics.OBSTACLE and isinstance(data, ObstacleData):
            self._obstacle_panel.add(data)
        elif topic == topics.EMERGENCY_STOP_STATE and isinstance(data, EmergencyStopState):
            self._estop_panel.show_stop(data)
            if data.active:
                self._slider_pad.stop()
        elif topic == topics.MODE and isinstance(data, PlatformModeState):
            self._show_mode(data.mode)
        elif topic == topics.FORWARD_BLOCKED and isinstance(data, ForwardBlockedState):
            self._obstacle_panel.show_forward_blocked(data)
            if not data.blocked:
                # send the current joystick position again: the platform drives on only if the
                # joystick is still pushed forward (the GUI sends otherwise only on changes)
                self._last_sent_pwm = None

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
            left_norm, right_norm = mix_drive(self._target_x, self._target_y)
            pwm_left = int(round(_clamp(left_norm * self._max_pwm, -self._max_pwm, self._max_pwm)))
            pwm_right = int(round(_clamp(right_norm * self._max_pwm, -self._max_pwm, self._max_pwm)))

            current = (pwm_left, pwm_right)
            if current != self._last_sent_pwm:
                self._platform_client.send_motor(pwm_left, pwm_right)
                self._last_sent_pwm = current

        self._motor_job = self.after(MOTOR_SEND_INTERVAL_MS, self._motor_send_tick)

    def _heartbeat_tick(self) -> None:
        self._platform_client.send_heartbeat()  # only sent if a MOSP is selected
        self._heartbeat_job = self.after(HEARTBEAT_INTERVAL_MS, self._heartbeat_tick)

    def _on_close(self) -> None:
        self.after_cancel(self._poll_job)
        self.after_cancel(self._motor_job)
        self.after_cancel(self._heartbeat_job)
        try:
            self._platform_client.send_motor(0, 0, qos=1)  # last messages with QoS 1: must not get lost
            self._platform_client.send_heartbeat(active=False)  # sign off: no emergency stop
            self._platform_client.disconnect()
        except Exception:
            self.logger.exception("Error while shutting down MQTT client")
        self.destroy()
