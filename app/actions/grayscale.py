"""Turn every page grey.

Colours are converted where they are: in each page's drawing instructions, in
the forms, tiling patterns and comments it paints, and in its pictures (a
JPEG stays a JPEG, anything else stays lossless). What is grey already is
left alone, byte for byte.

Some colour cannot be rewritten this way: gradients, spot inks, JPEG 2000 and
a few rare kinds of picture. A page with any of it gets a last layer that
takes the colour out of whatever is under it (a white rectangle blended by
/Saturation), so it is seen and printed grey all the same; covered counts
those pages. The browser twin is static/js/local/grayscale.js.
"""
from __future__ import annotations

import io
import shutil
from typing import Any

import msgspec
import pikepdf

from app.actions import Action, Context
from app.actions.pages import stem
from app.actions.pdf import open_pdf
from app.actions.watermarks.pdfdoc import MAX_DEPTH, get_key

NAME = "grayscale"
JPEG_QUALITY = 85
GRAY, RGB, CMYK, LAB, PATTERN, OTHER = "gray", "rgb", "cmyk", "lab", "pattern", "other"
PARTS = {RGB: 3, CMYK: 4, LAB: 3}
# Setting a colour outright: the grey operator that does the same, and how
# many numbers it takes.
DIRECT = {"rg": ("g", RGB), "RG": ("G", RGB), "k": ("g", CMYK), "K": ("G", CMYK)}
SPACES = {
    "/DeviceGray": GRAY, "/G": GRAY, "/CalGray": GRAY, "/DeviceRGB": RGB, "/RGB": RGB, "/CalRGB": RGB,
    "/DeviceCMYK": CMYK, "/CMYK": CMYK, "/Lab": LAB, "/Pattern": PATTERN,
}
COVER = "/PTGrey"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    pass


def luma(kind: str, values: list[float]) -> float:
    """How light a colour is, 0 black to 1 white, by the weights Pillow and
    video use."""
    if kind == LAB:
        return max(0.0, min(1.0, values[0] / 100))
    level = 0.299 * values[0] + 0.587 * values[1] + 0.114 * values[2]
    if kind == CMYK:
        level = 1 - min(1.0, level + values[3])
    return round(max(0.0, min(1.0, level)), 4)


def kind_of(space: Any, resources: Any = None) -> str:
    """What a colour space's numbers mean."""
    if isinstance(space, pikepdf.Name):
        named = get_key(get_key(resources, "/ColorSpace"), str(space)) if resources is not None else None
        return kind_of(named) if named is not None else SPACES.get(str(space), OTHER)
    if not isinstance(space, pikepdf.Array) or not len(space):
        return OTHER
    family = str(space[0])
    if family == "/ICCBased":
        return {1: GRAY, 3: RGB, 4: CMYK}.get(int(space[1].get("/N", 0)), OTHER)
    if family == "/Separation" and str(space[1]) in ("/Black", "/None"):
        return GRAY
    if family == "/Pattern":
        return PATTERN if len(space) < 2 or kind_of(space[1]) == GRAY else OTHER
    return SPACES.get(family, OTHER)


def _numbers(operands: Any) -> list[float] | None:
    try:
        return [float(one) for one in operands]
    except (TypeError, ValueError):
        return None


class Greyer:
    """Converts one PDF. Each method that converts something answers whether
    colour was left behind in it."""

    def __init__(self, pdf: pikepdf.Pdf) -> None:
        self.pdf = pdf
        self.changed = 0
        self.images = 0
        self._left: dict[tuple[int, int], bool] = {}

    def page(self, page: pikepdf.Page) -> bool:
        resources = page.obj.get("/Resources")
        left = False
        if "/Contents" in page.obj:
            try:
                data, left = self._content(page, resources, 0)
            except pikepdf.PdfError:
                return True
            if data is not None:
                page.obj.Contents = self.pdf.make_stream(data)
                self.changed += 1
        self._comments(page)
        return left

    def _once(self, stream: Any, convert: Any) -> bool:
        """convert(stream), the first time a stream is met."""
        key = stream.objgen
        if key not in self._left:
            self._left[key] = False  # a form that paints itself stops here
            try:
                self._left[key] = convert(stream)
            except Exception:  # noqa: BLE001 -- one part that cannot be read is covered instead
                self._left[key] = True
        return self._left[key]

    # -- drawing instructions --------------------------------------------------

    def _content(self, stream: Any, resources: Any, depth: int) -> tuple[bytes | None, bool]:
        """The stream's instructions in grey, None when nothing changed."""
        instructions: list[Any] = []
        changed = left = False
        fill = stroke = GRAY
        stack: list[tuple[str, str]] = []
        for instruction in pikepdf.parse_content_stream(stream):
            op = str(instruction.operator)
            operands = instruction.operands
            grey = None
            if op == "q":
                stack.append((fill, stroke))
            elif op == "Q":
                if stack:
                    fill, stroke = stack.pop()
            elif op in DIRECT:
                name, kind = DIRECT[op]
                values = _numbers(operands)
                if values is not None and len(values) == PARTS[kind]:
                    grey = ([luma(kind, values)], name)
                if op.islower():
                    fill = GRAY
                else:
                    stroke = GRAY
            elif op in ("g", "G"):
                if op == "g":
                    fill = GRAY
                else:
                    stroke = GRAY
            elif op in ("cs", "CS") and len(operands):
                kind = kind_of(operands[0], resources)
                if kind in PARTS:
                    grey = ([pikepdf.Name.DeviceGray], op)
                left = left or kind == OTHER
                if op == "cs":
                    fill = kind
                else:
                    stroke = kind
            elif op in ("sc", "scn", "SC", "SCN"):
                kind = fill if op.islower() else stroke
                values = _numbers(operands)
                if kind in PARTS and values is not None and len(values) == PARTS[kind]:
                    grey = ([luma(kind, values)], op)
                elif len(operands) and isinstance(operands[-1], pikepdf.Name):
                    left = self._pattern(get_key(get_key(resources, "/Pattern"), str(operands[-1])), resources, depth) or left
            elif op == "sh" and len(operands):
                shading = get_key(get_key(resources, "/Shading"), str(operands[0]))
                left = left or kind_of(get_key(shading, "/ColorSpace"), resources) != GRAY
            elif op == "Do" and len(operands):
                left = self._xobject(get_key(get_key(resources, "/XObject"), str(operands[0])), resources, depth) or left
            elif op == "INLINE IMAGE":
                left = left or self._inline_colour(instruction, resources)
            if grey is None:
                instructions.append(instruction)
            else:
                changed = True
                instructions.append(pikepdf.ContentStreamInstruction(grey[0], pikepdf.Operator(grey[1])))
        return (pikepdf.unparse_content_stream(instructions) if changed else None), left

    def _inline_colour(self, instruction: Any, resources: Any) -> bool:
        image = instruction.iimage
        if image.image_mask:
            return False
        space = image.obj.get("/ColorSpace")
        return space is not None and kind_of(space, resources) != GRAY

    def _pattern(self, pattern: Any, resources: Any, depth: int) -> bool:
        if isinstance(pattern, pikepdf.Stream):
            return self._form(pattern, resources, depth)
        return kind_of(get_key(get_key(pattern, "/Shading"), "/ColorSpace"), resources) != GRAY

    def _xobject(self, found: Any, resources: Any, depth: int) -> bool:
        if not isinstance(found, pikepdf.Stream):
            return False
        if found.get("/Subtype") == pikepdf.Name.Image:
            return self._once(found, lambda image: self._image(image, resources))
        return self._form(found, resources, depth)

    def _form(self, form: Any, resources: Any, depth: int) -> bool:
        if depth >= MAX_DEPTH:
            return True

        def convert(stream: Any) -> bool:
            own = stream.get("/Resources")
            data, left = self._content(stream, resources if own is None else own, depth + 1)
            if data is not None:
                stream.write(data)
                self.changed += 1
            return left

        return self._once(form, convert)

    # -- comments ----------------------------------------------------------------

    def _comments(self, page: pikepdf.Page) -> None:
        annots = page.obj.get("/Annots")
        for annot in annots if isinstance(annots, pikepdf.Array) else ():
            if not isinstance(annot, pikepdf.Dictionary):
                continue
            for holder, keys in ((annot, ("/C", "/IC")), (annot.get("/MK"), ("/BG", "/BC"))):
                for key in keys:
                    colour = get_key(holder, key)
                    values = _numbers(colour) if isinstance(colour, pikepdf.Array) else None
                    if values is not None and len(values) in (3, 4):
                        holder[key] = pikepdf.Array([luma(RGB if len(values) == 3 else CMYK, values)])
                        self.changed += 1
            looks = annot.get("/AP")
            for look in looks.values() if isinstance(looks, pikepdf.Dictionary) else ():
                for form in [look] if isinstance(look, pikepdf.Stream) else look.values() if isinstance(look, pikepdf.Dictionary) else ():
                    if isinstance(form, pikepdf.Stream):
                        self._form(form, None, 0)

    # -- pictures ------------------------------------------------------------------

    def _image(self, image: Any, resources: Any) -> bool:
        if image.get("/ImageMask"):
            return False
        space = image.get("/ColorSpace")
        if isinstance(space, pikepdf.Name):
            space = get_key(get_key(resources, "/ColorSpace"), str(space)) or space
        if isinstance(space, pikepdf.Array) and len(space) == 4 and str(space[0]) in ("/Indexed", "/I"):
            return self._palette(image, space, resources)
        kind = OTHER if space is None else kind_of(space)
        if kind == GRAY:
            return False
        if kind not in (RGB, CMYK) or int(image.get("/BitsPerComponent", 0)) != 8 or isinstance(image.get("/Mask"), pikepdf.Array):
            return True
        parts = PARTS[kind]
        inverted = False
        if (decode := image.get("/Decode")) is not None:
            wanted = _numbers(decode)
            inverted = wanted == [1, 0] * parts
            if not inverted and wanted != [0, 1] * parts:
                return True
        filters = image.get("/Filter")
        last = str(filters[-1]) if isinstance(filters, pikepdf.Array) and len(filters) else str(filters)
        if last == "/JPXDecode":
            return True
        width, height = int(image.Width), int(image.Height)
        data = image.read_bytes(pikepdf.StreamDecodeLevel.all)
        if len(data) < width * height * parts:
            return True
        self._write(image, _grey_samples(data, width, height, kind, inverted), last == "/DCTDecode")
        return False

    def _palette(self, image: Any, space: Any, resources: Any) -> bool:
        """A picture whose pixels are numbers in a table of colours: only the
        table changes."""
        kind = kind_of(space[1], resources)
        if kind == GRAY:
            return False
        if kind not in (RGB, CMYK):
            return True
        table = space[3].read_bytes() if isinstance(space[3], pikepdf.Stream) else bytes(space[3])
        parts = PARTS[kind]
        greys = bytes(_grey_samples(table, len(table) // parts, 1, kind, False).tobytes())
        image.ColorSpace = pikepdf.Array([pikepdf.Name.Indexed, pikepdf.Name.DeviceGray, space[2], pikepdf.String(greys)])
        self.changed += 1
        self.images += 1
        return False

    def _write(self, image: Any, picture: Any, as_jpeg: bool) -> None:
        for key in ("/DecodeParms", "/Decode", "/Intent"):
            if key in image:
                del image[key]
        if as_jpeg:
            out = io.BytesIO()
            picture.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            image.write(out.getvalue(), filter=pikepdf.Name.DCTDecode)
        else:
            image.write(picture.tobytes())
        image.ColorSpace = pikepdf.Name.DeviceGray
        self.changed += 1
        self.images += 1

    # -- what is left ----------------------------------------------------------------

    def cover(self, page: pikepdf.Page) -> None:
        """The last layer: takes the colour out of everything under it."""
        resources = pikepdf.Dictionary(page.obj.get("/Resources") or {})
        states = pikepdf.Dictionary(resources.get("/ExtGState") or {})
        states[COVER] = pikepdf.Dictionary(Type=pikepdf.Name.ExtGState, BM=pikepdf.Name.Saturation, ca=1, SMask=pikepdf.Name("/None"))
        resources.ExtGState = states
        page.obj.Resources = resources
        x0, y0, x1, y1 = (float(value) for value in page.mediabox)
        old = page.obj.get("/Contents")
        parts = list(old) if isinstance(old, pikepdf.Array) else [] if old is None else [old]
        layer = f"\nQ q {COVER} gs 1 g {min(x0, x1):.3f} {min(y0, y1):.3f} {abs(x1 - x0):.3f} {abs(y1 - y0):.3f} re f Q"
        page.obj.Contents = pikepdf.Array([self.pdf.make_stream(b"q\n"), *parts, self.pdf.make_stream(layer.encode())])
        if "/Group" not in page.obj:
            page.obj.Group = pikepdf.Dictionary(Type=pikepdf.Name.Group, S=pikepdf.Name.Transparency, CS=pikepdf.Name.DeviceRGB)
        self.changed += 1


def _grey_samples(data: bytes, width: int, height: int, kind: str, inverted: bool) -> Any:
    """Eight-bit samples as a grey Pillow picture."""
    from PIL import Image, ImageChops

    whole = Image.frombytes("RGB" if kind == RGB else "CMYK", (width, height), data[:width * height * PARTS[kind]])
    if inverted:
        whole = ImageChops.invert(whole)
    if kind == RGB:
        return whole.convert("L")
    cyan, magenta, yellow, black = whole.split()
    return ImageChops.invert(ImageChops.add(Image.merge("RGB", (cyan, magenta, yellow)).convert("L"), black))


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    target = context.work / "grey.pdf"
    covered = 0
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        greyer = Greyer(pdf)
        for number, page in enumerate(pdf.pages, start=1):
            context.check()
            if greyer.page(page):
                greyer.cover(page)
                covered += 1
            context.progress(0.9 * number / page_count, "")
        if greyer.changed:
            pdf.save(target, stream_decode_level=pikepdf.StreamDecodeLevel.none, object_stream_mode=pikepdf.ObjectStreamMode.preserve)
    if not greyer.changed:
        shutil.copyfile(context.source, target)
    name = f"{stem(context.source_name)} - grayscale.pdf"
    context.add_output(name, target, {"pages": page_count, "first_page": 1, "last_page": page_count, "title": context.source_info.get("title", "")})
    context.progress(1.0, name)
    return {"pages": page_count, "images": greyer.images, "covered": covered}


ACTION = Action(name=NAME, options=Options, run=run)
