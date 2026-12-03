"""Draw media/icon.png (the marketplace / extension-list icon) with the stdlib only.

    python tools/make_icon.py

128x128, anti-aliased by 4x supersampling. The motif matches media/activity.svg:
three steps on a spine, a revision bar beside the changed one, and a data wire.
"""

import os
import struct
import zlib

SIZE = 128
SS = 4
N = SIZE * SS

BG = (30, 34, 42)
STEP = (56, 64, 78)
LINE = (132, 150, 172)
SPINE = (47, 163, 138)        # observed path
CHANGED = (224, 130, 61)      # revision bar
WIRE = (61, 155, 214)
HUMAN = (217, 162, 27)


def main():
    px = [[BG] * N for _ in range(N)]

    def rect(x0, y0, x1, y1, color, radius=0):
        x0, y0, x1, y1, radius = [int(v * SS) for v in (x0, y0, x1, y1, radius)]
        for y in range(max(0, y0), min(N, y1)):
            row = px[y]
            for x in range(max(0, x0), min(N, x1)):
                if radius:
                    cx = x0 + radius if x < x0 + radius else x1 - radius - 1 if x >= x1 - radius else x
                    cy = y0 + radius if y < y0 + radius else y1 - radius - 1 if y >= y1 - radius else y
                    if (x - cx) ** 2 + (y - cy) ** 2 > radius * radius:
                        continue
                row[x] = color

    def box(x0, y0, x1, y1):
        rect(x0, y0, x1, y1, LINE, 5)
        rect(x0 + 2, y0 + 2, x1 - 2, y1 - 2, STEP, 3.5)

    rect(0, 0, SIZE, SIZE, BG, 22)
    # spine
    rect(41, 40, 45, 52, SPINE)
    rect(41, 76, 45, 88, SPINE)
    # steps
    box(26, 16, 86, 40)
    box(26, 52, 86, 76)
    box(26, 88, 86, 112)
    # text-like marks inside the steps
    for y in (26, 62, 98):
        rect(35, y, 66, y + 4, LINE, 2)
    # revision bar beside the middle (changed) step: hatched = behavior not yet verified
    for i in range(6):
        rect(14, 52 + i * 4, 20, 54 + i * 4, CHANGED)
    # data wire from the first step into the last
    rect(86, 26, 106, 30, WIRE)
    rect(102, 26, 106, 102, WIRE)
    rect(90, 98, 106, 102, WIRE)
    for i in range(7):                       # arrow head pointing left
        rect(88 + i, 100 - i, 90 + i, 100 + i + 1, WIRE)
    # the human-confirmed seal
    rect(70, 58, 80, 70, HUMAN, 2.5)

    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)
        for x in range(SIZE):
            r = g = b = 0
            for dy in range(SS):
                row = px[y * SS + dy]
                for dx in range(SS):
                    c = row[x * SS + dx]
                    r += c[0]
                    g += c[1]
                    b += c[2]
            n = SS * SS
            raw += bytes((r // n, g // n, b // n))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "icon.png")
    with open(out, "wb") as f:
        f.write(png)
    print("wrote", out, len(png), "bytes")


if __name__ == "__main__":
    main()
