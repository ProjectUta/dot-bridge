"""Best-effort local previews. Only callers with a trusted local copy may request one."""
import base64
from pathlib import Path
import struct
import sys
import tempfile

from . import device_protocol as p, device_scan, private_dir
from .state import safe_child

MAX_BYTES = 40 * 1024**2
MAX_PIXELS = 40_000_000
SIDE = 240
PNG = b"\x89PNG\r\n\x1a\n"
MAGIC = {"png": PNG, "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff",
         "gif": (b"GIF87a", b"GIF89a"), "bmp": b"BM", "webp": b"RIFF"}


def supported(info):
    return device_scan.extension(info["name"]) in MAGIC and 0 < info["size"] <= MAX_BYTES


def dimensions(width, height):
    if min(width, height) < 1 or width * height > MAX_PIXELS:
        raise ValueError("Image dimensions out of bounds")
    scale = min(1, SIDE / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def _windows(data):
    import clr
    clr.AddReference("System.Drawing")
    from System.Drawing import Bitmap, Image
    from System.Drawing.Imaging import ImageFormat
    from System.IO import MemoryStream

    with MemoryStream(data) as stream, MemoryStream() as output:
        if data.startswith((b"RIFF", b"GIF")):
            _first_frame(stream, output)
        else:
            # Disable eager pixel validation. Check dimensions before rasterizing.
            with Image.FromStream(stream, False, False) as image:
                with Bitmap(image, *dimensions(image.Width, image.Height)) as scaled:
                    scaled.Save(output, ImageFormat.Png)
        return bytes(output.ToArray())


def _first_frame(stream, output):
    # Windows Imaging Component exposes installed WebP codecs and lazy GIF frames.
    import clr
    clr.AddReference("PresentationCore, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
    from System.Windows.Media import ScaleTransform
    from System.Windows.Media.Imaging import (BitmapCacheOption, BitmapCreateOptions, BitmapDecoder,
                                              BitmapFrame, PngBitmapEncoder, TransformedBitmap)

    decoder = BitmapDecoder.Create(stream, BitmapCreateOptions.IgnoreColorProfile, BitmapCacheOption.OnDemand)
    frame = decoder.Frames[0]
    w, h = frame.PixelWidth, frame.PixelHeight
    width, height = dimensions(w, h)
    scaled = TransformedBitmap(frame, ScaleTransform(width / w, height / h))
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(scaled))
    encoder.Save(output)


def _mac(data):
    # ImageIO can downsample directly, without materializing every GIF frame.
    import Quartz as q
    from AppKit import NSBitmapImageRep, NSBitmapImageFileTypePNG
    from Foundation import NSData

    source = q.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(data, len(data)), None)
    if source is None:
        return None
    props = q.CGImageSourceCopyPropertiesAtIndex(source, 0, {q.kCGImageSourceShouldCache: False})
    size = dimensions(props[q.kCGImagePropertyPixelWidth], props[q.kCGImagePropertyPixelHeight])
    image = q.CGImageSourceCreateThumbnailAtIndex(source, 0, {
        q.kCGImageSourceCreateThumbnailFromImageAlways: True,
        q.kCGImageSourceCreateThumbnailWithTransform: True,
        q.kCGImageSourceThumbnailMaxPixelSize: max(size),
    })
    if image is None:
        return None
    rep = NSBitmapImageRep.alloc().initWithCGImage_(image)
    return bytes(rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {}))


def _decode(data):
    if sys.platform == "win32":
        return _windows(data)
    if sys.platform == "darwin":
        return _mac(data)


def cache_path(store, digest):
    p.require(p.HASH.fullmatch(digest))
    return safe_child(store.data, "device-thumbnails", digest + ".png")


def _valid(data):
    return (data and len(data) >= 24 and data.startswith(PNG + b"\0\0\0\rIHDR")
            and data.endswith(b"\0\0\0\0IEND\xaeB`\x82")
            and all(0 < n <= SIDE for n in struct.unpack_from(">II", data, 16)))


def _write(path, data):
    if not path.parent.exists():
        try:
            private_dir.create(path.parent)
        except FileExistsError:
            pass
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data)
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def thumbnail(store, path, info, *, outgoing=False):
    try:
        ext = device_scan.extension(info["name"])
        size = info["size"]
        if not supported(info) or path.stat().st_size != size:
            return None
        cache = cache_path(store, info["sha256"])
        png = None
        if cache.is_file():
            with cache.open("rb") as stream:
                png = stream.read(512 * 1024)
        if not _valid(png):
            if outgoing and device_scan.classify(path, info["name"]):
                return None
            # Decode the exact bytes checked, even if the file is replaced meanwhile.
            with path.open("rb") as stream:
                data = stream.read(size + 1)
            if (len(data) != size or p.digest(data) != info["sha256"] or not data.startswith(MAGIC[ext])
                    or (ext == "webp" and data[8:12] != b"WEBP")):
                return None
            png = _decode(data)
            if not _valid(png):
                return None
            _write(cache, png)
        return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    except Exception:
        # Optional platform bindings, codecs and local files may be unavailable.
        return None
