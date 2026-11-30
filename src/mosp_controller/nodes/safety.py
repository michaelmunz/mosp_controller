"""Safety node: decides whether the platform may drive (emergency stop state machine)."""

import enum
import threading
import time
import typing

from .. import utils
from ..core.bus import MessageBus
from ..core.node import Node
from ..mqtt.mqtt_data import EmergencyStopCommand, EmergencyStopState, Heartbeat
from ..topics import Topics
from .motors import stop_motors


class SafetyState(enum.Enum):
    """States of the emergency stop state machine."""

    RUNNING = "running"  # the platform may drive
    STOPPED = "stopped"  # emergency stop: motors stopped and locked


class SafetyNode(Node):
    """State machine of the emergency stop, the only node that decides whether the platform may drive.

    Transitions::

        RUNNING --(emergency stop request: GUI button, CLI, ...)-------------------> STOPPED
        RUNNING --(heartbeat of an operator missing for heartbeat_timeout_s)-----> STOPPED
        STOPPED --(release request of an operator)-------------------------------> RUNNING

    The emergency stop is latching: once stopped, the platform stays stopped until someone releases
    it explicitly - also if the cause (e.g. the obstacle) is gone.

    Heartbeat (dead man's switch): operators like the GUI send a Heartbeat periodically while they
    control the platform. The first heartbeat of an operator arms the watchdog for it; if its
    heartbeats stop (WLAN lost, GUI crashed), the platform is stopped. An operator signs off with
    Heartbeat(active=False), then no stop is triggered.

    The current state is published retained on state/emergency_stop. When it changes to STOPPED,
    the node sends PWM 0 to the motors itself; the MotorGuard of the serial bridge drops all other
    motor commands while stopped. At start, the node sends PWM 0 retained, so the serial bridge stops
    the motors whenever it (re)starts - e.g. after a crash of the Raspberry Pi while driving.

    Subscribes:
        cmd/platform/emergency_stop (EmergencyStopCommand): requests to stop or release
        cmd/platform/heartbeat (Heartbeat): signs of life of the operators

    Publishes:
        state/emergency_stop (EmergencyStopState): current state, retained
        cmd/motor/left, cmd/motor/right (MotorCommand): PWM 0 when stopping; retained once at start
    """

    node_name = "safety"

    def __init__(
        self,
        bus: MessageBus,
        topics: Topics,
        heartbeat_timeout_s: float = 1.0,
        check_interval_s: float = 0.1,
        clock: typing.Callable[[], float] = time.monotonic,
    ):
        """Create the node.

        Args:
            bus: message bus to communicate with other nodes
            topics: topics of the platform this node belongs to
            heartbeat_timeout_s: stop if an operator's heartbeat is missing for this time
            check_interval_s: how often the heartbeats are checked; 0: not automatically (for tests,
                              call check_heartbeats() instead)
            clock: time source in seconds - replaced by a fake clock in tests
        """
        super().__init__(bus, topics)
        self.heartbeat_timeout_s = heartbeat_timeout_s
        self.check_interval_s = check_interval_s
        self.clock = clock
        self.state = SafetyState.RUNNING
        self.reason = "start"
        # time of the last heartbeat of each operator whose watchdog is armed
        self._last_heartbeat: typing.Dict[str, float] = {}
        # messages arrive in the MQTT thread, check_heartbeats() runs in its own thread.
        # RLock: publishing a new state may (with the InMemoryBus) lead back into this node.
        self._lock = threading.RLock()

    def start(self) -> None:
        self.subscribe(self.topics.EMERGENCY_STOP, self.on_request, EmergencyStopCommand)
        self.subscribe(self.topics.HEARTBEAT, self.on_heartbeat, Heartbeat)
        self._publish_state()
        stop_motors(self, retain=True)
        if self.check_interval_s > 0:
            self.every(self.check_interval_s, self.check_heartbeats)

    # --- events ------------------------------------------------------------------------------------------

    def on_request(self, request: EmergencyStopCommand) -> None:
        with self._lock:
            if request.active:
                self._transition(SafetyState.STOPPED, request.reason)
            else:
                self._transition(SafetyState.RUNNING, request.reason)

    def on_heartbeat(self, heartbeat: Heartbeat) -> None:
        with self._lock:
            if heartbeat.active:
                if heartbeat.client_id not in self._last_heartbeat:
                    self.logger.info(f"Heartbeat watchdog armed for {heartbeat.client_id}")
                self._last_heartbeat[heartbeat.client_id] = self.clock()
            elif self._last_heartbeat.pop(heartbeat.client_id, None) is not None:
                self.logger.info(f"{heartbeat.client_id} signed off, heartbeat watchdog disarmed")

    def check_heartbeats(self) -> None:
        """Stop the platform if the heartbeat of an operator is missing. Called periodically."""
        with self._lock:
            now = self.clock()
            lost = [client for client, last in self._last_heartbeat.items() if now - last > self.heartbeat_timeout_s]
            for client in lost:
                # disarm: a lost operator triggers only one stop; it is armed again by its next heartbeat
                del self._last_heartbeat[client]
                self.logger.warning(f"Heartbeat of {client} lost for more than {self.heartbeat_timeout_s} s")
                self._transition(SafetyState.STOPPED, f"heartbeat lost: {client}")

    # --- state machine --------------------------------------------------------------------------------------

    def _transition(self, new_state: SafetyState, reason: str) -> None:
        """Change the state (call with self._lock held). Repeated requests for the same state are ignored."""
        if new_state == self.state:
            return
        self.logger.warning(f"{self.state.value} -> {new_state.value} ({reason})")
        self.state = new_state
        self.reason = reason
        self._publish_state()  # first the state: the guards of the bridge then drop other motor commands
        if new_state == SafetyState.STOPPED:
            stop_motors(self)

    def _publish_state(self) -> None:
        state = EmergencyStopState(
            timestamp=utils.get_current_timestamp(), active=self.state == SafetyState.STOPPED, reason=self.reason
        )
        self.publish(self.topics.EMERGENCY_STOP_STATE, state, retain=True, qos=1)
