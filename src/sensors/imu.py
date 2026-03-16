import logging
import utils
from sensors.base_sensor import Sensor
from mqtt.mqtt_data import IMUData

class IMU(Sensor):
    def __init__(self, serial_interface, sensor_id):
        super().__init__(serial_interface, sensor_id, ["/sensors/imu/"])                
        self.start_tick = None             
        self.logger = utils.get_logger(self)
        
        

    def on_serial_data(self, code: int, decoded: bytes) -> bool:
        if code == 0x00B4:
            
            imu_data = IMUData.from_bytes(decoded)
            timestamp = imu_data.timestamp
            
            if self.start_tick is None:
                self.start_tick = timestamp
            t = (timestamp - self.start_tick) / 1000.0  # seconds


            self.logger.debug(f"t={t:.3f}s  ax={imu_data.ax}  ay={imu_data.ay}  az={imu_data.az}")
            
            # use the original timestamp for transmitting the sensor data            
            self.mqtt_publisher.publish("/sensors/imu/data", imu_data)
            return True
        else:
            return False
            

            