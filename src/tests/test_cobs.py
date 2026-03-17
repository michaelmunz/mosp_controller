import unittest
from mosp_controller.serial_interface.cobs import cobs_encode, cobs_decode, calculate_checksum, verify_checksum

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