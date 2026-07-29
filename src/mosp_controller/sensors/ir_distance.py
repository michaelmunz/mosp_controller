from .. import utils as utils
from ..sensors.base_sensor import Sensor
from ..mqtt.mqtt_data import DistanceData

class IRDistance(Sensor):
    def __init__(self, serial_interface, sensor_id, code):
        super().__init__(serial_interface, sensor_id, code)                
        self.start_tick = None             
        self.logger = utils.get_logger(self)
        
        

    def on_serial_data(self, decoded: bytes) -> bool:                    
        distance_data = DistanceData.from_bytes(decoded)
        timestamp = distance_data.timestamp
        
        if self.start_tick is None:
            self.start_tick = timestamp
        t = (timestamp - self.start_tick) / 1000.0  # seconds


        self.logger.debug(f"t={t:.3f}s distance={distance_data.distance_mm} mm")
        
        # use the original timestamp for transmitting the sensor data            
        self.mqtt_publisher.publish(self.get_topic(), distance_data)
        return True


    def get_topic(self) -> str:
        return f"sensors/distance/{self.get_client_id()}"

            