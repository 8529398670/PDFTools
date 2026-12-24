"""Write see-through words across each page, such as DRAFT, sized to the page.

Like any watermark a PDF holds, it can be taken out again (remove_watermarks
does): it says what a copy is, it does not protect it. The words are set in
Helvetica Bold, so only Western European letters can be used. The browser
twin is static/js/local/add_watermark.js.
"""
from __future__ import annotations

import math
from typing import Annotated, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, ActionError, Context
from app.actions.drawing import add_resource, encode, from_seen, numbers, save, seen_size, standard_font, text_width, wrap
from app.actions.pages import parse_pages
from app.actions.pdf import open_pdf

NAME = "add_watermark"
FONT = "Helvetica-Bold"
COLOURS = {"gray": "0.5 0.5 0.5", "red": "0.85 0.1 0.1", "blue": "0.1 0.3 0.8", "black": "0 0 0"}
# How much of the line it is written along the words fill, and the most of the
# page's short side their height takes.
SPAN = 0.75
TALLEST = 0.25


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    text: Annotated[str, Meta(max_length=100, description="The words. Required.")] = ""
    direction: Annotated[Literal["diagonal", "straight"], Meta(description="Corner to corner, or level across the middle.")] = "diagonal"
    color: Annotated[Literal["gray", "red", "blue", "black"], Meta(description="The words' colour.")] = "gray"
    opacity: Annotated[int, Meta(ge=5, le=100, description="How solid the words are, in percent.")] = 25
    behind: Annotated[bool, Meta(description="Put the words behind the page's content. A page with a filled background, such as a scan, hides them.")] = False
    pages: Annotated[str, Meta(max_length=500, description='Which pages, such as "1-3, 7, 10-". Empty or "all" is every page.')] = "all"


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    if not options.text.strip():
        raise ActionError("words_needed")
    data = encode(options.text)
    unit = text_width(data, FONT)
    with open_pdf(context.source) as pdf:
        chosen = parse_pages(options.pages, len(pdf.pages))
        font = standard_font(pdf, FONT)
        opacity = options.opacity / 100
        state = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.ExtGState, ca=opacity, CA=opacity))
        for done, index in enumerate(chosen, start=1):
            if done % 200 == 0:
                context.check()
                context.progress(done / len(chosen) * 0.5, "")
            page = pdf.pages[index].obj
            width, height = seen_size(page)
            angle = math.atan2(height, width) if options.direction == "diagonal" else 0.0
            line = math.hypot(width, height) if options.direction == "diagonal" else width
            size = min(line * SPAN / unit, min(width, height) * TALLEST)
            cos, sin = math.cos(angle), math.sin(angle)
            font_name = add_resource(page, "/Font", "PtF", font)
            state_name = add_resource(page, "/ExtGState", "PtG", state)
            words = (f"q {numbers(*from_seen(page))} cm {cos:.6f} {sin:.6f} {-sin:.6f} {cos:.6f} {numbers(width / 2, height / 2)} cm {state_name} gs "
                     f"BT {COLOURS[options.color]} rg {font_name} {size:.3f} Tf {numbers(-unit * size / 2, -size * 0.36)} Td <{data.hex()}> Tj ET Q")
            wrap(pdf, page, words if options.behind else "", "" if options.behind else words)
        save(context, pdf, "watermarked")
    return {"pages": len(chosen)}


ACTION = Action(name=NAME, options=Options, run=run)
