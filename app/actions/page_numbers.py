"""Write a line on each page: its number, or any header or footer. {page} in
the text is the page's number and {pages} the last one.

The line is set in Helvetica, which every reader has, so it can hold only the
letters of Western European languages. The browser twin is
static/js/local/page_numbers.js.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import MM, add_resource, encode, from_seen, numbers, save, seen_size, standard_font, text_width, wrap
from app.actions.pages import parse_pages
from app.actions.pdf import open_pdf

NAME = "page_numbers"
FONT = "Helvetica"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    text: Annotated[str, Meta(max_length=200, description="What to write. {page} is the page's number, {pages} the last number.")] = "{page}"
    position: Annotated[Literal["bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left"], Meta(description="Where on the page, as it is seen.")] = "bottom-center"
    start: Annotated[int, Meta(ge=0, le=1_000_000, description="The number of the first page written on.")] = 1
    size: Annotated[float, Meta(ge=4, le=72, description="Type size, in points.")] = 10
    margin: Annotated[float, Meta(ge=0, le=100, description="How far from the edges, in millimetres.")] = 10
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    if not options.text.strip():
        raise ActionError("words_needed")
    margin = options.margin * MM
    up, side = options.position.split("-")
    with open_pdf(context.source) as pdf:
        chosen = parse_pages(options.pages, len(pdf.pages))
        font = standard_font(pdf, FONT)
        last = str(options.start + len(chosen) - 1)
        for done, index in enumerate(chosen):
            if done % 200 == 199:
                context.check()
                context.progress(done / len(chosen) * 0.5, "")
            page = pdf.pages[index].obj
            data = encode(options.text.replace("{pages}", last).replace("{page}", str(options.start + done)))
            width, height = seen_size(page)
            wide = text_width(data, FONT) * options.size
            x = {"left": margin, "center": (width - wide) / 2, "right": width - margin - wide}[side]
            y = margin if up == "bottom" else height - margin - options.size * 0.72
            name = add_resource(page, "/Font", "PtF", font)
            wrap(pdf, page, "", f"q {numbers(*from_seen(page))} cm BT 0 g {name} {options.size:.3f} Tf {numbers(x, y)} Td <{data.hex()}> Tj ET Q")
        save(context, pdf, "numbered")
    return {"pages": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run)
