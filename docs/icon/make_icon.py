"""由图标源稿生成浅色、深色任务栏用的两个 .ico（只用标准库）。

用法（在仓库根目录运行，路径均相对于该目录）：
  python docs/icon/make_icon.py docs/icon/dotbridge-vase.json swall/web/app.ico swall/web/app-dark.ico
改了源稿就重新生成这两个文件；tests/test_icon.py 会核对它们与源稿逐档一致。

每个 .ico 含 16、24、32、48、256 五档：16 用 rows16；24 用手绘的 rows24；32、48、256 是 rows16 的
2、3、16 倍整数放大（最近邻，像素保持方正）。256 档按惯例存 PNG，其余存 32 位 BMP。
深色那个只把 palette_dark 里列出的颜色换掉。
"""
import json
import struct
import sys
import zlib
from pathlib import Path


def colour(value):
    if value == "transparent":
        return (0, 0, 0, 0)
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4)) + (255,)


def pixels(rows, palette):
    size = len(rows)
    if any(len(row) != size for row in rows):
        raise SystemExit(f"图稿须为 {size}×{size}")
    unknown = {c for row in rows for c in row} - palette.keys()
    if unknown:
        raise SystemExit(f"调色板里没有这些字符：{sorted(unknown)}")
    return [[palette[c] for c in row] for row in rows]


def scale(px, factor):
    return [[px[y // factor][x // factor] for x in range(len(px) * factor)] for y in range(len(px) * factor)]


def bmp(px):
    """ICO 里的 BMP 帧：BITMAPINFOHEADER（高度记两倍），自下而上的 BGRA，再跟 1 位 AND 掩码。"""
    size = len(px)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    body = b"".join(bytes(v for r, g, b, a in px[y] for v in (b, g, r, a)) for y in range(size - 1, -1, -1))
    stride = (size + 31) // 32 * 4
    mask = b""
    for y in range(size - 1, -1, -1):
        row = bytearray(stride)
        for x in range(size):
            if px[y][x][3] == 0:
                row[x // 8] |= 0x80 >> (x % 8)
        mask += bytes(row)
    return header + body + mask


def png(px):
    height, width = len(px), len(px[0])
    raw = b"".join(b"\x00" + bytes(v for p in row for v in p) for row in px)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(frames):
    head = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    data = b""
    for size, blob in frames:
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    return head + data


def build(design, dark):
    palette = {k: colour(v) for k, v in design["palette"].items()}
    if dark:
        palette.update({k: colour(v) for k, v in design["palette_dark"].items()})
    px16 = pixels(design["rows16"], palette)
    px24 = pixels(design["rows24"], palette)
    if len(px16) != 16 or len(px24) != 24:
        raise SystemExit("rows16 须为 16 行，rows24 须为 24 行")
    return ico([(16, bmp(px16)), (24, bmp(px24)), (32, bmp(scale(px16, 2))), (48, bmp(scale(px16, 3))),
                (256, png(scale(px16, 16)))])


def main(argv):
    if len(argv) != 3:
        raise SystemExit(__doc__)
    design = json.loads(Path(argv[0]).read_text("utf-8"))
    Path(argv[1]).write_bytes(build(design, dark=False))
    Path(argv[2]).write_bytes(build(design, dark=True))
    print("已生成", argv[1], argv[2])


if __name__ == "__main__":
    main(sys.argv[1:])
