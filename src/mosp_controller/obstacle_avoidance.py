import typing
from . import utils as utils
from .mqtt.mqtt_client import BasicMQTTClient

from mosp_controller.mqtt.mqtt_data import EmergencyStopCommand, MQTTData, ObstacleData
from .topics import Topics


class ObstacleAvoidance(BasicMQTTClient):
    def __init__(self, client_id: str, topics: Topics):
        self.topics = topics
        super().__init__(client_id, topics_to_subscribe = [topics.OBSTACLE])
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
        
        if not isinstance(data, ObstacleData):
            self.logger.debug("Received message is not an ObstacleData. Ignoring.")
            return
            
        obstacle_data = typing.cast(ObstacleData, data)
        distance_mm = obstacle_data.distance_mm 
        
        if distance_mm < 200:  # if distance is less than this threshold, we consider it an obstacle to avoid
            self.logger.info(f"Obstacle detected at {distance_mm} mm from sensors {obstacle_data.sources}! Stopping the platform.")
            # Here you would send a command to stop the platform, e.g., publish a ControlCommand with zero speed.
            emergency_stop_command = EmergencyStopCommand(timestamp=utils.get_current_timestamp(), reason="obstacle")
            self.publish(self.get_topic(), emergency_stop_command)


    def get_topic(self) -> str:
        return self.topics.EMERGENCY_STOP