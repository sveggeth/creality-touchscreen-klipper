# Builds a DWIN DGUS_3 .ICL picture library for the touchscreen.
# Reverse-engineered from Creality/ThomasToka screen firmware so DWIN
# (T5L1 DGUS2) screens get page backgrounds, which loose JPGs alone do not
# provide. Images must be baseline JPEG with 4:4:4 chroma (subsampling=0).
import struct

def _modbus(b):
    c = 0xFFFF
    for x in b:
        c ^= x
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return c

def make_icl(pics, w, h):
    # pics: {picture_id: baseline-4:4:4 JPEG bytes}. picture_id == page number.
    nslots = max(pics) + 1
    index = bytearray(nslots * 4)
    data = bytearray()
    cur = 16 + len(index)
    for pid in range(nslots):
        if pid not in pics:
            continue
        jpg = pics[pid]
        sos = jpg.find(b"\xff\xda")
        f2 = sos + 2 + struct.unpack(">H", jpg[sos + 2:sos + 4])[0]
        rec = bytearray(struct.pack(">HHHHH", w, h, f2, 0, 0)) + jpg
        pad = ((4 - ((cur + len(rec)) % 4)) % 4) + 8
        rec += b"\x00" * pad
        struct.pack_into(">H", rec, 8, len(rec) - 10 - f2)
        struct.pack_into(">I", index, pid * 4, cur)
        data += rec
        cur += len(rec)
    size = 16 + len(index) + len(data)
    hdr = bytearray(16)
    hdr[0:6] = b"DGUS_3"
    struct.pack_into(">I", hdr, 8, size - 8)
    hdr[12] = 0x04
    hdr[14] = len(pics)
    body = bytes(hdr[8:]) + bytes(index) + bytes(data)
    return b"DGUS_3" + struct.pack("<H", _modbus(body)) + body
