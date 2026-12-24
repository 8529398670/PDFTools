"""Order and pair pages so that sheets printed on both sides, stacked, and
folded down the middle read as a booklet. Blank places fill the last pages
when the count is not a multiple of four. Print it on both sides, flipped on
the short edge. The browser twin is static/js/local/n_up.js, beside n_up's.
"""
from __future__ import annotations

from typing import Annotated, Literal

import msgspec
from msgspec import Meta

from app.actions import Action, Context
from app.actions.drawing import MM, PAPER, save
from app.actions.n_up import lay_out
from app.actions.pdf import open_pdf

NAME = "booklet"


class Options(msgspec.Struct, kw_only=True, forbid_unknown_fields=True):
    size: Annotated[Literal["a3", "a4", "letter", "legal"], Meta(description="The paper to print on; a page of the booklet is half of it.")] = "a4"
    margin: Annotated[float, Meta(ge=0, le=50, description="White space around each page, in millimetres.")] = 5
    right_to_left: Annotated[bool, Meta(description="For a booklet read from right to left.")] = False


def sides(page_count: int, right_to_left: bool) -> list[list[int | None]]:
    """What goes on each side of each sheet: left, then right."""
    whole = -(-page_count // 4) * 4
    pairs = []
    for at in range(0, whole // 2, 2):
        pairs += [[whole - 1 - at, at], [at + 1, whole - 2 - at]]
    if right_to_left:
        pairs = [pair[::-1] for pair in pairs]
    return [[page if page < page_count else None for page in pair] for pair in pairs]


def run(context: Context, options: Options) -> dict[str, int]:
    context.progress(0.0, "")
    with open_pdf(context.source) as pdf:
        page_count = len(pdf.pages)
        short, tall = PAPER[options.size]
        lay_out(context, pdf, sides(page_count, options.right_to_left), (tall, short), 2, 1, options.margin * MM, False)
        return {"pages": page_count, "sheets": save(context, pdf, "booklet") // 2}


ACTION = Action(name=NAME, options=Options, run=run)
