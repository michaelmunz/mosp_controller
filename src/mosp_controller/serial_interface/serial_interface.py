"""Serial interface (UART) to the microcontroller: reads, decodes and dispatches frames, writes frames."""

from threading import Lock, Thread
from typing import Protocol
import serial
from .cobs import calculate_checksum, cobs_decode, cobs_encode, verify_checksum
from .. import utils as utils


class SerialClient(Protocol):
    """Receiver of frames of the serial interface, e.g. the serial bridge."""

    def get_client_id(self) -> str:
        """Return a unique client ID for this client."""
        ...

    def on_serial_data(self, decoded) -> bool:
        """Handle incoming serial data. Return True if the data was handled, False otherwise."""
        ...


class SerialInterface:
    """Reads frames from the serial port in a thread and passes them to the client registered for their code."""

    def __init__(self, port: str | None, baudrate: int, timeout: float):
        """Open the serial port, if one is configured.

        Args:
            port: serial port, e.g. /dev/serial0; None or "": no serial interface (testing on a PC)
            baudrate: baud rate of the serial port
            timeout: read timeout in s
        """
        self.logger = utils.get_logger(self)
        if port is None or port == "":
            self.ser = None
            self.logger.warning("No serial port specified in config. Serial interface will not be initialized.")
        else:
            self.logger.debug(
                f"Initializing serial interface on port {port} with baudrate {baudrate} and timeout {timeout}..."
            )

            self.ser = serial.Serial(port=port, baudrate=baudrate, timeout=timeout)

        self.buffer = bytearray()
        self.clients: dict[int, SerialClient] = {}  # code -> client
        self._write_lock = Lock()

        self.continue_reading = True

    def stop_reading(self) -> None:
        """Stop the main loop for reading from the serial port."""
        self.continue_reading = False

    def register_client(self, client: SerialClient, code: int) -> None:
        """Register a client to receive data from the serial interface."""
        self.logger.debug(f"Registering client with id {client.get_client_id()}...")
        self.clients[code] = client

    def write_raw(self, data: bytes) -> None:
        """Write raw bytes to the serial port.

        Multiple actors (e.g. motor_left/motor_right) each run on their own MQTT
        client thread and can call this concurrently on the same underlying
        serial.Serial - the lock keeps two frames from interleaving on the wire.
        """
        if self.ser is not None:
            with self._write_lock:
                self.ser.write(data)

    def read_raw(self, size: int = 1) -> bytes:
        """Read raw bytes from the serial port."""
        if self.ser is not None:
            return self.ser.read(size)
        else:
            return b""

    def encode_and_write(self, data: bytes) -> None:
        # first calculate checksum and append to data
        cs = calculate_checksum(data)
        data = data + bytes([cs])  # append checksum as last byte

        encoded = cobs_encode(data)

        self.write_raw(encoded)  # COBS-Frame mit 0 als Endekennung

    def start_reading(self) -> Thread:
        """Start the main loop to read and decode incoming data from the serial port."""
        self.logger.info("Starting to read from serial port...")

        thread = Thread(target=self.read_and_decode, daemon=True)
        thread.start()

        return thread

    def read_and_decode(self) -> None:
        buffer = bytearray()

        while self.continue_reading:
            byte = self.read_raw(1)
            if not byte:
                continue

            # end-of-frame marker (will not part of the COBS-package)
            if byte == b"\x00":
                if buffer:
                    try:
                        decoded = cobs_decode(bytes(buffer))
                        code = int.from_bytes(decoded[0:2], "little", signed=False)

                        checksum = int.from_bytes(decoded[-1:], "little", signed=False)
                        checksum_correct = verify_checksum(decoded)
                        if not checksum_correct:
                            self.logger.warning(
                                f"Checksum mismatch for code {code}. Received checksum: {checksum}, calculated checksum: {calculate_checksum(decoded[:-1])}. Discarding data."
                            )
                            buffer.clear()
                            continue

                        # notify clients
                        client = self.clients.get(code)
                        if client is not None:
                            handled = client.on_serial_data(decoded)
                            if not handled:
                                self.logger.warning(f"Data of client with code {code} was not handled by any client.")

                        else:
                            self.logger.warning(f"There is no client registered for code {code}.")

                    except Exception as e:
                        self.logger.error(f"Decoding error: {e}")

                # clear buffer for next frame
                buffer.clear()

            else:
                buffer.extend(byte)

        self.logger.info("Stopped reading from serial port.")
