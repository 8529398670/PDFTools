"""Put blank pages into a PDF: after every page (for notes), at the start or
the end, after chosen pages, or one at the end when the page count is odd, so
the next document printed on both sides starts on a sheet of its own. A blank
page takes the size of the page it follows. The browser twin is
static/js/local/add_blank_pages.js.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
import pikepdf
from msgspec import Meta

from app.actions import Action, Context
from app.actions.drawing import inherited, save
from app.actions.pages import parse_chosen
from app.actions.pdf import open_pdf

NAME = "add_blank_pages"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    where: Annotated[Literal["each", "start", "end", "after", "even"], Meta(description="each: after every page. after: after the pages listed. even: one at the end, only if the page count is odd.")] = "each"
    pages: Annotated[str, Meta(max_length=500, description='For after: which pages, such as "1-3, 7, 10-".')] = ""
    count: Annotated[int, Meta(ge=1, le=100, description="How many blank pages go in at each place. even always adds one.")] = 1


def places(options: Options, page_count: int) -> list[int]:
    """How many pages stand before each place blanks go."""
    if options.where == "start":
        return [0]
    if options.where == "end":
        return [page_count]
    if options.where == "even":
        return [page_count] if page_count % 2 else []
    if options.where == "after":
        return [page + 1 for page in parse_chosen(options.pages, page_count)]
    return list(range(1, page_count + 1))


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    count = 1 if options.where == "even" else options.count
    with open_pdf(context.source) as pdf:
        wanted = places(options, len(pdf.pages))
        for done, place in enumerate(reversed(wanted), start=1):
            if done % 200 == 0:
                context.check()
                context.progress(done / len(wanted) * 0.5, "")
            like = pdf.pages[max(0, place - 1)].obj
            for _ in range(count):
                blank = pikepdf.Dictionary(Type=pikepdf.Name.Page, Resources=pikepdf.Dictionary())
                for key in ("/MediaBox", "/CropBox", "/Rotate"):
                    value = inherited(like, key)
                    if value is not None:
                        blank[key] = value
                pdf.pages.insert(place, pikepdf.Page(pdf.make_indirect(blank)))
        return {"pages": save(context, pdf, "blank pages"), "added": len(wanted) * count}


ACTION = Action(name=NAME, options=Options, run=run)
