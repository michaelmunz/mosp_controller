import unittest
from mosp_controller.mqtt.mqtt_data import SensorData
import typing

class TestMQTTData(unittest.TestCase):
    def test_mqtt_data_json(self):
        sd1 = SensorData(timestamp=123456789, code = 42)
        sd1_json = sd1.to_json()
        sd2 = SensorData.from_json(sd1_json)

        self.assertEqual(sd1_json, sd2.to_json(), "JSON representations do not match!")
        
        self.assertIsInstance(sd1, SensorData, "sd1 is not an instance of SensorData!")
        sd2 = typing.cast(SensorData, sd2)  # type hint for mypy
        self.assertEqual(sd1.timestamp, sd2.timestamp, "Timestamps do not match!")
        self.assertEqual(sd1.code, sd2.code, "Codes do not match!")
        