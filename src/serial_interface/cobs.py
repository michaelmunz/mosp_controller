
@staticmethod
def cobs_decode(data: bytes) -> bytes:
    output = bytearray()
    idx = 0
    eof = len(data)
    # ignore the last byte if it's the end-of-frame marker
    if(data and data[-1] == 0):
        eof -= 1  
    while idx < eof:
        code = data[idx]
        idx += 1
        if code == 0 or idx + code - 1 > eof + 1:
            raise ValueError("Ungültiges COBS-Frame wegen code")
        for i in range(code - 1):
            if idx >= eof:
                raise ValueError("Ungültiges COBS-Frame wegen Range")
            output.append(data[idx])
            idx += 1
        if code < 0xFF and idx < eof:
            output.append(0)
    return bytes(output)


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
    
    # append end-of-frame marker        
    output.extend(b'\x00')  
    return bytes(output)



@staticmethod
def calculate_checksum(data: bytes) -> int:
    checksum = 0
    # TODO: verify!!
    for byte in data:
        checksum += byte
    checksum = checksum % 256
    return checksum

@staticmethod
def verify_checksum(package: bytes) -> bool:
    calculated_checksum = calculate_checksum(package[:-1])
    return calculated_checksum == package[-1]



if __name__ == "__main__":
    
    # Test COBS encoding and decoding
    original_data = b'\x01\x02\x00\x03\x04'
            
    print(f"Original: {original_data.hex(' ')}")
    encoded = cobs_encode(original_data)
    print(f"Encoded: {encoded.hex(' ')}")
    decoded = cobs_decode(encoded[:-1])  
    print(f"Decoded: {decoded.hex(' ')}")
    assert decoded == original_data, "Decoded data does not match original!"
    
    
    # test checksum
    
    cs = calculate_checksum(original_data)
    data = original_data + bytes([cs])  # append checksum as last byte

    encoded = cobs_encode(data)
    decoded = cobs_decode(encoded[:-1])  # remove end-of-frame marker before decoding
    assert decoded[:-1] == original_data, "Decoded data does not match original!"

    assert verify_checksum(decoded), "Checksum verification failed!"


    encoded_data = b"\x02\x63\x02\x28\x02\x8B\x00"
    decoded = cobs_decode(encoded_data[:-1])  # remove end-of-frame marker before decoding
    print(f"Decoded data: {decoded.hex(' ')}")
    print(f"Checksum verification: {verify_checksum(decoded)}")
    print(f"Sent data: {decoded[:-1].hex(' ')})")
    