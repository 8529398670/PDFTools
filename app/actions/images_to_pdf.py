"""Make one PDF from JPEG and PNG pictures, a page each, in the order given.

A JPEG goes in as it is, never compressed again, turned the way its EXIF tag
says. A PNG with no transparency goes in as it is too: its compressed data is
what a PDF stream with a PNG predictor holds. One that is transparent or
interlaced is decoded first, and its transparency kept as a soft mask.

page "fit" gives each page its picture's shape with a long side of LONG_SIDE,
and a4 and letter lie the way the picture does. The browser twin is
static/js/local/images_to_pdf.js.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.pages import bare

NAME = "images_to_pdf"
MAX_FILES = 1000
LONG_SIDE = 792.0
PAGES = {"a4": (595.276, 841.89), "letter": (612.0, 792.0)}
MM = 72 / 25.4
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# The most pixels decoded: only a PNG that cannot go in as it is.
MAX_PIXELS = 200_000_000
# How each EXIF orientation places the unit square a picture is drawn in.
ORIENTATIONS = {
    1: (1, 0, 0, 1, 0, 0), 2: (-1, 0, 0, 1, 1, 0), 3: (-1, 0, 0, -1, 1, 1), 4: (1, 0, 0, -1, 0, 1),
    5: (0, -1, -1, 0, 1, 1), 6: (0, -1, 1, 0, 0, 1), 7: (0, 1, 1, 0, 0, 0), 8: (0, 1, -1, 0, 1, 0),
}


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    page: Annotated[Literal["fit", "a4", "letter"], Meta(description="fit shapes each page to its picture; a4 and letter centre it on paper.")] = "fit"
    margin: Annotated[float, Meta(ge=0, le=100, description="White space around each picture, in millimetres.")] = 0


@dataclass
class Picture:
    """What goes in the PDF: an image dictionary's entries and its data."""

    width: int
    height: int
    data: bytes
    entries: dict[str, Any]
    orientation: int = 1
    mask: bytes = b""


def exif_orientation(segment: bytes) -> int:
    """The Orientation tag of an APP1 Exif segment, 1 when it has none."""
    if not segment.startswith(b"Exif\0\0") or len(segment) < 14:
        return 1
    tiff = segment[6:]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None:
        return 1
    try:
        at = struct.unpack_from(order + "I", tiff, 4)[0]
        for index in range(struct.unpack_from(order + "H", tiff, at)[0]):
            tag, _, _, value = struct.unpack_from(order + "HHIH", tiff, at + 2 + index * 12)
            if tag == 0x0112:
                return value if value in ORIENTATIONS else 1
    except struct.error:
        pass
    return 1


def read_jpeg(data: bytes) -> Picture:
    at, orientation, adobe = 2, 1, False
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            break
        marker = data[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            at += 2
            continue
        length = struct.unpack_from(">H", data, at + 2)[0]
        segment = data[at + 4:at + 2 + length]
        if marker == 0xE1 and orientation == 1:
            orientation = exif_orientation(segment)
        elif marker == 0xEE and segment.startswith(b"Adobe"):
            adobe = True
        elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) and len(segment) >= 6:
            bits, height, width, parts = struct.unpack_from(">BHHB", segment)
            if bits != 8 or not width or not height or parts not in (1, 3, 4):
                break
            space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[parts]
            entries: dict[str, Any] = {"/ColorSpace": pikepdf.Name(space), "/BitsPerComponent": 8, "/Filter": pikepdf.Name.DCTDecode}
            if parts == 4 and adobe:
                # Adobe's programs store CMYK upside down.
                entries["/Decode"] = pikepdf.Array([1, 0] * 4)
            return Picture(width, height, data, entries, orientation)
        elif marker == 0xDA:
            break
        at += 2 + length
    raise ActionError("not_image")


def _png_chunks(data: bytes) -> dict[str, Any]:
    found: dict[str, Any] = {"IDAT": [], "PLTE": b"", "tRNS": b"", "IHDR": b""}
    at = len(PNG_SIGNATURE)
    while at + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, at)
        body = data[at + 8:at + 8 + length]
        name = kind.decode("latin-1")
        if name == "IDAT":
            found["IDAT"].append(body)
        elif name in found:
            found[name] = body
        elif name == "IEND":
            break
        at += 12 + length
    return found


def read_png(path: Path, data: bytes) -> Picture:
    chunks = _png_chunks(data)
    if len(chunks["IHDR"]) < 13 or not chunks["IDAT"]:
        raise ActionError("not_image")
    width, height, bits, colour, _, _, interlaced = struct.unpack_from(">IIBBBBB", chunks["IHDR"])
    if not width or not height or colour not in (0, 2, 3, 4, 6):
        raise ActionError("not_image")
    if interlaced or chunks["tRNS"] or colour in (4, 6):
        return _decoded_png(path, width, height)
    parts = 3 if colour == 2 else 1
    if colour == 3:
        table = chunks["PLTE"]
        space: Any = pikepdf.Array([pikepdf.Name.Indexed, pikepdf.Name.DeviceRGB, len(table) // 3 - 1, pikepdf.String(table)])
    else:
        space = pikepdf.Name.DeviceRGB if colour == 2 else pikepdf.Name.DeviceGray
    return Picture(width, height, b"".join(chunks["IDAT"]), {
        "/ColorSpace": space, "/BitsPerComponent": bits, "/Filter": pikepdf.Name.FlateDecode,
        "/DecodeParms": pikepdf.Dictionary(Predictor=15, Colors=parts, BitsPerComponent=bits, Columns=width),
    })


def _decoded_png(path: Path, width: int, height: int) -> Picture:
    from PIL import Image

    if width * height > MAX_PIXELS:
        raise ActionError("image_too_big")
    try:
        with Image.open(path, formats=["PNG"]) as opened:
            whole = opened.convert("RGBA")
    except Exception:  # noqa: BLE001 -- whatever Pillow made of it, it is not a usable picture
        raise ActionError("not_image") from None
    alpha = whole.getchannel("A").tobytes()
    see_through = alpha.count(b"\xff") != len(alpha)
    return Picture(width, height, zlib.compress(whole.convert("RGB").tobytes(), 9), {
        "/ColorSpace": pikepdf.Name.DeviceRGB, "/BitsPerComponent": 8, "/Filter": pikepdf.Name.FlateDecode,
    }, mask=zlib.compress(alpha, 9) if see_through else b"")


def read_picture(path: Path) -> Picture:
    data = path.read_bytes()
    if data.startswith(b"\xff\xd8"):
        return read_jpeg(data)
    if data.startswith(PNG_SIGNATURE):
        return read_png(path, data)
    raise ActionError("not_image")


def layout(options: Options, width: int, height: int) -> tuple[tuple[float, float], tuple[float, float, float, float]]:
    """A page's size, and where a picture seen width by height goes on it:
    x, y, width, height, in points."""
    margin = options.margin * MM
    if options.page == "fit":
        scale = LONG_SIDE / max(width, height)
        size = (width * scale + 2 * margin, height * scale + 2 * margin)
        return size, (margin, margin, width * scale, height * scale)
    short, tall = PAGES[options.page]
    page = (tall, short) if width > height else (short, tall)
    room = (page[0] - 2 * margin, page[1] - 2 * margin)
    if room[0] < 9 or room[1] < 9:
        raise ActionError("margins_too_big")
    scale = min(room[0] / width, room[1] / height)
    return page, ((page[0] - width * scale) / 2, (page[1] - height * scale) / 2, width * scale, height * scale)


def _add_page(pdf: pikepdf.Pdf, picture: Picture, options: Options) -> None:
    image = pdf.make_stream(picture.data, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image,
                            Width=picture.width, Height=picture.height)
    for key, value in picture.entries.items():
        image[key] = value
    if picture.mask:
        image.SMask = pdf.make_stream(picture.mask, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image,
                                      Width=picture.width, Height=picture.height, ColorSpace=pikepdf.Name.DeviceGray,
                                      BitsPerComponent=8, Filter=pikepdf.Name.FlateDecode)
    sideways = picture.orientation >= 5
    seen = (picture.height, picture.width) if sideways else (picture.width, picture.height)
    size, (x, y, width, height) = layout(options, *seen)
    place = " ".join(str(value) for value in ORIENTATIONS[picture.orientation])
    content = f"q {width:.3f} 0 0 {height:.3f} {x:.3f} {y:.3f} cm {place} cm /Im0 Do Q"
    page = pdf.add_blank_page(page_size=(round(size[0], 3), round(size[1], 3)))
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image))
    page.obj.Contents = pdf.make_stream(content.encode())


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    pdf = pikepdf.Pdf.new()
    count = len(context.sources)
    for done, source in enumerate(context.sources, start=1):
        context.check()
        _add_page(pdf, read_picture(source.path), options)
        context.progress(done / count * 0.9, source.name)
    target = context.work / "images.pdf"
    pdf.save(target, stream_decode_level=pikepdf.StreamDecodeLevel.none)
    name = f"{bare(context.source_name)}{'' if count == 1 else ' - images'}.pdf"
    context.add_output(name, target, {"pages": count, "first_page": 1, "last_page": count, "title": ""})
    context.progress(1.0, name)
    return {"pages": count}


ACTION = Action(name=NAME, options=Options, run=run, several=(1, MAX_FILES), accepts=("not_pdf",))
