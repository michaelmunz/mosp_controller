"""Framing of the serial protocol: COBS encoding and checksum.

COBS (Consistent Overhead Byte Stuffing) removes all 0 bytes from a frame, so a 0 byte can mark
the end of a frame. The last byte of a frame before encoding is a checksum (sum of all bytes mod 256).
"""


def cobs_decode(data: bytes) -> bytes:
    """Decode a COBS frame (with or without the final 0 byte). Raises ValueError if it is invalid."""
    output = bytearray()
    idx = 0
    eof = len(data)
    # ignore the last byte if it's the end-of-frame marker
    if data and data[-1] == 0:
        eof -= 1
    while idx < eof:
        code = data[idx]
        idx += 1
        if code == 0 or idx + code - 1 > eof + 1:
            raise ValueError("Invalid COBS frame: wrong code byte")
        for _ in range(code - 1):
            if idx >= eof:
                raise ValueError("Invalid COBS frame: block longer than the frame")
            output.append(data[idx])
            idx += 1
        if code < 0xFF and idx < eof:
            output.append(0)
    return bytes(output)


def cobs_encode(data: bytes) -> bytes:
    """Encode data with COBS and append the end-of-frame marker (0 byte)."""
    output = bytearray()
    idx = 0
    while idx < len(data):
        block_start = idx
        while idx < len(data) and data[idx] != 0 and (idx - block_start) < 0xFE:
            idx += 1
        block_length = idx - block_start + 1
        output.append(block_length)
        output.extend(data[block_start:idx])
        if idx < len(data) and data[idx] == 0:
            idx += 1

    # append end-of-frame marker
    output.extend(b"\x00")
    return bytes(output)


def calculate_checksum(data: bytes) -> int:
    """Checksum of the serial protocol: sum of all bytes modulo 256."""
    checksum = 0
    # TODO: verify!!
    for byte in data:
        checksum += byte
    checksum = checksum % 256
    return checksum


def verify_checksum(package: bytes) -> bool:
    """True if the last byte of the package is the checksum of the bytes before."""
    calculated_checksum = calculate_checksum(package[:-1])
    return calculated_checksum == package[-1]
