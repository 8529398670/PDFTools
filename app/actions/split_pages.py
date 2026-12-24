"""Split a PDF every so many pages, or at pages a person lists.

every: a new file each `every` pages; the last holds what is left.
at: a new file starts at each page listed, and one at page 1 whether it is
listed or not, so no page is lost.

Files are named by the source pages they hold, padded so they sort in order.
The browser twin is static/js/local/split_pages.js.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
from msgspec import Meta

from app.actions import Action, Context
from app.actions.cut import cut
from app.actions.pages import parse_chosen, stem
from app.actions.pdf import open_pdf

NAME = "split_pages"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    mode: Annotated[Literal["every", "at"], Meta(description="every cuts each so many pages; at starts a new file at each page in pages.")] = "every"
    every: Annotated[int, Meta(ge=1, le=100_000, description="With mode every: how many pages each file holds.")] = 1
    pages: Annotated[str, Meta(max_length=500, description='With mode at: the pages a new file starts at, such as "5, 12, 30". Required then.')] = ""


def plan(options: Options, page_count: int) -> list[tuple[int, int]]:
    """The first and last page of each file, from 0."""
    if options.mode == "at":
        starts = sorted({0, *parse_chosen(options.pages, page_count)})
    else:
        starts = list(range(0, page_count, options.every))
    return [(first, after - 1) for first, after in zip(starts, [*starts[1:], page_count])]


def file_name(source_stem: str, first: int, last: int, page_count: int) -> str:
    width = len(str(page_count))
    if first == last:
        return f"{source_stem} - page {first + 1:0{width}d}.pdf"
    return f"{source_stem} - pages {first + 1:0{width}d}-{last + 1:0{width}d}.pdf"


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
    parts = plan(options, page_count)
    for number, (first, last) in enumerate(parts, start=1):
        context.check()
        name = file_name(stem(context.source_name), first, last, page_count)
        target = context.work / f"{number:05d}.pdf"
        cut(context.source, list(range(first, last + 1)), target)
        context.add_output(name, target, {"pages": last - first + 1, "first_page": first + 1, "last_page": last + 1, "title": ""})
        context.progress((last + 1) / page_count, name)
    return {"files": len(parts)}


ACTION = Action(name=NAME, options=Options, run=run)
