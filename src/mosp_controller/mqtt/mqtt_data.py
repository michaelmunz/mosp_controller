import logging
from typing import ClassVar, Union
import json
from pydantic import BaseModel
from .. import config as config


class MQTTData(BaseModel):
    classname: Union[str, None] = None 
    
    def __init__(self, **data):                            
        data['classname'] = classname = self.__class__.__name__
        super().__init__(**data)
    
    def to_json(self) -> str:                
        return self.model_dump_json()
    
    @classmethod
    def from_json(cls, json_str: str) -> 'MQTTData':
        
        logger = logging.getLogger(__name__)
        try:
            json_dict = json.loads(json_str)
        except json.JSONDecodeError as e:            
            errorstr = f"Failed to decode JSON string: {json_str}. Error: {e}"
            logger.error(errorstr)
            raise ValueError(errorstr)
        classname = json_dict.get('classname', None)
        if classname is None:
            errorstr = f"JSON string does not contain 'classname' field: {json_str}"
            logger.error(errorstr)  
            raise ValueError(errorstr)
        
        glob = globals()
        class_to_create = glob[classname]
        try:
            data = class_to_create.model_validate_json(json_str)
        except Exception as e:
            errorstr = f"Failed to validate JSON string for class {classname}: {json_str}. Error: {e}"
            logger.error(errorstr)
            raise ValueError(errorstr)
        return data

class SensorData(MQTTData):       
    timestamp: int
    code: int


class ControlCommand(MQTTData):    
    timestamp: int    
    
    
class MOSPConfiguration(MQTTData):
    """ Respresents the current configuration of the MOST platform: sensors, actors and their topics, etc."""
    
    sensors: list[dict]  # List of sensors with their configuration
    actors: list[dict]   # List of actors with their configuration
    platform: dict 

#######
# Below are some specific data classes. They can be extended as needed.
#######


### Commands (TO serial)

class PlatformFrequencyCommand(ControlCommand):       
    frequency: int  # in Hz    
    
    @staticmethod
    def to_bytes(command: 'PlatformFrequencyCommand', code: int) -> bytes:        
        code_bytes = code.to_bytes(2, "little", signed=False)
        freq = command.frequency    
        freq_bytes = freq.to_bytes(2, "little", signed=False)        
        data = bytearray([])
        data.extend(code_bytes)
        data.extend(freq_bytes)
        return (bytes(data))
    
    
class PlatformKinematicCommand(ControlCommand):
    """ Command to control the kinematics of the two-wheel differential drive platform. 
    It contains the velocity and the angular velocity of the platform, which will be converted to left and right motor commands by the platform actor.
    
    Attributes:
        velocity: The linear velocity of the platform in m/s.
        angular_velocity: The angular velocity of the platform in rad/s.
    """
    
    velocity: float  # in m/s
    angular_velocity: float  # in rad/s
    
    
class AutonomousModeCommand(ControlCommand):
    """ Command to set the autonomous mode of the platform. 
    It contains the mode, which will be processed by the platform actor.
    
    Attributes:
        mode: The autonomous mode of the platform. 0 = manual, 1 = autonomous.
    """
    
    MANUAL_MODE:ClassVar[int] = 0
    FULL_AUTONOMOUS_MODE:ClassVar[int] = 1
    AVOID_OBSTACLES_MODE:ClassVar[int] = 2
    
    mode: int  
    
class MotorCommand(ControlCommand):       
    pwm: int  # PWM value
    
    
    @staticmethod
    def to_bytes(command: 'MotorCommand', code: int) -> bytes:        
        code_bytes = code.to_bytes(2, "little", signed=False)
        pwm = command.pwm
        
        
        if pwm > 0:
            pwm |= 0x80 # Set the highest bit to indicate clockwise rotation
        else: 
            pwm = -pwm  # Take absolute value for PWM magnitude
            
        pwm_bytes = pwm.to_bytes(1, "little", signed=False)
        data = bytearray([])
        data.extend(code_bytes)
        data.extend(pwm_bytes)
        return (bytes(data))
    
    
    
class EmergencyStopCommand(ControlCommand):
    """ Command to stop the platform immediately. 
    It will be processed by the platform actor.
    """
    reason: str  # Reason for the emergency stop, e.g., "obstacle detected", "manual stop", etc.
    active: bool = True  # Flag to indicate if the emergency stop is active. Default is True.
    
    
################################################################    
## Sensor Data (FROM serial)

# each packet has the following structure:
# [code (2 bytes)] [timestamp (4 bytes)] [data (variable length)] [checksum (1 byte)] [0x00 (1 byte)]
class DistanceData(SensorData):
    distance_mm: int
    
    @staticmethod
    def from_bytes(bytes_data: bytes) -> 'DistanceData':
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)       
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        dist_mm = int(int.from_bytes(bytes_data[6:10], "little", signed=False)*10/58) # convert to mm
        return DistanceData(timestamp=timestamp, distance_mm=dist_mm, code=code)
    
    

    
    
    
class RotationData(SensorData):
    rpm: int
    
    @staticmethod
    def from_bytes(bytes_data: bytes) -> 'RotationData':
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)       
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)        
        rpm = int.from_bytes(bytes_data[6:10], "little", signed=False)
        return RotationData(timestamp=timestamp, rpm=rpm, code=code)

class IMUData(SensorData):    
    ax: int
    ay: int
    az: int
    
    
    @staticmethod
    def from_bytes(bytes_data: bytes) -> 'IMUData':
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)       
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        # IMU measurements
        ax_val = int.from_bytes(bytes_data[6:8], "little", signed=True)
        ay_val = int.from_bytes(bytes_data[8:10], "little", signed=True)
        az_val = int.from_bytes(bytes_data[10:12], "little", signed=True)
        return IMUData(timestamp=timestamp, ax=ax_val, ay=ay_val, az=az_val, code=code)



class UltrasonicData(SensorData):
    tof_us: int
    dist_mm: int # distance in mm, calculated from tof_us   
    
    
    @staticmethod
    def from_bytes(bytes_data: bytes) -> 'UltrasonicData':
        code = int.from_bytes(bytes_data[0:2], "little", signed=False)       
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        tof_us = int.from_bytes(bytes_data[6:10], "little", signed=False)
        dist_mm = tof_us * 10 // config.CONFIG.tof_to_cm_scaling  # convert to mm
        return UltrasonicData(timestamp=timestamp, tof_us=tof_us, dist_mm=dist_mm, code=code)



class ObstacleData(MQTTData):
    """ Data class for obstacle detection data. 
    It contains the distance to the nearest obstacle in millimeters.
    
    Attributes:
        distance_mm: The distance to the nearest obstacle in millimeters.
    """
    
    distance_mm: int
    sources: list[str]  # sources of the obstacle data, e.g., "ultrasonic", "ir_distance", etc.
    

if __name__ == "__main__":
    # Example usage
    cc1 = ControlCommand(timestamp=123456789)

    cc1_json = cc1.to_json()
    print(f"ControlCommand as JSON: {cc1_json}")
    cc2 = ControlCommand.from_json(cc1_json)
    print(f"ControlCommand from JSON: {cc2}")
