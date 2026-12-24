"""Save the pictures in a PDF as files, each once, at the size they are kept.

A JPEG comes out as it is, and so does a JPEG 2000 (.jp2). Anything else that
can be read becomes a PNG. What shows through a picture (its mask) is left
out, and pictures in fax or JBIG2 form, or in a colour space a PNG has no
word for, are counted as skipped. The browser twin is
static/js/local/extract_images.js.
"""
from __future__ import annotations

import struct
import zlib
from typing import Annotated, Any

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import inherited
from app.actions.pages import parse_pages, stem
from app.actions.pdf import open_pdf

NAME = "extract_images"
MAX_DEPTH = 12
PARTS = {"gray": 1, "rgb": 3, "cmyk": 4}


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"
    smallest: Annotated[int, Meta(ge=0, le=10_000, description="Leave out pictures narrower or lower than this many pixels, such as bullets and lines.")] = 32


def kind_of(space: Any) -> str:
    """gray, rgb or cmyk, or "" for a colour space not read here."""
    if isinstance(space, pikepdf.Name):
        return {"/DeviceGray": "gray", "/G": "gray", "/DeviceRGB": "rgb", "/RGB": "rgb", "/DeviceCMYK": "cmyk", "/CMYK": "cmyk"}.get(str(space), "")
    if isinstance(space, pikepdf.Array) and len(space) == 2:
        if space[0] == pikepdf.Name.ICCBased:
            return {1: "gray", 3: "rgb", 4: "cmyk"}.get(int(space[1].get("/N", 0)), "")
        return {"/CalGray": "gray", "/CalRGB": "rgb"}.get(str(space[0]), "")
    return ""


def to_rgb(data: bytes) -> bytes:
    from PIL import Image

    return Image.frombytes("CMYK", (len(data) // 4, 1), data[:len(data) // 4 * 4]).convert("RGB").tobytes()


def png(width: int, height: int, bits: int, colour: int, rows: bytes, row: int, palette: bytes = b"") -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    lines = b"".join(b"\0" + rows[at * row:(at + 1) * row] for at in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, colour, 0, 0, 0))
            + (chunk(b"PLTE", palette) if palette else b"") + chunk(b"IDAT", zlib.compress(lines, 6)) + chunk(b"IEND", b""))


def picture_file(image: Any) -> tuple[str, bytes] | None:
    """A picture's extension and bytes, or None when it cannot be saved."""
    found = image.get("/Filter")
    filters = [str(one) for one in found] if isinstance(found, pikepdf.Array) else [str(found)] if found is not None else []
    if filters and filters[-1] in ("/DCTDecode", "/JPXDecode"):
        ending = ".jpg" if filters[-1] == "/DCTDecode" else ".jp2"
        if len(filters) == 1:
            return ending, image.read_raw_bytes()
        if filters[:-1] == ["/FlateDecode"]:
            try:
                return ending, zlib.decompress(image.read_raw_bytes())
            except zlib.error:
                return None
        return None
    width, height = int(image.get("/Width", 0)), int(image.get("/Height", 0))
    mask = bool(image.get("/ImageMask", False))
    bits = 1 if mask else int(image.get("/BitsPerComponent", 0))
    space = pikepdf.Name.DeviceGray if mask else image.get("/ColorSpace")
    if width < 1 or height < 1 or bits not in (1, 2, 4, 8, 16):
        return None
    try:
        data = image.read_bytes()
    except pikepdf.PdfError:
        return None
    if isinstance(space, pikepdf.Array) and len(space) == 4 and space[0] in (pikepdf.Name.Indexed, pikepdf.Name("/I")):
        kind = kind_of(space[1])
        row = (width * bits + 7) // 8
        if not kind or bits > 8 or len(data) < row * height or image.get("/Decode") is not None:
            return None
        table = space[3].read_bytes() if isinstance(space[3], pikepdf.Stream) else bytes(space[3])
        table = table[:min(int(space[2]) + 1, 1 << bits) * PARTS[kind]]
        if kind == "gray":
            table = bytes(value for value in table for _ in range(3))
        elif kind == "cmyk":
            table = to_rgb(table)
        return ".png", png(width, height, bits, 3, data, row, table[:len(table) // 3 * 3])
    kind = kind_of(space)
    if not kind or (kind == "rgb" and bits < 8) or (kind == "cmyk" and bits != 8):
        return None
    row = (width * bits * PARTS[kind] + 7) // 8
    if len(data) < row * height:
        return None
    data = data[:row * height]
    decode = image.get("/Decode")
    if decode is not None:
        wanted = [float(value) for value in decode]
        if wanted == [1.0, 0.0] * PARTS[kind]:
            data = data.translate(bytes(range(255, -1, -1)))
        elif wanted != [0.0, 1.0] * PARTS[kind]:
            return None
    if kind == "cmyk":
        data, row, kind = to_rgb(data), width * 3, "rgb"
    return ".png", png(width, height, bits, 0 if kind == "gray" else 2, data, row)


def pictures_on(resources: Any, seen: set[tuple[int, int]], depth: int = 0) -> list[Any]:
    """The pictures resources names, in forms too, not seen before."""
    group = resources.get("/XObject") if isinstance(resources, pikepdf.Dictionary) else None
    found: list[Any] = []
    if not isinstance(group, pikepdf.Dictionary) or depth > MAX_DEPTH:
        return found
    for key in sorted(group.keys()):
        thing = group.get(key)
        if not isinstance(thing, pikepdf.Stream) or thing.objgen in seen:
            continue
        seen.add(thing.objgen)
        if thing.get("/Subtype") == pikepdf.Name.Image:
            found.append(thing)
        elif thing.get("/Subtype") == pikepdf.Name.Form:
            found += pictures_on(thing.get("/Resources"), seen, depth + 1)
    return found


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    seen: set[tuple[int, int]] = set()
    made = skipped = 0
    with open_pdf(context.source) as pdf:
        chosen = parse_pages(options.pages, len(pdf.pages))
        width = len(str(len(pdf.pages)))
        for done, index in enumerate(chosen, start=1):
            number = 0
            for image in pictures_on(inherited(pdf.pages[index].obj, "/Resources"), seen):
                context.check()
                if min(int(image.get("/Width", 0)), int(image.get("/Height", 0))) < options.smallest:
                    continue
                file = picture_file(image)
                if file is None:
                    skipped += 1
                    continue
                number += 1
                made += 1
                name = f"{stem(context.source_name)} - page {index + 1:0{width}d} picture {number}{file[0]}"
                target = context.work / f"picture-{made}{file[0]}"
                target.write_bytes(file[1])
                context.add_output(name, target, {"pages": 1, "first_page": index + 1, "last_page": index + 1, "title": ""})
            context.progress(done / len(chosen), "")
    if not made:
        raise ActionError("no_images")
    return {"images": made, "skipped": skipped}


ACTION = Action(name=NAME, options=Options, run=run, makes_pdf=False)
