"""Leave out the pages with nothing on them.

A page is blank when nothing it draws can be seen: no letters, no lines or
fills other than white, and no comments or form fields. A page that is only
pictures, such as a scan, is blank when almost none of their area is dark
(INK_SHARE), so the specks of a scanned empty sheet do not count. The browser
twin is static/js/local/remove_blank_pages.js.
"""
from __future__ import annotations

from typing import Annotated, Any

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.cut import cut
from app.actions.drawing import hand_over, inherited, save
from app.actions.pdf import open_pdf

NAME = "remove_blank_pages"
# A sample darker than this is ink, and a picture with a smaller share of it
# than INK_SHARE is an empty sheet.
DARK = 128
INK_SHARE = 0.002
MAX_DEPTH = 12

_WHITE = {"g": [1.0], "rg": [1.0] * 3, "k": [0.0] * 4}
_FILLS = {"f", "F", "f*"}
_STROKES = {"S", "s"}
_BOTH = {"B", "B*", "b", "b*"}
_OTHER = {"cs", "sc", "scn"}


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    scans: Annotated[bool, Meta(description="Look at pictures too, so an empty scanned sheet counts as blank.")] = True


def _colour(value: Any) -> str:
    """gray or rgb, for a picture whose samples can be looked at as they are."""
    if isinstance(value, pikepdf.Array) and len(value) == 2 and value[0] == pikepdf.Name.ICCBased:
        return {1: "gray", 3: "rgb"}.get(int(value[1].get("/N", 0)), "")
    if isinstance(value, pikepdf.Array) and len(value) and value[0] in (pikepdf.Name.CalGray, pikepdf.Name.CalRGB):
        return "gray" if value[0] == pikepdf.Name.CalGray else "rgb"
    return {"/DeviceGray": "gray", "/DeviceRGB": "rgb"}.get(str(value), "") if isinstance(value, pikepdf.Name) else ""


def empty_picture(image: Any) -> bool:
    """Whether a picture is an empty sheet. One that cannot be read is not."""
    if image.get("/ImageMask") or not _colour(image.get("/ColorSpace")) or image.get("/Decode") is not None:
        return False
    bits = int(image.get("/BitsPerComponent", 0))
    if bits not in (1, 8) or (bits == 1 and _colour(image.get("/ColorSpace")) != "gray"):
        return False
    try:
        data = image.read_bytes(pikepdf.StreamDecodeLevel.all)
    except pikepdf.PdfError:
        return False
    if not data:
        return False
    if bits == 1:
        dark = len(data) * 8 - int.from_bytes(data, "big").bit_count()
        return dark < len(data) * 8 * INK_SHARE
    return len(data.translate(None, bytes(range(DARK, 256)))) < len(data) * INK_SHARE


class _Looker:
    def __init__(self, scans: bool) -> None:
        self.scans = scans
        self.pictures: dict[tuple[int, int], bool] = {}

    def picture(self, image: Any) -> bool:
        if not self.scans:
            return False
        key = image.objgen
        if key not in self.pictures:
            self.pictures[key] = empty_picture(image)
        return self.pictures[key]

    def blank(self, content: Any, resources: Any, depth: int = 0) -> bool:
        """Whether nothing content draws can be seen."""
        fill = stroke = False  # white
        hidden = False
        stack: list[tuple[bool, bool, bool]] = []
        for operands, operator in pikepdf.parse_content_stream(content):
            op = str(operator)
            if op == "q":
                stack.append((fill, stroke, hidden))
            elif op == "Q":
                if stack:
                    fill, stroke, hidden = stack.pop()
            elif op in _WHITE or op.lower() in _WHITE:
                white = [float(value) for value in operands] == _WHITE[op.lower()]
                if op.islower():
                    fill = white
                else:
                    stroke = white
            elif op.lower() in _OTHER:
                if op.islower():
                    fill = False
                else:
                    stroke = False
            elif op == "Tr" and len(operands):
                hidden = int(operands[0]) == 3
            elif (op in _FILLS and not fill) or (op in _STROKES and not stroke) or (op in _BOTH and not (fill and stroke)):
                return False
            elif op in ("Tj", "TJ", "'", '"'):
                shown = operands[-1] if len(operands) else b""
                pieces = [bytes(one) for one in shown if isinstance(one, pikepdf.String)] if isinstance(shown, pikepdf.Array) else [bytes(shown)]
                if not hidden and any(piece.strip(b" \0") for piece in pieces):
                    return False
            elif op in ("sh", "INLINE IMAGE"):
                return False
            elif op == "Do" and len(operands):
                group = resources.get("/XObject") if resources is not None else None
                thing = group.get(str(operands[0])) if group is not None else None
                if not isinstance(thing, pikepdf.Stream):
                    continue
                if thing.get("/Subtype") == pikepdf.Name.Form:
                    if depth >= MAX_DEPTH or not self.blank(thing, thing.get("/Resources", resources), depth + 1):
                        return False
                elif not self.picture(thing):
                    return False
        return True

    def page(self, page: pikepdf.Page) -> bool:
        for annot in page.obj.get("/Annots") or []:
            if isinstance(annot, pikepdf.Dictionary) and str(annot.get("/Subtype")) not in ("/Link", "/Popup"):
                return False
        if "/Contents" not in page.obj:
            return True
        try:
            return self.blank(page, inherited(page.obj, "/Resources"))
        except (pikepdf.PdfError, TypeError, ValueError):
            return False  # what cannot be read is kept


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    looker = _Looker(options.scans)
    kept: list[int] = []
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        for index, page in enumerate(pdf.pages):
            context.check()
            if not looker.page(page):
                kept.append(index)
            context.progress((index + 1) / page_count * 0.8, "")
        if not kept:
            raise ActionError("all_blank")
        if len(kept) == page_count:
            return {"pages": save(context, pdf, "no blank pages"), "removed": 0}
    target = context.work / "kept.pdf"
    cut(context.source, kept, target, keep_document=True)
    return {"pages": hand_over(context, target, len(kept), "no blank pages"), "removed": page_count - len(kept)}


ACTION = Action(name=NAME, options=Options, run=run)
