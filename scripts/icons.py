"""Build and validate pixel-exact RGBA Windows icons from the supplied HMLabs PNG."""
import struct
import zlib
from pathlib import Path

from prepare import require

SIZES = (256, 128, 96, 64, 48, 40, 32, 24, 20, 16)
PNG = b"\x89PNG\r\n\x1a\n"
ICO_ENTRY = struct.Struct("<BBBBHHII")


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def pixels(data, size):
    require(data.startswith(PNG), "Expected PNG")
    pos = len(PNG)
    blocks = []
    while pos < len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        name = data[pos + 4:pos + 8]
        block = data[pos + 8:pos + 8 + length]
        require(chunk(name, block) == data[pos:pos + length + 12], "Invalid PNG chunk")
        if name == b"IHDR":
            require(struct.unpack(">IIBBBBB", block) == (size, size, 8, 6, 0, 0, 0), "Expected RGBA")
        if name == b"IDAT":
            blocks.append(block)
        pos += length + 12
    raw = zlib.decompress(b"".join(blocks))
    stride = size * 4
    require(len(raw) == size * (stride + 1), "Invalid PNG data size")
    rows = []
    previous = bytes(stride)
    for offset in range(0, len(raw), stride + 1):
        method = raw[offset]
        row = bytearray(raw[offset + 1:offset + 1 + stride])
        require(method in range(5), "Invalid PNG filter")
        if method:
            for i, value in enumerate(row):
                left = row[i - 4] if i >= 4 else 0
                above = previous[i]
                diagonal = previous[i - 4] if i >= 4 else 0
                if method == 4:
                    distances = (abs(above - diagonal), abs(left - diagonal), abs(left + above - 2 * diagonal))
                    predictor = (left, above, diagonal)[distances.index(min(distances))]
                else:
                    predictor = (0, left, above, (left + above) // 2)[method]
                row[i] = (value + predictor) % 256
        rows.append(bytes(row))
        previous = row
    return rows


def sample(original, size):
    coordinates = [(2 * i + 1) * len(original) // (2 * size) for i in range(size)]
    return [b"".join(original[y][4*x:4*x + 4] for x in coordinates) for y in coordinates]


def build(original):
    directory = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    images = bytearray()
    for size in SIZES:
        rows = sample(original, size)
        raw = b"".join(b"\0" + row for row in rows)
        image = (PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        offset = 6 + len(SIZES) * ICO_ENTRY.size + len(images)
        directory.extend(ICO_ENTRY.pack(size % 256, size % 256, 0, 0, 1, 32, len(image), offset))
        images.extend(image)
    return bytes(directory + images)


def verify(png, ico):
    original = pixels(png, 1024)
    require(struct.unpack_from("<HHH", ico) == (0, 1, len(SIZES)), "Unexpected ICO directory")
    offset = 6 + len(SIZES) * ICO_ENTRY.size
    images = {}
    for i, size in enumerate(SIZES):
        width, height, _, _, planes, bits, length, start = ICO_ENTRY.unpack_from(ico, 6 + 16 * i)
        require((width or 256, height or 256, planes, bits, start) == (size, size, 1, 32, offset),
                "Incorrect ICO entry")
        image = ico[start:start + length]
        rows = pixels(image, size)
        require(rows == sample(original, size), f"Pixel or alpha mismatch at {size}px")
        alpha = b"".join(row[3::4] for row in rows)
        require(0 in alpha and 255 in alpha and all(row[3] == row[-1] == 0 for row in (rows[0], rows[-1])),
                f"Missing transparent corners at {size}px")
        images[size] = image
        offset += length
    require(offset == len(ico), "Unexpected trailing icon data")
    print("Verified original RGBA pixels and transparent corners:", *SIZES)
    return images


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    png = (args.source / "apps/app-frontend/public/hm-launch.png").read_bytes()
    path = args.source / "apps/app/icons/hm-launch.ico"
    if args.build:
        icon = build(pixels(png, 1024))
        verify(png, icon)
        path.write_bytes(icon)
    else:
        verify(png, path.read_bytes())
