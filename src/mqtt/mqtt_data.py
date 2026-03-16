from typing import Union
import json
from pydantic import BaseModel


class MQTTData(BaseModel):
    classname: Union[str, None] = None 
    
    def __init__(self, **data):                            
        data['classname'] = classname = self.__class__.__name__
        super().__init__(**data)
    
    def to_json(self) -> str:                
        return self.model_dump_json()
    
    @classmethod
    def from_json(cls, json_str: str) -> 'MQTTData':
        
        json_dict = json.loads(json_str)
        classname = json_dict.get('classname', None)
        if classname is None:
            raise ValueError("JSON string does not contain 'classname' field.")
        
        glob = globals()
        class_to_create = glob[classname]
        data = class_to_create.model_validate_json(json_str)
        return data

class SensorData(MQTTData):       
    timestamp: int


class ControlCommand(MQTTData):    
    timestamp: int

#######
# Below are some specific data classes for our use case. They can be extended as needed.
#######

class PlatformFrequencyCommand(ControlCommand):       
    frequency: int  # in Hz    
    
    @staticmethod
    def to_bytes(command: 'PlatformFrequencyCommand', id: int) -> bytes:        
        freq = command.frequency    
        freq_bytes = freq.to_bytes(2, "little", signed=False)
        id_bytes = id.to_bytes(2, "little", signed=False)
        data = bytearray([])
        data.extend(id_bytes)
        data.extend(freq_bytes)
        return data
    
    
class IMUData(SensorData):    
    ax: int
    ay: int
    az: int
    
    
    @staticmethod
    def from_bytes(bytes_data: bytes) -> 'IMUData':        
        timestamp = int.from_bytes(bytes_data[2:6], "little", signed=False)
        # IMU measurements
        ax_val = int.from_bytes(bytes_data[6:8], "little", signed=True)
        ay_val = int.from_bytes(bytes_data[8:10], "little", signed=True)
        az_val = int.from_bytes(bytes_data[10:12], "little", signed=True)
        return IMUData(timestamp=timestamp, ax=ax_val, ay=ay_val, az=az_val)


cc1 = ControlCommand(timestamp=123456789)

cc1_json = cc1.to_json()
print(f"ControlCommand as JSON: {cc1_json}")
cc2 = ControlCommand.from_json(cc1_json)
print(f"ControlCommand from JSON: {cc2}")

