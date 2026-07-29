from .. import utils as utils
from .base_sensor import Sensor
from ..mqtt.mqtt_data import UltrasonicData

class Ultrasonic(Sensor):
    def __init__(self, serial_interface, sensor_id: str, code: int):
        super().__init__(serial_interface, sensor_id, code)                
        self.code = code        
        self.start_tick = None             
        self.logger = utils.get_logger(self)
        
        

    def on_serial_data(self, decoded: bytes) -> bool:        
        us_data = UltrasonicData.from_bytes(decoded)
        timestamp = us_data.timestamp
        
        if self.start_tick is None:
            self.start_tick = timestamp
        t = (timestamp - self.start_tick) / 1000.0  # seconds


        self.logger.debug(f"t={t:.3f}s  tof_us={us_data.tof_us}")
        
        # use the original timestamp for transmitting the sensor data            
        self.mqtt_publisher.publish(self.get_topic(), us_data)
        return True
    
    
    def get_topic(self) -> str:
        return f"sensors/distance/{self.get_client_id()}"

            