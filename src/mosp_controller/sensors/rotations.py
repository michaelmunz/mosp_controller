from .. import utils as utils
from ..sensors.base_sensor import Sensor
from ..mqtt.mqtt_data import RotationData

class Rotations(Sensor):
    def __init__(self, serial_interface, sensor_id: str, code: int):
        super().__init__(serial_interface, sensor_id, code)                
        self.code = code        
        self.start_tick = None             
        self.logger = utils.get_logger(self)
        
        

    def on_serial_data(self, decoded: bytes) -> bool:
        rot_data = RotationData.from_bytes(decoded)
        timestamp = rot_data.timestamp
        
        if self.start_tick is None:
            self.start_tick = timestamp
        t = (timestamp - self.start_tick) / 1000.0  # seconds


        self.logger.debug(f"{self.get_client_id()}: t={t:.3f}s, rpm={rot_data.rpm}")
        
        # use the original timestamp for transmitting the sensor data            
        self.mqtt_publisher.publish(self.get_topic(), rot_data)
        return True
            

    def get_topic(self) -> str:
        return f"sensors/rotations/{self.get_client_id()}"