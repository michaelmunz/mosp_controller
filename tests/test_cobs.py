import unittest
from mosp_controller.serial_interface.cobs import cobs_encode, cobs_decode, calculate_checksum, verify_checksum
from mosp_controller.mqtt.mqtt_data import PlatformFrequencyCommand

class TestCobs(unittest.TestCase):
    def test_cobs_encode_decode(self):
        original_data = b'\x01\x02\x00\x03\x04'
        encoded = cobs_encode(original_data)
        decoded = cobs_decode(encoded[:-1])  # remove end-of-frame marker before decoding
        self.assertEqual(decoded, original_data, "Decoded data does not match original!")
    
    def test_checksum(self):
        data = b'\x01\x02\x03\x04'
        cs = calculate_checksum(data)
        data_with_checksum = data + bytes([cs])  # append checksum as last byte
        
        encoded = cobs_encode(data_with_checksum)
        decoded = cobs_decode(encoded[:-1])  # remove end-of-frame marker before decoding
        
        self.assertTrue(verify_checksum(decoded), "Checksum verification failed!")


class TestKnownFrame(unittest.TestCase):
    """Reference frame "set platform frequency to 40 Hz" as sent to the microcontroller.

    Layout of the decoded frame: [code 0x0063 (2 bytes, little endian)] [frequency 40 = 0x0028 (2 bytes)] [checksum 0x8B]
    """

    ENCODED_FRAME = b"\x02\x63\x02\x28\x02\x8B\x00"  # COBS-encoded, incl. end-of-frame marker 0x00
    PAYLOAD = b"\x63\x00\x28\x00"
    CHECKSUM = 0x8B

    def test_decode_known_frame(self):
        decoded = cobs_decode(self.ENCODED_FRAME[:-1])  # remove end-of-frame marker before decoding

        self.assertEqual(decoded, self.PAYLOAD + bytes([self.CHECKSUM]))
        self.assertTrue(verify_checksum(decoded), "Checksum verification failed!")
        self.assertEqual(decoded[:-1], self.PAYLOAD, "Payload (without checksum) does not match!")

    def test_encode_platform_frequency_command(self):
        command = PlatformFrequencyCommand(timestamp=0, frequency=40)
        payload = PlatformFrequencyCommand.to_bytes(command, code=0x0063)
        self.assertEqual(payload, self.PAYLOAD)

        # same steps as SerialInterface.encode_and_write
        frame = cobs_encode(payload + bytes([calculate_checksum(payload)]))
        self.assertEqual(frame, self.ENCODED_FRAME)