import json
from pydantic import BaseModel


class MQTTData(BaseModel):

    
    def __init__(self, timestamp, **data):
        
        data['timestamp'] = timestamp
        data['classname'] = self.__class__.__name__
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
    
    def __init__(self, timestamp, **data):
        super().__init__(timestamp, **data)
        

class ControlCommand(MQTTData):
    def __init__(self, timestamp, **data):
        super().__init__(timestamp, **data)
    

class PlatformFrequencyCommand(ControlCommand):       
    frequency: int  # in Hz
    
    def __init__(self, timestamp, **data):
        super().__init__(timestamp, **data)
    
    
class IMUData(SensorData):    
    ax: int
    ay: int
    az: int
    
    def __init__(self, timestamp, ax: int, ay: int, az: int):
        super().__init__(timestamp, ax, ay, az)
    


 


cc1 = ControlCommand(timestamp=123456789)

cc1_json = cc1.to_json()
print(f"ControlCommand as JSON: {cc1_json}")
cc2 = ControlCommand.from_json(cc1_json)
print(f"ControlCommand from JSON: {cc2}")

