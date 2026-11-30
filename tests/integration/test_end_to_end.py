"""End-to-end tests: controller, GUI client and CLI communicate via a real MQTT broker.

The controller runs as separate process without serial interface. The tests need a running
MQTT broker and are skipped otherwise:

    MOSP_TEST_BROKER=localhost:1883 uv run pytest -m integration

A broker can be started with docker:

    docker run --rm -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf
"""

import os
import pathlib
import queue
import re
import subprocess
import sys
import threading
import time
import typing
import uuid

import paho.mqtt.client as mqtt
import pytest

from mosp_controller.config import RemoteConfiguration
from mosp_controller.core.mqtt_bus import MqttBus
from mosp_controller.mqtt.mqtt_data import (
    AutonomousModeCommand,
    EmergencyStopCommand,
    EmergencyStopState,
    ForwardBlockedState,
    Heartbeat,
    MOSPConfiguration,
    MQTTData,
    ObstacleData,
    OnlineState,
    PlatformModeState,
    RotationData,
    UltrasonicData,
)
from mosp_controller.remote.gui.app import GuiControllerClient
from mosp_controller.topics import Topics

BROKER = os.environ.get("MOSP_TEST_BROKER", "")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not BROKER, reason="no MQTT broker, set MOSP_TEST_BROKER=host:port"),
]

TIMEOUT_S = 10.0


def broker_address() -> typing.Tuple[str, int]:
    host, _, port = BROKER.partition(":")
    return host, int(port or 1883)


class Controller:
    """mosp-controller running as subprocess, collects its log output."""

    def __init__(self, config_file: pathlib.Path):
        self.lines: typing.List[str] = []
        self._lock = threading.Lock()
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "mosp_controller.main",
                "--config",
                str(config_file),
                "--loglevel",
                "DEBUG",
                "--no-docker",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        threading.Thread(target=self._read_output, daemon=True).start()

    def _read_output(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            with self._lock:
                self.lines.append(line.rstrip())

    def log_contains(self, text: str) -> bool:
        with self._lock:
            return any(text in line for line in self.lines)

    def wait_for_log(self, text: str, timeout: float = TIMEOUT_S) -> bool:
        return wait_until(lambda: self.log_contains(text), timeout)

    def wrote_pwm(self, pwm: int, motor: str = "motor_(left|right)") -> bool:
        """True if the serial bridge wrote a motor command with this PWM (see SerialBridge.on_command)."""
        pattern = re.compile(rf"{motor} -> serial: .*\bpwm={pwm}(?!\d)")
        with self._lock:
            return any(pattern.search(line) for line in self.lines)

    def wait_for_pwm(self, pwm: int, motor: str = "motor_(left|right)", timeout: float = TIMEOUT_S) -> bool:
        return wait_until(lambda: self.wrote_pwm(pwm, motor), timeout)

    def output(self) -> str:
        with self._lock:
            return "\n".join(self.lines)

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def wait_until(condition: typing.Callable[[], bool], timeout: float = TIMEOUT_S) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


@pytest.fixture(scope="module")
def platform_id() -> str:
    # unique id: tests on a shared broker do not interfere with each other or with real MOSPs
    return f"ci-{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
def remote_config_file(tmp_path_factory: pytest.TempPathFactory) -> pathlib.Path:
    host, port = broker_address()
    path = tmp_path_factory.mktemp("remote") / "config_remote.ini"
    path.write_text(f"[MQTT]\nhost = {host}\nport = {port}\n", encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def controller(tmp_path_factory: pytest.TempPathFactory, platform_id: str) -> typing.Iterator[Controller]:
    host, port = broker_address()
    config_file = tmp_path_factory.mktemp("controller") / "config.ini"
    config_file.write_text(
        f"[MOSP]\nplatform_id = {platform_id}\n"
        "[SERIAL]\nport =\n"  # no serial interface
        f"[MQTT]\nhost = {host}\nport = {port}\n"
        "[PLATFORM]\nwheel_diameter_mm = 65\nwheel_base_mm = 130\nmax_pwm = 100\n",
        encoding="utf-8",
    )
    process = Controller(config_file)
    try:
        assert process.wait_for_log("Publishing MOSP configuration"), "controller did not start:\n" + process.output()
        yield process
    finally:
        process.stop()
        # remove the retained configuration of the test MOSP from the broker
        cleanup = mqtt.Client(
            client_id=f"cleanup-{uuid.uuid4().hex[:8]}", callback_api_version=mqtt.CallbackAPIVersion.VERSION2
        )
        cleanup.connect(host, port)
        cleanup.loop_start()
        for topic in (Topics(platform_id).CONFIGURATION, Topics(platform_id).PLATFORM_FREQUENCY):
            cleanup.publish(topic, b"", retain=True).wait_for_publish(timeout=5)
        cleanup.loop_stop()
        cleanup.disconnect()


@pytest.fixture(scope="module")
def operator(controller: Controller) -> typing.Iterator[MqttBus]:
    """A connection to the broker used by the test setup itself."""
    host, port = broker_address()
    bus = MqttBus(host, port, client_id=f"test-operator-{uuid.uuid4().hex[:6]}")
    bus.connect()
    assert bus.wait_until_connected(TIMEOUT_S), "test operator could not connect to the broker"
    yield bus
    bus.disconnect()


@pytest.fixture(autouse=True)
def platform_released(request: pytest.FixtureRequest) -> None:
    """Every test starts with a released platform, so a failing test does not make the following ones
    fail as well (an emergency stop is latching)."""
    if "controller" not in request.fixturenames:
        return
    bus: MqttBus = request.getfixturevalue("operator")
    topics = Topics(request.getfixturevalue("platform_id"))
    bus.publish(topics.EMERGENCY_STOP, EmergencyStopCommand(timestamp=1, reason="test setup", active=False))
    time.sleep(0.2)


@pytest.fixture
def gui_client(remote_config_file: pathlib.Path) -> typing.Iterator[typing.Tuple[GuiControllerClient, "queue.Queue"]]:
    data_queue: "queue.Queue[typing.Tuple[str, MQTTData]]" = queue.Queue()
    client = GuiControllerClient(data_queue, RemoteConfiguration(str(remote_config_file)))
    assert wait_until(client.is_connected), "GUI client could not connect to the broker"
    yield client, data_queue
    client.disconnect()


def wait_for_message(
    data_queue: "queue.Queue", condition: typing.Callable[[str, MQTTData], bool]
) -> typing.Optional[MQTTData]:
    deadline = time.monotonic() + TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            topic, data = data_queue.get(timeout=0.1)
        except queue.Empty:
            continue
        if condition(topic, data):
            return data
    return None


def test_gui_finds_mosp_by_retained_configuration(controller: Controller, gui_client, platform_id: str):
    client, data_queue = gui_client

    configuration = wait_for_message(
        data_queue, lambda topic, data: isinstance(data, MOSPConfiguration) and data.platform_id == platform_id
    )

    assert isinstance(configuration, MOSPConfiguration), "configuration of the MOSP not received"
    assert configuration.max_pwm == 100
    assert any(sensor["topic"] == Topics(platform_id).WHEEL_RPM_LEFT for sensor in configuration.sensors)


def test_gui_sends_nothing_before_selection(controller: Controller, gui_client):
    client, _ = gui_client

    client.send_motor(11, 11)
    time.sleep(1.0)

    assert not controller.wrote_pwm(11)


def test_gui_controls_selected_mosp(controller: Controller, gui_client, platform_id: str):
    client, data_queue = gui_client
    topics = Topics(platform_id)
    client.select_platform(topics)
    time.sleep(0.5)  # let the subscriptions become active

    client.send_motor(12, -12)
    assert controller.wait_for_pwm(12, "motor_left")
    assert controller.wait_for_pwm(-12, "motor_right")

    # sensor data of the selected MOSP reaches the GUI (published here, as there is no serial interface)
    client.publish(topics.WHEEL_RPM_LEFT, RotationData(timestamp=1, code=0x635, rpm=77))
    data = wait_for_message(data_queue, lambda topic, d: topic == topics.WHEEL_RPM_LEFT)
    assert isinstance(data, RotationData) and data.rpm == 77


def test_invalid_message_does_not_stop_controller(controller: Controller, gui_client, platform_id: str):
    client, _ = gui_client
    topics = Topics(platform_id)
    client.select_platform(topics)

    # raw paho client of the MqttBus: publish something that is not a message
    client.bus.client.publish(topics.MOTOR_LEFT, "this is not a message")  # type: ignore[attr-defined]
    assert controller.wait_for_log("Dropping invalid message")

    client.send_motor(13, 13)
    assert controller.wait_for_pwm(13, "motor_left"), "controller stopped after invalid message"


def test_cli_with_id(controller: Controller, remote_config_file: pathlib.Path, platform_id: str):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mosp_controller.remote.cli_main",
            "--config",
            str(remote_config_file),
            "--id",
            platform_id,
            "--loglevel",
            "INFO",
        ],
        input="l 21\nx\n",
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert controller.wait_for_pwm(21, "motor_left"), result.stdout + result.stderr

    # the CLI signed off when exiting: its heartbeat watchdog must not stop the platform afterwards
    time.sleep(1.5)
    assert not controller.log_contains("heartbeat lost: cli-"), controller.output()[-3000:]


def test_cli_selection_list(controller: Controller, remote_config_file: pathlib.Path, platform_id: str):
    # the MOSP of this test run is not necessarily the only one on the broker: select it by its number
    probe = subprocess.run(
        [
            sys.executable,
            "-m",
            "mosp_controller.remote.cli_main",
            "--config",
            str(remote_config_file),
            "--loglevel",
            "INFO",
        ],
        input="x\n",
        capture_output=True,
        text=True,
        timeout=30,
    )
    numbers = [
        line.split(":")[0].strip() for line in probe.stdout.splitlines() if line.strip().endswith(f": {platform_id}")
    ]
    assert numbers, f"MOSP {platform_id} not in selection list:\n{probe.stdout}"

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mosp_controller.remote.cli_main",
            "--config",
            str(remote_config_file),
            "--loglevel",
            "INFO",
        ],
        input=f"{numbers[0]}\nl 22\nx\n",
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert controller.wait_for_pwm(22, "motor_left"), f"selected {numbers[0]}:\n{result.stdout}\n{result.stderr}"


def ultrasonic(dist_mm: int) -> UltrasonicData:
    return UltrasonicData(timestamp=1, code=0x601, tof_us=dist_mm * 58 // 10, dist_mm=dist_mm)


def test_platform_publishes_mode(controller: Controller, gui_client, platform_id: str):
    client, data_queue = gui_client
    topics = Topics(platform_id)
    client.select_platform(topics)

    state = wait_for_message(data_queue, lambda topic, data: topic == topics.MODE)

    assert isinstance(state, PlatformModeState), "retained state/mode not received"
    assert state.mode == AutonomousModeCommand.MANUAL_MODE


def test_nodes_on_platform_block_forward_in_front_of_obstacle(controller: Controller, gui_client, platform_id: str):
    """Distributed chain: GUI sets mode -> platform publishes state/mode -> obstacle_avoidance (a node
    on the controller) is enabled; ultrasonic -> obstacle_detector -> obstacle -> forward blocked ->
    the avoidance stops the motors; driving backwards works; a clear measurement releases."""
    client, data_queue = gui_client
    topics = Topics(platform_id)
    client.select_platform(topics)
    time.sleep(0.5)

    client.send_platform_mode(AutonomousModeCommand.AVOID_OBSTACLES_MODE)
    state = wait_for_message(
        data_queue,
        lambda topic, data: (
            isinstance(data, PlatformModeState) and data.mode == AutonomousModeCommand.AVOID_OBSTACLES_MODE
        ),
    )
    assert state is not None, "platform did not report the mode 'avoid obstacles'"

    try:
        client.send_motor(41, 41)  # driving forward
        assert controller.wait_for_pwm(41, "motor_left")

        # sensor data as it would come from the bridge (there is no serial interface here)
        client.publish(topics.ULTRASONIC, ultrasonic(150))

        blocked = wait_for_message(
            data_queue, lambda topic, data: isinstance(data, ForwardBlockedState) and data.blocked
        )
        assert isinstance(blocked, ForwardBlockedState), "forward not blocked:\n" + controller.output()[-3000:]
        assert controller.wait_for_pwm(0, "motor_left"), "motor driving forward was not stopped"

        client.send_motor(-42, -42)  # backing away is allowed
        assert controller.wait_for_pwm(-42, "motor_left")

        client.publish(topics.ULTRASONIC, ultrasonic(300))  # way clear (>= 200 + 50 mm)
        released = wait_for_message(
            data_queue, lambda topic, data: isinstance(data, ForwardBlockedState) and not data.blocked
        )
        assert isinstance(released, ForwardBlockedState), "forward block not released"
    finally:
        # leave the MOSP usable for other tests
        client.send_motor(0, 0)
        client.send_platform_mode(AutonomousModeCommand.MANUAL_MODE)
        time.sleep(0.5)


def test_node_runs_as_separate_process(remote_config_file: pathlib.Path, gui_client):
    """A node started with mosp-node (e.g. on the PC) works with the MOSP via the broker."""
    client, data_queue = gui_client
    platform_id = f"ci-{uuid.uuid4().hex[:8]}"  # own MOSP id: no controller runs for it, only the node
    topics = Topics(platform_id)
    client.select_platform(topics)

    node = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "mosp_controller.nodes.runner",
            "obstacle_detector",
            "--id",
            platform_id,
            "--config",
            str(remote_config_file),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        # the node subscribes after connecting: publish until it reacts
        obstacle = None
        deadline = time.monotonic() + TIMEOUT_S
        while obstacle is None and time.monotonic() < deadline:
            client.publish(topics.ULTRASONIC, ultrasonic(300))
            obstacle = wait_for_message_within(data_queue, lambda topic, data: topic == topics.OBSTACLE, 0.5)
        assert isinstance(obstacle, ObstacleData), "node did not publish an obstacle"
        assert obstacle.distance_mm == 300
    finally:
        node.terminate()
        node.wait(timeout=5)


def wait_for_message_within(data_queue: "queue.Queue", condition, timeout: float) -> typing.Optional[MQTTData]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            topic, data = data_queue.get(timeout=0.05)
        except queue.Empty:
            continue
        if condition(topic, data):
            return data
    return None


def test_controller_sets_sensor_frequency_at_start(controller: Controller):
    """The platform node publishes the frequency (retained) before the connection exists; the
    MqttBus sends it after connecting and the serial bridge writes it to the microcontroller."""
    assert controller.wait_for_log("platform_frequency -> serial:"), controller.output()[-3000:]
    assert controller.log_contains("frequency=120")


def test_controller_reports_online(controller: Controller, gui_client, platform_id: str):
    """The controller publishes state/online (retained); the GUI listens to it for all MOSPs."""
    client, data_queue = gui_client

    state = wait_for_message(
        data_queue, lambda topic, data: topic == Topics(platform_id).ONLINE and isinstance(data, OnlineState)
    )

    assert isinstance(state, OnlineState) and state.online


def test_lost_heartbeat_stops_platform(controller: Controller, gui_client, platform_id: str):
    """Dead man's switch: an operator sends heartbeats, then they stop (WLAN lost, GUI crashed) ->
    the safety node stops the platform and sets the motors to 0."""
    client, data_queue = gui_client
    topics = Topics(platform_id)
    client.select_platform(topics)
    time.sleep(0.5)

    lost_operator = f"lost-{uuid.uuid4().hex[:6]}"
    for _ in range(3):
        client.publish(topics.HEARTBEAT, Heartbeat(timestamp=1, client_id=lost_operator))
        time.sleep(0.2)
    # no more heartbeats from now on

    try:
        stop = wait_for_message(data_queue, lambda topic, data: isinstance(data, EmergencyStopState) and data.active)
        assert isinstance(stop, EmergencyStopState), "no emergency stop:\n" + controller.output()[-3000:]
        assert stop.reason == f"heartbeat lost: {lost_operator}"
        assert controller.wait_for_pwm(0, "motor_right")

        # locked: motor commands are ignored until the stop is released
        client.send_motor(33, 33)
        time.sleep(0.5)
        assert not controller.wrote_pwm(33)
    finally:
        client.send_emergency_stop("manual_release", active=False)

    released = wait_for_message(
        data_queue, lambda topic, data: isinstance(data, EmergencyStopState) and not data.active
    )
    assert released is not None, "no release:\n" + controller.output()[-3000:]

    # like the GUI, send the command repeatedly: the release may reach the bridge a bit later than the GUI
    def drive_and_check() -> bool:
        client.send_motor(34, 34)
        return controller.wait_for_pwm(34, "motor_left", timeout=0.3)

    assert wait_until(drive_and_check, TIMEOUT_S), "motors still locked after release"
