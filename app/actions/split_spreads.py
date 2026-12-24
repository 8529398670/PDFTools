"""Cut each page down the middle into two, for a book scanned two pages at a
time. The content is not touched: each half is the same page showing its own
side. The browser twin is static/js/local/split_spreads.js.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, Context
from app.actions.drawing import box_of, own_everything, save, seen_size, turn_of
from app.actions.pages import parse_pages
from app.actions.pdf import open_pdf

NAME = "split_spreads"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    cut: Annotated[Literal["wide", "sides", "stacked"], Meta(description="wide: left and right, but only pages wider than tall. sides: every page into left and right. stacked: every page into top and bottom.")] = "wide"
    right_first: Annotated[bool, Meta(description="The right half comes first, for books read right to left.")] = False
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def halves(page: Any, stacked: bool, right_first: bool) -> list[list[float]]:
    """The two boxes a page is cut into, in the order they are read."""
    x0, y0, x1, y1 = box_of(page)
    turn = turn_of(page)
    middle_x, middle_y = (x0 + x1) / 2, (y0 + y1) / 2
    if bool(turn % 2) != stacked:
        low, high = [x0, y0, x1, middle_y], [x0, middle_y, x1, y1]
    else:
        low, high = [x0, y0, middle_x, y1], [middle_x, y0, x1, y1]
    # Which one the reader sees first: left, or top.
    first_is_low = turn in (2, 3) if stacked else turn in (0, 1)
    pair = [low, high] if first_is_low else [high, low]
    if right_first and not stacked:
        pair.reverse()
    return [[round(value, 3) for value in box] for box in pair]


def _inside(annot: Any, box: list[float]) -> bool:
    try:
        rect = [float(value) for value in annot.get("/Rect")]
    except (TypeError, ValueError):
        return False
    x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    return box[0] <= x < box[2] and box[1] <= y < box[3]


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    cut = 0
    with open_pdf(context.source) as pdf:
        chosen = parse_pages(options.pages, len(pdf.pages))
        for done, index in enumerate(reversed(chosen), start=1):
            if done % 200 == 0:
                context.check()
                context.progress(done / len(chosen) * 0.5, "")
            page = pdf.pages[index].obj
            width, height = seen_size(page)
            if options.cut == "wide" and width <= height:
                continue
            own_everything(page)
            boxes = halves(page, options.cut == "stacked", options.right_first)
            other = pikepdf.Dictionary({key: page[key] for key in page.keys() if key not in ("/Parent", "/Annots")})
            annots = list(page.get("/Annots") or [])
            # The second half's go with it, and the rest stay.
            theirs = [annot for annot in annots if _inside(annot, boxes[1])]
            if theirs:
                other["/Annots"] = pikepdf.Array(theirs)
                page["/Annots"] = pikepdf.Array([annot for annot in annots if not _inside(annot, boxes[1])])
            for half, box in ((page, boxes[0]), (other, boxes[1])):
                half["/MediaBox"] = pikepdf.Array(box)
                half["/CropBox"] = pikepdf.Array(box)
                for key in ("/TrimBox", "/BleedBox", "/ArtBox"):
                    if key in half:
                        del half[key]
            second = pdf.make_indirect(other)
            for annot in theirs:
                if isinstance(annot, pikepdf.Dictionary) and "/P" in annot:
                    annot["/P"] = second
            pdf.pages.insert(index + 1, pikepdf.Page(second))
            cut += 1
        return {"pages": save(context, pdf, "single pages"), "cut": cut}


ACTION = Action(name=NAME, options=Options, run=run)
