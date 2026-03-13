import serial
from cobs import cobs_decode, cobs_encode


class serial_interface:

    def __init__(self, port, baudrate, timeout):
        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=timeout
        )
        self.buffer = bytearray()
        self.sensors = []
        
        
    def register_sensor(self, sensor):
        self.sensors.append(sensor)
        
        
    def write_raw(self, data: bytes):
        self.ser.write(data)
        
    def read_raw(self, size: int = 1):
        return self.ser.read(size)
    
    
    def encode_and_write(self, data: bytes):
        encoded = cobs_encode(data)
        self.write_raw(encoded + b'\x00')  # COBS-Frame mit 0 als Endekennung
    
    
    def read_and_decode(self):
        buffer = bytearray()
        # start time (for timestamping IMU data)
        start_tick = None
        while True:
            byte = self.read_raw(1)
            if not byte:
                continue

            if byte == b'\x00':  # Frame-Ende
                if buffer:
                    try:
                        decoded = cobs_decode(buffer)
                        code = int.from_bytes(decoded[0:2], "little", signed=False)

                        # notify sensors
                        for sensor in self.sensors:
                            sensor.new_data(code, decoded)
                            
                    except Exception as e:
                        print("Dekodierfehler:", e)

                # clear buffer for next frame
                buffer.clear()

            else:
                buffer.extend(byte)
