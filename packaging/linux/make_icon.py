"""Basit 256x256 PNG simgesi üretir (yalnızca standart kütüphane)."""
import struct
import sys
import zlib

W = H = 256


def chunk(t, d):
    c = struct.pack(">I", len(d)) + t + d
    return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)


rows = []
for y in range(H):
    row = bytearray([0])
    for x in range(W):
        inside = (x - 128) ** 2 + (y - 128) ** 2 < 110 ** 2
        bar = abs(x - 128) < 14 and 60 < y < 196
        row += bytes((255, 255, 255, 255) if bar and inside else (46, 110, 214, 255) if inside else (0, 0, 0, 0))
    rows.append(bytes(row))
png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
open(sys.argv[1], "wb").write(png)
