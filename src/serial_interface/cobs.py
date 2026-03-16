
# --- COBS Decode Funktion ---
@staticmethod
def cobs_decode(data: bytes) -> bytes:
    output = bytearray()
    idx = 0
    while idx < len(data):
        code = data[idx]
        idx += 1
        if code == 0 or idx + code - 1 > len(data) + 1:
            raise ValueError("Ungültiges COBS-Frame wegen code")
        for i in range(code - 1):
            if idx >= len(data):
                raise ValueError("Ungültiges COBS-Frame wegen Range")
            output.append(data[idx])
            idx += 1
        if code < 0xFF and idx < len(data):
            output.append(0)
    return bytes(output)


# --- COBS Decode Funktion ---

# TODO: verify!
@staticmethod
def cobs_encode(data: bytes) -> bytes:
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
            
    cs = calculate_checksum(output)
    output.append(cs)
    output.extend(b'\x00')  # end of frame
    return bytes(output)



@staticmethod
def calculate_checksum(data: bytes) -> int:
    checksum = 0
    # TODO: verify!!
    for byte in data:
        checksum ^= byte
    return checksum

@staticmethod
def verify_checksum(data: bytes, checksum: int) -> bool:
    calculated_checksum = calculate_checksum(data)
    return calculated_checksum == checksum
