"""Put every page on paper of one size, scaled to fit and centred. A page
wider than it is tall gets the paper lying down. Links, comments and form
fields move with what they are on. The browser twin is
static/js/local/resize_pages.js.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import MM, PAPER, box_of, numbers, own_everything, save, wrap
from app.actions.pages import parse_pages
from app.actions.pdf import open_pdf

NAME = "resize_pages"
SMALLEST = 9.0
# Where an annotation keeps places on the page, as x and y in turn.
PLACES = ("/Rect", "/QuadPoints", "/Vertices", "/L", "/CL")


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    size: Annotated[Literal["a3", "a4", "a5", "letter", "legal"], Meta(description="The paper every page goes on.")] = "a4"
    margin: Annotated[float, Meta(ge=0, le=100, description="White space kept around each page, in millimetres.")] = 0
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def _moved(values: Any, scale: float, x: float, y: float) -> pikepdf.Array:
    return pikepdf.Array([round(float(value) * scale + (y if at % 2 else x), 3) for at, value in enumerate(values)])


def move_annotations(page: Any, scale: float, x: float, y: float) -> None:
    for annot in page.get("/Annots") or []:
        if not isinstance(annot, pikepdf.Dictionary):
            continue
        for key in PLACES:
            if isinstance(annot.get(key), pikepdf.Array):
                annot[key] = _moved(annot[key], scale, x, y)
        if isinstance(annot.get("/InkList"), pikepdf.Array):
            annot["/InkList"] = pikepdf.Array([_moved(line, scale, x, y) for line in annot["/InkList"]])


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    margin = options.margin * MM
    with open_pdf(context.source) as pdf:
        chosen = parse_pages(options.pages, len(pdf.pages))
        for done, index in enumerate(chosen, start=1):
            if done % 200 == 0:
                context.check()
                context.progress(done / len(chosen) * 0.5, "")
            page = pdf.pages[index].obj
            own_everything(page)
            x0, y0, x1, y1 = box_of(page)
            short, tall = PAPER[options.size]
            width, height = (tall, short) if x1 - x0 > y1 - y0 else (short, tall)
            room = (width - 2 * margin, height - 2 * margin)
            if min(room) < SMALLEST:
                raise ActionError("margins_too_big")
            scale = min(room[0] / (x1 - x0), room[1] / (y1 - y0))
            x = (width - (x1 - x0) * scale) / 2 - x0 * scale
            y = (height - (y1 - y0) * scale) / 2 - y0 * scale
            wrap(pdf, page, f"q {scale:.6f} 0 0 {scale:.6f} {numbers(x, y)} cm {numbers(x0, y0, x1 - x0, y1 - y0)} re W n", "Q")
            move_annotations(page, scale, x, y)
            page["/MediaBox"] = pikepdf.Array([0, 0, width, height])
            for key in ("/CropBox", "/TrimBox", "/BleedBox", "/ArtBox"):
                if key in page:
                    del page[key]
        save(context, pdf, "resized")
    return {"pages": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run)
