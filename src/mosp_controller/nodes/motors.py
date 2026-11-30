"""Helper for nodes that have to stop the motors (safety node, obstacle avoidance)."""

from .. import utils
from ..core.node import Node
from ..mqtt.mqtt_data import MotorCommand


def stop_motors(node: Node, retain: bool = False) -> None:
    """Send PWM 0 to both motors.

    Sent with QoS 1 (acknowledged by the broker) and twice: a single frame lost on the serial line
    must not leave a motor running.
    Send the state that causes the stop (e.g. state/emergency_stop) BEFORE calling this function:
    then the guards of the serial bridge already drop other motor commands when the stop arrives.

    Args:
        node: the node that sends the stop
        retain: True: the broker keeps the stop and delivers it to the serial bridge whenever it
            (re)starts - used once at start of the safety node
    """
    stop = MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)
    for _ in range(2):
        node.publish(node.topics.MOTOR_LEFT, stop, retain=retain, qos=1)
        node.publish(node.topics.MOTOR_RIGHT, stop, retain=retain, qos=1)
