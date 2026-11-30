# Adding a sensor or actuator

The serial protocol to the microcontroller is defined by two tables in
{py:mod}`mosp_controller.protocol`. The `serial_bridge` node works through them - there is no code
per sensor:

```python
# fmt: off
SENSORS = [
    #      name               code    message type    topic
    Sensor("imu",             0x00B4, IMUData,        "IMU"),
    Sensor("ultrasonic",      0x0601, UltrasonicData, "ULTRASONIC"),
    ...
]
# fmt: on
```

The current codes are listed in the [serial protocol reference](../generated/protocol.md).

## A new sensor

1. **Message class** in `src/mosp_controller/mqtt/mqtt_data.py`, derived from `SensorData`, with a
   static method `from_bytes(frame)` that decodes the frame (2 bytes code, 4 bytes timestamp, data):

   ```python
   class TemperatureData(SensorData):
       temperature_c: float

       @staticmethod
       def from_bytes(bytes_data: bytes) -> "TemperatureData":
           code = int.from_bytes(bytes_data[0:2], "little")
           timestamp = int.from_bytes(bytes_data[2:6], "little")
           raw = int.from_bytes(bytes_data[6:8], "little", signed=True)
           return TemperatureData(timestamp=timestamp, code=code, temperature_c=raw / 100)
   ```

2. **Topic** in the class `Topics` (`src/mosp_controller/topics.py`), and a line in `TOPIC_TABLE`
   in the same file for the documentation:

   ```python
   self.TEMPERATURE = self.sensor("temperature")
   ```

   ```python
   (("TEMPERATURE", TemperatureData, False, "Temperature of the platform in °C"),)
   ```

3. **One line** in `SENSORS` - the code must match the firmware:

   ```python
   SENSORS = [
       ...
       Sensor("temperature", 0x0610, TemperatureData, "TEMPERATURE"),
   ]
   ```

4. **Test:** add an example frame for the new message type in `tests/test_serial_bridge.py`
   (`EXAMPLES`). A guard test fails until this is done.

## A new actuator

Works the same way with a message class derived from `ControlCommand` with
`to_bytes(command, code)` and a line in `ACTUATORS`. If commands for the new actuator must be
blocked in certain states (e.g. during an emergency stop), add a guard, see
[Writing a guard](writing_a_guard.md).
