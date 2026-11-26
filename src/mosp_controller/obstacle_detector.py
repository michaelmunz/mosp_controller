import typing
from . import utils as utils
from .mqtt.mqtt_client import BasicMQTTClient

from mosp_controller.mqtt.mqtt_data import MQTTData, ObstacleData, UltrasonicData
from .topics import Topics


class ObstacleDetector(BasicMQTTClient):
    def __init__(self, client_id: str, topics: Topics):
        self.topics = topics
        super().__init__(client_id, topics_to_subscribe = [topics.ULTRASONIC])
        self.logger = utils.get_logger(self, client_id)
        
        
    
    def on_mqtt_data(self, data: MQTTData, topic: str) -> None:
        """ The callback for when a message (sensordata / distance reading) is received from the broker"""
        
        if not isinstance(data, UltrasonicData):
            self.logger.debug("Received message is not a UltrasonicData. Ignoring.")
            return
            
        distance_data = typing.cast(UltrasonicData, data)
        distance_mm = distance_data.dist_mm
        
        if distance_mm < 400:  # if distance is less than this threshold, we consider it an obstacle
            self.logger.debug(f"Obstacle detected from ultrasonic sensor at {distance_mm} mm!")
            obstacle_data = ObstacleData(distance_mm=distance_mm, sources=["ultrasonic"])
            self.publish(self.get_topic(), obstacle_data)
            
            
            
    def get_topic(self) -> str:
        return self.topics.OBSTACLE
