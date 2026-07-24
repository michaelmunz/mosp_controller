import typing
from . import utils as utils
from .mqtt.mqtt_client import BasicMQTTClient

from mosp_controller.mqtt.mqtt_data import MQTTData, MotorCommand, MotorCommand, UltrasonicData, UltrasonicData


class ObstacleAvoidance(BasicMQTTClient):
    def __init__(self, client_id: str):
        super().__init__(client_id, topics_to_subscribe = ["sensors/distance/ultrasonic"])
        self.logger = utils.get_logger(self, client_id)
        self.enabled = False  # Obstacle avoidance is disabled by default
        
        
    def enable(self, enabled: bool) -> None:
        """ Enable or disable the obstacle avoidance system """
        self.enabled = enabled
        if enabled:
            self.logger.info("Obstacle avoidance system enabled.")
        else:
            self.logger.info("Obstacle avoidance system disabled.")

    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (sensordata / distance reading) is received from the broker"""
        
        if not self.enabled:
            return
        
        if not isinstance(data, UltrasonicData):
            self.logger.debug("Received message is not a UltrasonicData. Ignoring.")
            return
            
        ultrasonic_data = typing.cast(UltrasonicData, data)
        tof_us = ultrasonic_data.tof_us
        
        if tof_us < 20:  # if distance is less than 20 cm, we consider it an obstacle
            self.logger.info(f"Obstacle detected at {tof_us} cm! Stopping the platform.")
            # Here you would send a command to stop the platform, e.g., publish a ControlCommand with zero speed.
            motor_left = MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)
            motor_right = MotorCommand(timestamp=utils.get_current_timestamp(), pwm=0)
            self.publish("commands/motor/left_motor", motor_left)
            self.publish("commands/motor/right_motor", motor_right)