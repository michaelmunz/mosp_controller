from sensors.sensor import Sensor
from mqtt_sensor_client import MQTTSensorClient
from data import MQTTData, IMUData

class IMU(Sensor):
    def __init__(self, serial_interface, client_id):
        super().__init__(serial_interface, client_id)                
        self.start_tick = None                
        
        

    def on_sensor_data(self, code, decoded):
        if code == 0x00B4:
            # timestamp (STM32 HAL_GetTick)
            timestamp = int.from_bytes(decoded[2:6], "little", signed=False)

            if self.start_tick is None:
                self.start_tick = timestamp
            t = (timestamp - self.start_tick) / 1000.0  # seconds

            # IMU measurements
            ax_val = int.from_bytes(decoded[6:8], "little", signed=True)
            ay_val = int.from_bytes(decoded[8:10], "little", signed=True)
            az_val = int.from_bytes(decoded[10:12], "little", signed=True)

            print(f"t={t:.3f}s  ax={ax_val}  ay={ay_val}  az={az_val}")
            
            # use the original timestamp for transmitting the sensor data
            data = IMUData(client_id, timestamp=timestamp, ax=ax_val, ay=ay_val, az=az_val)
            self.mqtt_client.publish("/sensors/imu/data", data)
            

            