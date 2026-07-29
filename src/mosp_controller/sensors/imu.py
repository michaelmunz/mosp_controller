import mosp_controller.utils as utils
from mosp_controller.sensors.base_sensor import Sensor
from mosp_controller.mqtt.mqtt_data import IMUData

class IMU(Sensor):
    def __init__(self, serial_interface, sensor_id: str, code: int):
        super().__init__(serial_interface, sensor_id, code)                
        self.code = code
        self.start_tick = None             
        self.logger = utils.get_logger(self)
        
        

    def on_serial_data(self, decoded: bytes) -> bool:
        
        imu_data = IMUData.from_bytes(decoded)
        timestamp = imu_data.timestamp
        
        if self.start_tick is None:
            self.start_tick = timestamp
        t = (timestamp - self.start_tick) / 1000.0  # seconds


        self.logger.debug(f"t={t:.3f}s  ax={imu_data.ax}  ay={imu_data.ay}  az={imu_data.az}")
        
        # use the original timestamp for transmitting the sensor data            
        self.mqtt_publisher.publish(self.get_topic(), imu_data)
        return True
    
    
    def get_topic(self) -> str:
        return f"sensors/odometry/{self.get_client_id()}"
            

            