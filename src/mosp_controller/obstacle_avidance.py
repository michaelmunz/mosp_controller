import typing
import utils
from mqtt.mqtt_client import BasicMQTTClient
from mqtt.mqtt_data import MQTTData

from mosp_controller.mqtt.mqtt_data import ControlCommand


class ObstacleAvoidance(BasicMQTTClient):
    def __init__(self, client_id: str):
        super().__init__(client_id, topics_to_subscribe = ["sensors/distance/ultrasonic"]")
        self.logger = utils.get_logger(self, client_id)

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (sensordata / distance reading) is received from the broker"""
        
        if not isinstance(data, UltrasonicData):
            self.logger.debug("Received message is not a UltrasonicData. Ignoring.")
            return
            
        ultrasonic_data = typing.cast(UltrasonicData, data)
        dist = ultrasonic_data.distance
        
        if dist < 20:  # if distance is less than 20 cm, we consider it an obstacle
            self.logger.info(f"Obstacle detected at {dist} cm! Stopping the platform.")
            # Here you would send a command to stop the platform, e.g., publish a ControlCommand with zero speed.
            motor_left = MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)
            motor_right = MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)
            self.publish("commands/motor/left_motor", motor_left)
            self.publish("commands/motor/right_motor", motor_right)